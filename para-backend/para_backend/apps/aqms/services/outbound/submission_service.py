"""
Device-centric AQMS batch submission service.

Key guarantees:
- Single-flight per device connection via Redis/cache lock + DB row locks so
  concurrent batches never race or overwrite newer corrected data with stale data.
- Resolves the device's LATEST active credential immediately before EVERY batch
  (and verifies it was not reassigned right before encrypting/sending).
- Handles partial batch success using AQMS's decrypted datetime confirmation list.
- Handles HTTP 404 (expired token) with a single bounded token refresh (never
  infinite recursion).
- Distinguishes DNS, connect, TLS, HTTP, application-level, unknown-outcome
  (read timeout), and local DB persistence failures.
"""

from __future__ import annotations

from datetime import timedelta
import logging
import time
import uuid

from django.conf import settings
from django.core.cache import cache
from django.db import DatabaseError, InterfaceError, OperationalError, transaction
from django.utils import timezone
import requests

from para_backend.logging_config import log_event
from ...constants import AQMS_DEVICE_LOCK_PREFIX, AQMS_DEVICE_LOCK_TTL_SECONDS
from ...exceptions import (
    AQMSConfigError,
    AQMSCredentialAuthError,
    AQMSRemoteUnavailableError,
    ClassifiedFailure,
)
from ...models import (
    AQMSConfig,
    AQMSCredential,
    AQMSDeviceConnection,
    AQMSPendingHour,
    AQMSSubmissionLog,
    AuthTrigger,
    ConnectionDataSource,
    ConnectionHealth,
    CredentialAuthStatus,
    ErrorCategory,
    FailureStage,
    PendingHourStatus,
    SubmissionOutcome,
)
from .aggregation_service import AQMSAggregationService, normalize_hour_bucket
from .auth_service import AQMSAuthService
from .failure_classifier import (
    AQMSFailureClassifier,
    compute_retry_delay_seconds,
    extract_request_path,
    sanitize_text,
)
from .http_client import AQMSHttpClient
from .recovery_service import AQMSRecoveryService

logger = logging.getLogger("para_backend.aqms.outbound")


class AQMSSubmissionService:
    """Drains pending hourly measurements for a single ``AQMSDeviceConnection``."""

    @staticmethod
    def _device_lock_key(connection_id: int) -> str:
        return f"{AQMS_DEVICE_LOCK_PREFIX}:{connection_id}"

    @classmethod
    def _acquire_device_lock(cls, connection_id: int) -> str | None:
        lock_key = cls._device_lock_key(connection_id)
        token = uuid.uuid4().hex
        try:
            acquired = cache.add(lock_key, token, timeout=AQMS_DEVICE_LOCK_TTL_SECONDS)
        except Exception:
            return ""
        if acquired is True:
            return token
        if acquired is None:
            return ""
        return None

    @classmethod
    def _release_device_lock(cls, connection_id: int, token: str | None) -> None:
        if not token:
            return
        lock_key = cls._device_lock_key(connection_id)
        try:
            if cache.get(lock_key) == token:
                cache.delete(lock_key)
        except Exception:
            pass

    @classmethod
    def process_connection_queue(
        cls,
        connection_id: int,
        *,
        batch_size: int | None = None,
        max_batches: int | None = None,
    ) -> dict[str, object]:
        """
        Process up to ``max_batches`` batches for ``connection_id`` under a
        single-flight per-device lock.
        """
        cfg = AQMSConfig.get_effective()
        if not cfg["outbound_enabled"]:
            return {
                "connection_id": connection_id,
                "status": "disabled",
                "batches_processed": 0,
                "hours_confirmed": 0,
                "has_more_pending": False,
            }

        eff_batch_size = int(batch_size or cfg["default_batch_size"])
        eff_max_batches = int(max_batches or cfg["max_batches_per_run"])

        lock_token = cls._acquire_device_lock(connection_id)
        if lock_token is None:
            return {
                "connection_id": connection_id,
                "status": "locked",
                "batches_processed": 0,
                "hours_confirmed": 0,
                "has_more_pending": False,
            }

        batches_processed = 0
        hours_confirmed = 0
        last_status = "idle"

        try:
            for _ in range(eff_max_batches):
                conn, claimed_rows = AQMSRecoveryService.claim_next_batch(
                    connection_id,
                    batch_size=eff_batch_size,
                )
                if conn is None:
                    last_status = "not_found"
                    break
                if not conn.is_active:
                    last_status = "inactive"
                    break
                if conn.credential is None or conn.credential.is_submission_blocked():
                    cls._pause_connection_for_blocked_credential(conn)
                    last_status = "auth_blocked"
                    break
                if not claimed_rows:
                    last_status = "drained" if batches_processed > 0 else "idle"
                    break

                batches_processed += 1
                batch_outcome = cls._process_claimed_batch(conn, claimed_rows)
                hours_confirmed += batch_outcome["confirmed_count"]
                last_status = batch_outcome["status"]

                if batch_outcome["stop_draining"]:
                    break

            has_more = AQMSRecoveryService.has_more_due_work(connection_id)
            return {
                "connection_id": connection_id,
                "status": last_status,
                "batches_processed": batches_processed,
                "hours_confirmed": hours_confirmed,
                "has_more_pending": has_more,
            }
        finally:
            cls._release_device_lock(connection_id, lock_token)

    @classmethod
    def _pause_connection_for_blocked_credential(cls, conn: AQMSDeviceConnection) -> None:
        now = timezone.now()
        cred = conn.credential
        err_cat = (
            ErrorCategory.CREDENTIAL_EXPIRED
            if (cred and (cred.is_date_expired() or cred.auth_status == CredentialAuthStatus.EXPIRED))
            else ErrorCategory.INVALID_CREDENTIALS
        )
        err_msg = (
            cred.last_error_message
            if (cred and cred.last_error_message)
            else (
                f"Assigned credential '{cred.label}' is unavailable ({cred.auth_status})."
                if cred
                else "No AQMS credential assigned to connection."
            )
        )
        AQMSPendingHour.objects.filter(
            connection=conn,
            status__in=(
                PendingHourStatus.PENDING,
                PendingHourStatus.RETRY_SCHEDULED,
                PendingHourStatus.UNKNOWN_OUTCOME,
            ),
        ).update(
            status=PendingHourStatus.PAUSED_AUTH,
            next_retry_at=None,
            locked_at=None,
            last_failure_stage=FailureStage.HTTP_AUTH,
            last_error_category=err_cat,
            last_error_message=sanitize_text(err_msg),
            updated_at=now,
        )
        AQMSDeviceConnection.objects.filter(pk=conn.pk).update(
            connection_health=ConnectionHealth.AUTH_BLOCKED,
            last_failure_stage=FailureStage.HTTP_AUTH,
            last_error_category=err_cat,
            last_error_message=sanitize_text(err_msg),
            updated_at=now,
        )

    @classmethod
    def _process_claimed_batch(
        cls,
        conn: AQMSDeviceConnection,
        claimed_rows: list[AQMSPendingHour],
    ) -> dict[str, object]:
        now = timezone.now()
        grace_hours = int(getattr(settings, "AQMS_WAITING_DATA_GRACE_HOURS", 24))

        # 1. Aggregate / fetch fresh measurements for the claimed hours
        try:
            prepared = AQMSAggregationService.prepare_batch(conn, claimed_rows)
        except Exception as exc:
            stage_ctx = (
                "external_source"
                if conn.data_source == ConnectionDataSource.SHIRAZ_SARV
                else "submit"
            )
            if isinstance(exc, requests.exceptions.RequestException):
                failure = AQMSFailureClassifier.classify_requests_exception(
                    exc, stage_context="submit"
                )
                failure = ClassifiedFailure(
                    failure_stage=FailureStage.EXTERNAL_SOURCE,
                    error_category=ErrorCategory.EXTERNAL_SOURCE_ERROR,
                    error_code=failure.error_code,
                    exception_class=failure.exception_class,
                    is_transient=True,
                    is_unknown_outcome=False,
                    is_auth_failure=False,
                    is_credential_expired=False,
                    requires_attention=False,
                    http_status=failure.http_status,
                    error_message=f"Failed fetching external source data ({stage_ctx}): {failure.error_message}",
                )
            else:
                failure = AQMSFailureClassifier.classify_exception(exc)
            cls._apply_batch_failure(
                conn=conn,
                credential=conn.credential,
                rows=claimed_rows,
                failure=failure,
                now=now,
            )
            return {
                "status": "aggregation_failed",
                "confirmed_count": 0,
                "stop_draining": True,
            }

        # 2. Handle missing-data hours (wait within grace window, otherwise clear empty placeholder)
        if prepared.missing_data_hours:
            still_waiting_ids: list[int] = []
            expired_empty_ids: list[int] = []
            for ph in prepared.missing_data_hours:
                age = now - ph.measurement_hour
                if (
                    conn.data_source == ConnectionDataSource.INTERNAL_DB
                    and age <= timedelta(hours=grace_hours)
                ):
                    still_waiting_ids.append(ph.pk)
                else:
                    expired_empty_ids.append(ph.pk)

            if still_waiting_ids:
                AQMSPendingHour.objects.filter(id__in=still_waiting_ids).update(
                    status=PendingHourStatus.WAITING_DATA,
                    locked_at=None,
                    next_retry_at=now + timedelta(minutes=30),
                    last_error_message="Waiting for hourly aggregate data to arrive.",
                    updated_at=now,
                )
            if expired_empty_ids:
                AQMSPendingHour.objects.filter(id__in=expired_empty_ids).delete()

        # 3. Isolate invalid-measurement hours without blocking healthy hours
        for bad_ph, reason in prepared.invalid_hours:
            AQMSPendingHour.objects.filter(pk=bad_ph.pk).update(
                status=PendingHourStatus.NEEDS_CORRECTION,
                locked_at=None,
                next_retry_at=None,
                last_failure_stage=FailureStage.LOCAL_AGGREGATION,
                last_error_category=ErrorCategory.INVALID_MEASUREMENT,
                last_error_message=sanitize_text(reason),
                updated_at=now,
            )

        if not prepared.valid_records:
            return {
                "status": "no_sendable_data",
                "confirmed_count": 0,
                "stop_draining": False,
            }

        valid_rows = [row for row, _, _ in prepared.valid_records]
        expected_dates = [date_str for _, date_str, _ in prepared.valid_records]
        payload_list = [record for _, _, record in prepared.valid_records]
        row_by_date = {date_str: row for row, date_str, _ in prepared.valid_records}

        # 4. Re-resolve latest assigned credential immediately before auth & encrypt
        #    (prevents using an outdated credential if reassigned concurrently)
        fresh_conn = (
            AQMSDeviceConnection.objects.select_related("device", "credential")
            .filter(pk=conn.pk)
            .first()
        )
        if fresh_conn is None or not fresh_conn.is_active:
            AQMSPendingHour.objects.filter(id__in=[r.pk for r in valid_rows]).update(
                status=PendingHourStatus.PENDING,
                locked_at=None,
                updated_at=now,
            )
            return {"status": "inactive", "confirmed_count": 0, "stop_draining": True}

        credential = fresh_conn.credential
        if credential is None or credential.is_submission_blocked():
            AQMSPendingHour.objects.filter(id__in=[r.pk for r in valid_rows]).update(
                status=PendingHourStatus.PAUSED_AUTH,
                locked_at=None,
                next_retry_at=None,
                updated_at=now,
            )
            cls._pause_connection_for_blocked_credential(fresh_conn)
            return {"status": "auth_blocked", "confirmed_count": 0, "stop_draining": True}

        # 5. Acquire reusable token for active credential
        try:
            session_bundle = AQMSAuthService.get_session(
                credential, trigger=AuthTrigger.SUBMISSION
            )
        except AQMSCredentialAuthError as exc:
            failure = AQMSFailureClassifier.classify_exception(exc, stage_context="auth")
            cls._apply_batch_failure(
                conn=fresh_conn,
                credential=credential,
                rows=valid_rows,
                failure=failure,
                now=now,
                write_submission_log=True,
            )
            return {"status": "auth_failed", "confirmed_count": 0, "stop_draining": True}
        except AQMSRemoteUnavailableError as exc:
            failure = AQMSFailureClassifier.classify_exception(exc, stage_context="auth")
            cls._apply_batch_failure(
                conn=fresh_conn,
                credential=credential,
                rows=valid_rows,
                failure=failure,
                now=now,
                write_submission_log=True,
            )
            return {
                "status": "remote_unavailable",
                "confirmed_count": 0,
                "stop_draining": True,
            }
        except Exception as exc:
            failure = AQMSFailureClassifier.classify_exception(exc, stage_context="auth")
            cls._apply_batch_failure(
                conn=fresh_conn,
                credential=credential,
                rows=valid_rows,
                failure=failure,
                now=now,
                write_submission_log=True,
            )
            return {
                "status": "config_error",
                "confirmed_count": 0,
                "stop_draining": True,
            }

        # 6. Send batch (with at-most-once token refresh if AQMS returns 404 expired token)
        return cls._send_and_handle_response(
            conn=fresh_conn,
            credential=credential,
            session_bundle=session_bundle,
            valid_rows=valid_rows,
            expected_dates=expected_dates,
            payload_list=payload_list,
            row_by_date=row_by_date,
        )

    @classmethod
    def _send_and_handle_response(
        cls,
        *,
        conn: AQMSDeviceConnection,
        credential: AQMSCredential,
        session_bundle,
        valid_rows: list[AQMSPendingHour],
        expected_dates: list[str],
        payload_list: list[dict],
        row_by_date: dict[str, AQMSPendingHour],
    ) -> dict[str, object]:
        insert_path = extract_request_path(AQMSHttpClient.get_insert_url())
        current_session = session_bundle
        token_refreshed = False

        while True:
            now = timezone.now()
            started = time.monotonic()
            try:
                exchange = AQMSHttpClient.insert_hourly_batch(
                    station_id=conn.aqms_id,
                    records=payload_list,
                    access_token=current_session.token,
                    aes_key=current_session.secrets.aes_key_bytes,
                    aes_iv=current_session.secrets.aes_iv_bytes,
                )
            except requests.exceptions.RequestException as exc:
                duration_ms = int((time.monotonic() - started) * 1000)
                failure = AQMSFailureClassifier.classify_requests_exception(
                    exc,
                    stage_context="submit",
                    request_path=insert_path,
                    duration_ms=duration_ms,
                )
                cls._apply_batch_failure(
                    conn=conn,
                    credential=credential,
                    rows=valid_rows,
                    failure=failure,
                    now=now,
                )
                return {
                    "status": "unknown_outcome" if failure.is_unknown_outcome else "failed",
                    "confirmed_count": 0,
                    "stop_draining": True,
                }
            except Exception as exc:
                duration_ms = int((time.monotonic() - started) * 1000)
                failure = AQMSFailureClassifier.classify_exception(
                    exc,
                    stage_context="submit",
                    request_path=insert_path,
                    duration_ms=duration_ms,
                )
                cls._apply_batch_failure(
                    conn=conn,
                    credential=credential,
                    rows=valid_rows,
                    failure=failure,
                    now=now,
                )
                return {
                    "status": "failed",
                    "confirmed_count": 0,
                    "stop_draining": True,
                }

            status_code = exchange.response.status_code

            # AQMS returns 404 (or 401/403) when token expired/unauthorized ->
            # evict cached token & retry ONCE with a fresh login.
            if status_code in (404, 401, 403) and not token_refreshed:
                token_refreshed = True
                AQMSAuthService.evict_token(credential.pk)
                try:
                    current_session = AQMSAuthService.get_session(
                        credential,
                        force_refresh=True,
                        trigger=AuthTrigger.SUBMISSION,
                    )
                    continue
                except (AQMSCredentialAuthError, AQMSRemoteUnavailableError, AQMSConfigError) as exc:
                    failure = AQMSFailureClassifier.classify_exception(
                        exc, stage_context="auth"
                    )
                    cls._apply_batch_failure(
                        conn=conn,
                        credential=credential,
                        rows=valid_rows,
                        failure=failure,
                        now=now,
                    )
                    return {
                        "status": "auth_failed" if failure.is_auth_failure else "failed",
                        "confirmed_count": 0,
                        "stop_draining": True,
                    }

            if status_code != 200:
                failure = AQMSFailureClassifier.classify_http_response(
                    exchange.response,
                    stage_context="submit",
                    request_path=exchange.request_path,
                    duration_ms=exchange.duration_ms,
                )
                # Repeated 404 even after fresh token -> station unauthorized or wrong endpoint
                if status_code == 404 and token_refreshed:
                    failure = ClassifiedFailure(
                        failure_stage=FailureStage.HTTP_SUBMIT,
                        error_category=ErrorCategory.AUTH_REJECTED,
                        error_code="http_404_after_reauth",
                        exception_class="HTTPError",
                        is_transient=False,
                        is_unknown_outcome=False,
                        is_auth_failure=False,
                        is_credential_expired=False,
                        requires_attention=True,
                        http_status=404,
                        request_path=exchange.request_path,
                        duration_ms=exchange.duration_ms,
                        sanitized_response=failure.sanitized_response,
                        error_message=(
                            "AQMS returned HTTP 404 (unauthorized access) even after "
                            "refreshing token; check station-to-credential authorization on AQMS."
                        ),
                    )
                cls._apply_batch_failure(
                    conn=conn,
                    credential=credential,
                    rows=valid_rows,
                    failure=failure,
                    now=now,
                )
                return {
                    "status": "unknown_outcome" if failure.is_unknown_outcome else "failed",
                    "confirmed_count": 0,
                    "stop_draining": True,
                }

            # HTTP 200 -> decrypt and verify confirmed datetimes
            try:
                parsed = AQMSHttpClient.parse_insert_success_response(
                    exchange.response,
                    aes_key=current_session.secrets.aes_key_bytes,
                    aes_iv=current_session.secrets.aes_iv_bytes,
                    expected_dates=expected_dates,
                    duration_ms=exchange.duration_ms,
                    request_path=exchange.request_path,
                )
            except Exception as exc:
                failure = AQMSFailureClassifier.classify_exception(
                    exc,
                    stage_context="submit",
                    request_path=exchange.request_path,
                    duration_ms=exchange.duration_ms,
                )
                cls._apply_batch_failure(
                    conn=conn,
                    credential=credential,
                    rows=valid_rows,
                    failure=failure,
                    now=now,
                )
                return {
                    "status": "response_invalid",
                    "confirmed_count": 0,
                    "stop_draining": True,
                }

            confirmed_rows = [
                row_by_date[d] for d in sorted(parsed.confirmed_dates) if d in row_by_date
            ]
            unconfirmed_rows = [
                row_by_date[d]
                for d in sorted(parsed.unconfirmed_dates)
                if d in row_by_date
            ]

            return cls._commit_batch_success_safe(
                conn=conn,
                credential=credential,
                all_rows=valid_rows,
                confirmed_rows=confirmed_rows,
                unconfirmed_rows=unconfirmed_rows,
                parsed_summary=parsed.decrypted_summary,
                confirmed_dates=sorted(parsed.confirmed_dates),
                unconfirmed_dates=sorted(parsed.unconfirmed_dates),
                duration_ms=exchange.duration_ms,
                request_path=exchange.request_path,
                now=now,
            )

    @classmethod
    def _commit_batch_success_safe(
        cls,
        *,
        conn: AQMSDeviceConnection,
        credential: AQMSCredential,
        all_rows: list[AQMSPendingHour],
        confirmed_rows: list[AQMSPendingHour],
        unconfirmed_rows: list[AQMSPendingHour],
        parsed_summary: str,
        confirmed_dates: list[str],
        unconfirmed_dates: list[str],
        duration_ms: int,
        request_path: str,
        now,
    ) -> dict[str, object]:
        """
        Persist confirmed submission state after HTTP 200.
        Retries ONLY the local DB transaction briefly on transient DB errors so
        we avoid unnecessarily resubmitting already-accepted measurements.
        """
        is_partial = len(unconfirmed_rows) > 0
        outcome = (
            SubmissionOutcome.PARTIAL_SUCCESS
            if is_partial
            else SubmissionOutcome.SUCCESS
        )
        period_start = min(r.measurement_hour for r in all_rows)
        period_end = max(r.measurement_hour for r in all_rows)
        max_confirmed_hour = max(r.measurement_hour for r in confirmed_rows)
        max_attempt = max(r.attempt_count for r in all_rows)
        latest_closed = AQMSRecoveryService.latest_closed_hour(now)
        is_backfill = len(all_rows) > 1 or period_start < latest_closed

        last_db_exc: Exception | None = None
        for db_try in range(3):
            try:
                with transaction.atomic():
                    AQMSPendingHour.objects.filter(
                        id__in=[r.pk for r in confirmed_rows]
                    ).delete()

                    next_unconfirmed_retry = None
                    if unconfirmed_rows:
                        delay = compute_retry_delay_seconds(max_attempt)
                        next_unconfirmed_retry = now + timedelta(seconds=delay)
                        AQMSPendingHour.objects.filter(
                            id__in=[r.pk for r in unconfirmed_rows]
                        ).update(
                            status=PendingHourStatus.RETRY_SCHEDULED,
                            locked_at=None,
                            next_retry_at=next_unconfirmed_retry,
                            last_failure_stage=FailureStage.AQMS_APPLICATION,
                            last_error_category=ErrorCategory.AQMS_PAYLOAD_REJECTED,
                            last_http_status=200,
                            last_error_message=(
                                "Hour was not included in AQMS HTTP 200 confirmation list; "
                                "kept pending for retry."
                            ),
                            updated_at=now,
                        )

                    conn_locked = AQMSDeviceConnection.objects.select_for_update().get(
                        pk=conn.pk
                    )
                    if conn_locked.first_data_sent is None:
                        conn_locked.first_data_sent = now
                    conn_locked.last_data_sent = now
                    conn_locked.last_attempt_at = now
                    if (
                        conn_locked.last_submitted_hour is None
                        or max_confirmed_hour > conn_locked.last_submitted_hour
                    ):
                        conn_locked.last_submitted_hour = max_confirmed_hour

                    if is_partial:
                        conn_locked.connection_health = ConnectionHealth.DEGRADED
                        conn_locked.next_retry_at = next_unconfirmed_retry
                        conn_locked.last_failure_at = now
                        conn_locked.last_failure_stage = FailureStage.AQMS_APPLICATION
                        conn_locked.last_error_category = ErrorCategory.AQMS_PAYLOAD_REJECTED
                        conn_locked.last_http_status = 200
                        conn_locked.last_error_message = (
                            f"Partial batch acceptance: {len(confirmed_rows)}/{len(all_rows)} "
                            "hours confirmed by AQMS."
                        )
                    else:
                        has_perm_errors = AQMSPendingHour.objects.filter(
                            connection=conn_locked,
                            status__in=(
                                PendingHourStatus.FAILED_PERMANENT,
                                PendingHourStatus.NEEDS_CORRECTION,
                            ),
                        ).exists()
                        conn_locked.connection_health = (
                            ConnectionHealth.ERROR
                            if has_perm_errors
                            else ConnectionHealth.HEALTHY
                        )
                        conn_locked.consecutive_failures = 0
                        conn_locked.next_retry_at = None
                        conn_locked.last_failure_stage = FailureStage.NONE
                        conn_locked.last_error_category = ErrorCategory.NONE
                        conn_locked.last_http_status = 200
                        conn_locked.last_error_message = ""

                    conn_locked.save()

                    # Mark credential communication healthy
                    cred_updates = {
                        "last_connection_success_at": now,
                        "updated_at": now,
                    }
                    if credential.auth_status == CredentialAuthStatus.TEMPORARILY_UNAVAILABLE:
                        cred_updates["auth_status"] = CredentialAuthStatus.VALID
                    AQMSCredential.objects.filter(pk=credential.pk).update(**cred_updates)

                    AQMSSubmissionLog.objects.create(
                        connection=conn_locked,
                        device=conn_locked.device,
                        credential=credential,
                        aqms_id_snapshot=conn_locked.aqms_id,
                        outcome=outcome,
                        period_start=period_start,
                        period_end=period_end,
                        record_count=len(all_rows),
                        accepted_count=len(confirmed_rows),
                        is_backfill=is_backfill,
                        retry_attempt=min(max_attempt, 32767),
                        failure_stage=(
                            FailureStage.AQMS_APPLICATION if is_partial else FailureStage.NONE
                        ),
                        error_category=(
                            ErrorCategory.AQMS_PAYLOAD_REJECTED
                            if is_partial
                            else ErrorCategory.NONE
                        ),
                        http_status=200,
                        request_path=request_path,
                        duration_ms=duration_ms,
                        sanitized_response=parsed_summary,
                        error_message=(
                            f"{len(unconfirmed_rows)} hour(s) not confirmed in AQMS response."
                            if is_partial
                            else ""
                        ),
                        submitted_hours_summary={
                            "confirmed": confirmed_dates,
                            "unconfirmed": unconfirmed_dates,
                        },
                    )
                last_db_exc = None
                break
            except (OperationalError, InterfaceError, DatabaseError) as exc:
                last_db_exc = exc
                time.sleep(0.25 * (db_try + 1))

        if last_db_exc is not None:
            log_event(
                logger,
                logging.ERROR,
                "aqms_local_persistence_failed_after_http_200",
                connection_id=conn.pk,
                aqms_id=conn.aqms_id,
                credential_id=credential.pk,
                confirmed_count=len(confirmed_rows),
                error=str(last_db_exc),
            )
            return {
                "status": "local_db_error",
                "confirmed_count": 0,
                "stop_draining": True,
            }

        log_event(
            logger,
            logging.INFO if not is_partial else logging.WARNING,
            "aqms_batch_submitted",
            connection_id=conn.pk,
            aqms_id=conn.aqms_id,
            credential_id=credential.pk,
            outcome=outcome,
            confirmed=len(confirmed_rows),
            total=len(all_rows),
            duration_ms=duration_ms,
            is_backfill=is_backfill,
        )
        return {
            "status": outcome,
            "confirmed_count": len(confirmed_rows),
            "stop_draining": is_partial,
        }

    @classmethod
    def _apply_batch_failure(
        cls,
        *,
        conn: AQMSDeviceConnection,
        credential: AQMSCredential | None,
        rows: list[AQMSPendingHour],
        failure: ClassifiedFailure,
        now,
        write_submission_log: bool = True,
    ) -> None:
        if not rows:
            return

        period_start = min(r.measurement_hour for r in rows)
        period_end = max(r.measurement_hour for r in rows)
        max_attempt = max(r.attempt_count for r in rows)
        latest_closed = AQMSRecoveryService.latest_closed_hour(now)
        is_backfill = len(rows) > 1 or period_start < latest_closed

        next_retry_at = None
        if failure.is_auth_failure or failure.is_credential_expired:
            row_status = PendingHourStatus.PAUSED_AUTH
            conn_health = ConnectionHealth.AUTH_BLOCKED
            outcome = SubmissionOutcome.FAILED
        elif failure.is_unknown_outcome:
            delay = compute_retry_delay_seconds(
                max_attempt, retry_after_seconds=failure.retry_after_seconds
            )
            next_retry_at = now + timedelta(seconds=delay)
            row_status = PendingHourStatus.UNKNOWN_OUTCOME
            conn_health = ConnectionHealth.DEGRADED
            outcome = SubmissionOutcome.UNKNOWN_OUTCOME
        elif failure.is_transient:
            delay = compute_retry_delay_seconds(
                max_attempt, retry_after_seconds=failure.retry_after_seconds
            )
            next_retry_at = now + timedelta(seconds=delay)
            row_status = PendingHourStatus.RETRY_SCHEDULED
            conn_health = ConnectionHealth.DEGRADED
            outcome = SubmissionOutcome.FAILED
        else:
            row_status = PendingHourStatus.FAILED_PERMANENT
            conn_health = ConnectionHealth.ERROR
            outcome = SubmissionOutcome.FAILED

        with transaction.atomic():
            AQMSPendingHour.objects.filter(id__in=[r.pk for r in rows]).update(
                status=row_status,
                locked_at=None,
                next_retry_at=next_retry_at,
                last_failure_stage=failure.failure_stage,
                last_error_category=failure.error_category,
                last_http_status=failure.http_status,
                last_error_message=failure.error_message,
                updated_at=now,
            )

            conn_locked = AQMSDeviceConnection.objects.select_for_update().get(pk=conn.pk)
            conn_locked.last_attempt_at = now
            conn_locked.last_failure_at = now
            conn_locked.last_failure_stage = failure.failure_stage
            conn_locked.last_error_category = failure.error_category
            conn_locked.last_http_status = failure.http_status
            conn_locked.last_error_message = failure.error_message
            conn_locked.consecutive_failures += 1
            conn_locked.connection_health = conn_health
            conn_locked.next_retry_at = next_retry_at
            conn_locked.save()

            if (
                credential is not None
                and failure.is_transient
                and failure.failure_stage
                in (
                    FailureStage.NETWORK_DNS,
                    FailureStage.NETWORK_CONNECT,
                    FailureStage.NETWORK_READ,
                    FailureStage.HTTP_SUBMIT,
                )
            ):
                # Remote server outage: record temporarily_unavailable without invalidating credential
                AQMSCredential.objects.filter(
                    pk=credential.pk,
                    auth_status__in=(
                        CredentialAuthStatus.VALID,
                        CredentialAuthStatus.UNKNOWN,
                        CredentialAuthStatus.TEMPORARILY_UNAVAILABLE,
                    ),
                ).update(
                    auth_status=CredentialAuthStatus.TEMPORARILY_UNAVAILABLE,
                    last_failure_at=now,
                    last_failure_stage=failure.failure_stage,
                    last_error_category=failure.error_category,
                    last_http_status=failure.http_status,
                    last_error_message=failure.error_message,
                    updated_at=now,
                )

            if write_submission_log:
                AQMSSubmissionLog.objects.create(
                    connection=conn_locked,
                    device=conn_locked.device,
                    credential=credential,
                    aqms_id_snapshot=conn_locked.aqms_id,
                    outcome=outcome,
                    period_start=period_start,
                    period_end=period_end,
                    record_count=len(rows),
                    accepted_count=0,
                    is_backfill=is_backfill,
                    retry_attempt=min(max_attempt, 32767),
                    failure_stage=failure.failure_stage,
                    error_category=failure.error_category,
                    error_code=failure.error_code,
                    exception_class=failure.exception_class,
                    is_transient=failure.is_transient,
                    http_status=failure.http_status,
                    request_path=failure.request_path,
                    duration_ms=failure.duration_ms,
                    sanitized_response=failure.sanitized_response,
                    error_message=failure.error_message,
                    submitted_hours_summary={
                        "hours": [
                            normalize_hour_bucket(r.measurement_hour).isoformat()
                            for r in rows
                        ]
                    },
                )

        log_event(
            logger,
            logging.WARNING if failure.is_transient else logging.ERROR,
            "aqms_batch_failed",
            connection_id=conn.pk,
            aqms_id=conn.aqms_id,
            credential_id=credential.pk if credential else None,
            outcome=outcome,
            stage=failure.failure_stage,
            category=failure.error_category,
            http_status=failure.http_status,
            record_count=len(rows),
            retry_at=next_retry_at.isoformat() if next_retry_at else None,
        )
