"""
Credential-level authentication, Redis token caching & synchronization,
failure diagnostics, and periodic auth-recheck orchestration.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
import logging
import time
import uuid

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
import requests

from para_backend.logging_config import log_event
from ...constants import (
    AQMS_AUTH_LOCK_TTL_SECONDS,
    AQMS_CRED_COOLDOWN_PREFIX,
    AQMS_MIN_TOKEN_TTL_SECONDS,
    AQMS_TOKEN_CACHE_PREFIX,
    AQMS_TOKEN_LOCK_PREFIX,
    AQMS_TOKEN_SAFETY_BUFFER_SECONDS,
    AQMS_TRANSIENT_COOLDOWN_SECONDS,
)
from ...crypto import CredentialVault, DecryptedAQMSSecrets
from ...exceptions import (
    AQMSConfigError,
    AQMSCredentialAuthError,
    AQMSRemoteUnavailableError,
    ClassifiedFailure,
)
from ...models import (
    AQMSAuthLog,
    AQMSConfig,
    AQMSCredential,
    AQMSDeviceConnection,
    AQMSPendingHour,
    AuthOutcome,
    AuthTrigger,
    ConnectionHealth,
    CredentialAuthStatus,
    ErrorCategory,
    FailureStage,
    PendingHourStatus,
)
from .failure_classifier import AQMSFailureClassifier, extract_request_path, sanitize_text
from .http_client import AQMSHttpClient

logger = logging.getLogger("para_backend.aqms.outbound")


@dataclass(frozen=True)
class AuthSessionBundle:
    token: str
    secrets: DecryptedAQMSSecrets
    from_cache: bool


class AQMSAuthService:
    """
    Manages AQMS authentication per ``AQMSCredential``.

    - Shares one cached Bearer token across all devices assigned to the same
      credential until shortly before ``expires_in``.
    - Uses ``cache.add`` locking (compatible with both Redis and ``LocMemCache``)
      so ~20 sibling devices do not trigger simultaneous login storms.
    - Never marks a valid credential as expired/invalid due to remote 503 or
      network outages.
    - Pauses affected devices' pending hours cleanly when a credential is
      expired or auth-rejected, and resumes them automatically once auth
      recovers.
    """

    @staticmethod
    def _token_cache_key(credential_id: int) -> str:
        return f"{AQMS_TOKEN_CACHE_PREFIX}:{credential_id}"

    @staticmethod
    def _lock_key(credential_id: int) -> str:
        return f"{AQMS_TOKEN_LOCK_PREFIX}:{credential_id}"

    @staticmethod
    def _cooldown_key(credential_id: int) -> str:
        return f"{AQMS_CRED_COOLDOWN_PREFIX}:{credential_id}"

    @classmethod
    def evict_token(cls, credential_id: int) -> None:
        try:
            cache.delete(cls._token_cache_key(credential_id))
        except Exception:
            pass

    @classmethod
    def _get_cached_token(cls, credential_id: int) -> str | None:
        try:
            token = cache.get(cls._token_cache_key(credential_id))
            return token if isinstance(token, str) and token else None
        except Exception:
            return None

    @classmethod
    def _set_cached_token(cls, credential_id: int, token: str, expires_in: int) -> None:
        ttl = max(
            int(expires_in) - AQMS_TOKEN_SAFETY_BUFFER_SECONDS,
            AQMS_MIN_TOKEN_TTL_SECONDS,
        )
        try:
            cache.set(cls._token_cache_key(credential_id), token, timeout=ttl)
        except Exception:
            pass

    @classmethod
    def _set_transient_cooldown(cls, credential_id: int, seconds: int) -> None:
        try:
            cache.set(
                cls._cooldown_key(credential_id),
                True,
                timeout=max(int(seconds), 10),
            )
        except Exception:
            pass

    @classmethod
    def _is_in_transient_cooldown(cls, credential_id: int) -> bool:
        try:
            return bool(cache.get(cls._cooldown_key(credential_id)))
        except Exception:
            return False

    @classmethod
    def _acquire_auth_lock(cls, credential_id: int, *, wait_seconds: float = 5.0) -> str | None:
        """
        Try to acquire a short-lived lock via ``cache.add``.
        Returns lock token if acquired, ``""`` if cache is unavailable (proceed
        without lock), or ``None`` if another worker still holds the lock after
        waiting.
        """
        lock_key = cls._lock_key(credential_id)
        lock_token = uuid.uuid4().hex
        deadline = time.monotonic() + wait_seconds

        while True:
            try:
                acquired = cache.add(
                    lock_key, lock_token, timeout=AQMS_AUTH_LOCK_TTL_SECONDS
                )
            except Exception:
                return ""

            if acquired is True:
                return lock_token
            if acquired is None:
                # django-redis with IGNORE_EXCEPTIONS=True returns None when Redis is down.
                return ""
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.15)

    @classmethod
    def _release_auth_lock(cls, credential_id: int, lock_token: str | None) -> None:
        if not lock_token:
            return
        lock_key = cls._lock_key(credential_id)
        try:
            if cache.get(lock_key) == lock_token:
                cache.delete(lock_key)
        except Exception:
            pass

    @classmethod
    def _next_recheck_timestamp(cls, consecutive_failures: int) -> timezone.datetime:
        cfg = AQMSConfig.get_effective()
        base_min = int(cfg["auth_recheck_interval_minutes"])
        max_min = int(getattr(settings, "AQMS_AUTH_RECHECK_MAX_INTERVAL_MINUTES", 360))
        multiplier = 2 ** min(max(consecutive_failures - 1, 0), 4)
        interval_min = min(base_min * multiplier, max_min)
        return timezone.now() + timedelta(minutes=interval_min)

    @classmethod
    def _record_auth_log(
        cls,
        credential: AQMSCredential,
        *,
        outcome: str,
        trigger: str,
        http_status: int | None = None,
        request_path: str = "",
        duration_ms: int | None = None,
        token_expires_in: int | None = None,
        failure: ClassifiedFailure | None = None,
    ) -> AQMSAuthLog:
        return AQMSAuthLog.objects.create(
            credential=credential,
            outcome=outcome,
            trigger=trigger,
            failure_stage=failure.failure_stage if failure else FailureStage.NONE,
            error_category=failure.error_category if failure else ErrorCategory.NONE,
            error_code=failure.error_code if failure else "",
            exception_class=failure.exception_class if failure else "",
            is_transient=failure.is_transient if failure else None,
            http_status=(
                http_status
                if http_status is not None
                else (failure.http_status if failure else None)
            ),
            request_path=request_path or (failure.request_path if failure else ""),
            duration_ms=(
                duration_ms
                if duration_ms is not None
                else (failure.duration_ms if failure else None)
            ),
            token_expires_in=token_expires_in,
            sanitized_response=failure.sanitized_response if failure else "",
            error_message=failure.error_message if failure else "",
        )

    @classmethod
    def pause_devices_for_credential(
        cls,
        credential: AQMSCredential,
        *,
        error_category: str,
        error_message: str,
    ) -> int:
        """
        Transition pending/retrying hours of all active connections using
        ``credential`` into ``PAUSED_AUTH`` so workers stop hammering AQMS while
        the credential is invalid/expired. Pending hours remain preserved.
        """
        now = timezone.now()
        conn_ids = list(
            AQMSDeviceConnection.objects.filter(
                credential=credential,
                is_active=True,
            ).values_list("id", flat=True)
        )
        if not conn_ids:
            return 0

        AQMSDeviceConnection.objects.filter(id__in=conn_ids).update(
            connection_health=ConnectionHealth.AUTH_BLOCKED,
            last_failure_at=now,
            last_failure_stage=FailureStage.HTTP_AUTH,
            last_error_category=error_category,
            last_error_message=sanitize_text(error_message),
            updated_at=now,
        )
        return AQMSPendingHour.objects.filter(
            connection_id__in=conn_ids,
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
            last_error_category=error_category,
            last_error_message=sanitize_text(error_message),
            updated_at=now,
        )

    @classmethod
    def unpause_devices_for_credential(cls, credential: AQMSCredential) -> list[int]:
        """
        Unpause all ``PAUSED_AUTH`` pending hours for active devices currently
        assigned to ``credential`` after authentication recovers.
        Returns connection IDs that have pending work ready to dispatch.
        """
        now = timezone.now()
        conn_ids = list(
            AQMSDeviceConnection.objects.filter(
                credential=credential,
                is_active=True,
            ).values_list("id", flat=True)
        )
        if not conn_ids:
            return []

        AQMSPendingHour.objects.filter(
            connection_id__in=conn_ids,
            status=PendingHourStatus.PAUSED_AUTH,
        ).update(
            status=PendingHourStatus.PENDING,
            next_retry_at=None,
            updated_at=now,
        )
        AQMSDeviceConnection.objects.filter(
            id__in=conn_ids,
            connection_health=ConnectionHealth.AUTH_BLOCKED,
        ).update(
            connection_health=ConnectionHealth.DEGRADED,
            updated_at=now,
        )
        return list(
            AQMSPendingHour.objects.filter(
                connection_id__in=conn_ids,
                status__in=(
                    PendingHourStatus.PENDING,
                    PendingHourStatus.RETRY_SCHEDULED,
                    PendingHourStatus.UNKNOWN_OUTCOME,
                ),
            )
            .values_list("connection_id", flat=True)
            .distinct()
        )

    @classmethod
    def get_session(
        cls,
        credential: AQMSCredential,
        *,
        force_refresh: bool = False,
        allow_recheck_blocked: bool = False,
        trigger: str = AuthTrigger.SUBMISSION,
    ) -> AuthSessionBundle:
        """
        Return a valid ``AuthSessionBundle`` (Bearer token + decrypted AES secrets)
        for ``credential``, reusing the cached token whenever possible.
        """
        if not credential.is_active and not allow_recheck_blocked:
            raise AQMSCredentialAuthError(
                f"AQMS credential '{credential.label}' is deactivated.",
                error_code="credential_inactive",
            )

        # Decrypt secrets first so missing/corrupt secret errors surface cleanly
        secrets = CredentialVault.decrypt_credential(credential)

        if not allow_recheck_blocked:
            if credential.is_date_expired():
                if credential.auth_status != CredentialAuthStatus.EXPIRED:
                    now = timezone.now()
                    credential.auth_status = CredentialAuthStatus.EXPIRED
                    credential.last_failure_at = now
                    credential.last_failure_stage = FailureStage.HTTP_AUTH
                    credential.last_error_category = ErrorCategory.CREDENTIAL_EXPIRED
                    credential.last_error_message = (
                        f"Credential expired on {credential.expiration_date}."
                    )
                    credential.next_auth_recheck_at = cls._next_recheck_timestamp(
                        credential.consecutive_auth_failures + 1
                    )
                    credential.save(
                        update_fields=[
                            "auth_status",
                            "last_failure_at",
                            "last_failure_stage",
                            "last_error_category",
                            "last_error_message",
                            "next_auth_recheck_at",
                            "updated_at",
                        ]
                    )
                raise AQMSCredentialAuthError(
                    f"AQMS credential '{credential.label}' expired on {credential.expiration_date}.",
                    is_expired=True,
                    error_code="credential_date_expired",
                )

            if credential.auth_status in (
                CredentialAuthStatus.EXPIRED,
                CredentialAuthStatus.AUTH_FAILED,
            ):
                raise AQMSCredentialAuthError(
                    f"AQMS credential '{credential.label}' is currently in '{credential.auth_status}' "
                    "state; submissions are paused until recheck succeeds.",
                    is_expired=(credential.auth_status == CredentialAuthStatus.EXPIRED),
                    error_code=credential.auth_status,
                )

        if not force_refresh:
            cached = cls._get_cached_token(credential.pk)
            if cached:
                return AuthSessionBundle(token=cached, secrets=secrets, from_cache=True)

            if cls._is_in_transient_cooldown(credential.pk):
                raise AQMSRemoteUnavailableError(
                    f"AQMS login for '{credential.label}' is in transient cooldown after a recent remote outage.",
                    error_code="auth_transient_cooldown",
                    retry_after_seconds=AQMS_TRANSIENT_COOLDOWN_SECONDS,
                )

        lock_token = cls._acquire_auth_lock(credential.pk)
        if lock_token is None:
            # Sibling worker is still authenticating; check if token appeared
            cached = cls._get_cached_token(credential.pk)
            if cached:
                return AuthSessionBundle(token=cached, secrets=secrets, from_cache=True)
            raise AQMSRemoteUnavailableError(
                f"Timed out waiting for concurrent auth lock on credential '{credential.label}'.",
                error_code="auth_lock_busy",
                retry_after_seconds=15,
            )

        try:
            if not force_refresh:
                cached = cls._get_cached_token(credential.pk)
                if cached:
                    return AuthSessionBundle(
                        token=cached, secrets=secrets, from_cache=True
                    )
                # Reload credential state in case sibling worker just marked it failed/expired
                credential.refresh_from_db()
                if not allow_recheck_blocked and credential.is_submission_blocked():
                    raise AQMSCredentialAuthError(
                        f"AQMS credential '{credential.label}' became unavailable ({credential.auth_status}).",
                        is_expired=(
                            credential.auth_status == CredentialAuthStatus.EXPIRED
                            or credential.is_date_expired()
                        ),
                        error_code=credential.auth_status,
                    )
                if cls._is_in_transient_cooldown(credential.pk):
                    raise AQMSRemoteUnavailableError(
                        f"AQMS login for '{credential.label}' entered transient cooldown.",
                        error_code="auth_transient_cooldown",
                        retry_after_seconds=AQMS_TRANSIENT_COOLDOWN_SECONDS,
                    )

            token = cls._perform_login(
                credential=credential,
                secrets=secrets,
                trigger=trigger,
            )
            return AuthSessionBundle(token=token, secrets=secrets, from_cache=False)
        finally:
            cls._release_auth_lock(credential.pk, lock_token)

    @classmethod
    def _perform_login(
        cls,
        *,
        credential: AQMSCredential,
        secrets: DecryptedAQMSSecrets,
        trigger: str,
    ) -> str:
        login_url = AQMSHttpClient.get_login_url()
        request_path = extract_request_path(login_url)
        now = timezone.now()
        started = time.monotonic()

        try:
            exchange = AQMSHttpClient.login(
                username=secrets.username,
                password=secrets.password,
            )
        except requests.exceptions.RequestException as exc:
            duration_ms = int((time.monotonic() - started) * 1000)
            failure = AQMSFailureClassifier.classify_requests_exception(
                exc,
                stage_context="auth",
                request_path=request_path,
                duration_ms=duration_ms,
            )
            cls._handle_auth_failure(credential, failure, trigger=trigger, now=now)
            raise cls._exception_from_failure(failure) from exc

        response = exchange.response
        status_code = response.status_code

        if status_code == 200:
            try:
                body = response.json()
                token = body["access_token"]
                expires_in = int(body.get("expires_in") or 1800)
                if not isinstance(token, str) or not token.strip():
                    raise ValueError("Empty access_token in AQMS login response.")
            except Exception as exc:
                failure = ClassifiedFailure(
                    failure_stage=FailureStage.AQMS_APPLICATION,
                    error_category=ErrorCategory.RESPONSE_PARSE_ERROR,
                    error_code="invalid_login_response",
                    exception_class=exc.__class__.__name__,
                    is_transient=False,
                    is_unknown_outcome=False,
                    is_auth_failure=False,
                    is_credential_expired=False,
                    requires_attention=True,
                    http_status=200,
                    request_path=exchange.request_path,
                    duration_ms=exchange.duration_ms,
                    sanitized_response=sanitize_text(getattr(response, "text", "")),
                    error_message=f"AQMS login returned HTTP 200 but invalid token payload: {exc}",
                )
                cls._handle_auth_failure(credential, failure, trigger=trigger, now=now)
                raise AQMSConfigError(
                    failure.error_message,
                    error_code=failure.error_code,
                    http_status=200,
                ) from exc

            cls._set_cached_token(credential.pk, token, expires_in)
            try:
                cache.delete(cls._cooldown_key(credential.pk))
            except Exception:
                pass

            was_blocked = credential.auth_status in (
                CredentialAuthStatus.EXPIRED,
                CredentialAuthStatus.AUTH_FAILED,
            )
            credential.auth_status = CredentialAuthStatus.VALID
            credential.last_auth_attempt_at = now
            credential.last_auth_success_at = now
            credential.last_connection_success_at = now
            credential.consecutive_auth_failures = 0
            credential.next_auth_recheck_at = None
            credential.last_failure_stage = FailureStage.NONE
            credential.last_error_category = ErrorCategory.NONE
            credential.last_http_status = 200
            credential.last_error_message = ""
            credential.save(
                update_fields=[
                    "auth_status",
                    "last_auth_attempt_at",
                    "last_auth_success_at",
                    "last_connection_success_at",
                    "consecutive_auth_failures",
                    "next_auth_recheck_at",
                    "last_failure_stage",
                    "last_error_category",
                    "last_http_status",
                    "last_error_message",
                    "updated_at",
                ]
            )
            cls._record_auth_log(
                credential,
                outcome=AuthOutcome.SUCCESS,
                trigger=trigger,
                http_status=200,
                request_path=exchange.request_path,
                duration_ms=exchange.duration_ms,
                token_expires_in=expires_in,
            )
            log_event(
                logger,
                logging.INFO,
                "aqms_auth_success",
                credential_id=credential.pk,
                label=credential.label,
                trigger=trigger,
                duration_ms=exchange.duration_ms,
                expires_in=expires_in,
            )
            if was_blocked:
                cls.unpause_devices_for_credential(credential)
            return token

        failure = AQMSFailureClassifier.classify_http_response(
            response,
            stage_context="auth",
            request_path=exchange.request_path,
            duration_ms=exchange.duration_ms,
        )
        cls._handle_auth_failure(credential, failure, trigger=trigger, now=now)
        raise cls._exception_from_failure(failure)

    @classmethod
    def _handle_auth_failure(
        cls,
        credential: AQMSCredential,
        failure: ClassifiedFailure,
        *,
        trigger: str,
        now,
    ) -> None:
        cls.evict_token(credential.pk)
        credential.last_auth_attempt_at = now
        credential.last_failure_at = now
        credential.last_failure_stage = failure.failure_stage
        credential.last_error_category = failure.error_category
        credential.last_http_status = failure.http_status
        credential.last_error_message = failure.error_message

        if failure.is_credential_expired:
            credential.auth_status = CredentialAuthStatus.EXPIRED
            credential.consecutive_auth_failures += 1
            credential.next_auth_recheck_at = cls._next_recheck_timestamp(
                credential.consecutive_auth_failures
            )
            outcome = AuthOutcome.CREDENTIAL_EXPIRED
        elif failure.is_auth_failure:
            credential.auth_status = CredentialAuthStatus.AUTH_FAILED
            credential.consecutive_auth_failures += 1
            credential.next_auth_recheck_at = cls._next_recheck_timestamp(
                credential.consecutive_auth_failures
            )
            outcome = AuthOutcome.FAILED
        elif failure.is_transient:
            # Remote outage MUST NOT mark a valid credential expired or permanently invalid.
            if credential.auth_status not in (
                CredentialAuthStatus.EXPIRED,
                CredentialAuthStatus.AUTH_FAILED,
            ):
                credential.auth_status = CredentialAuthStatus.TEMPORARILY_UNAVAILABLE
            cooldown = failure.retry_after_seconds or AQMS_TRANSIENT_COOLDOWN_SECONDS
            cls._set_transient_cooldown(credential.pk, cooldown)
            outcome = AuthOutcome.TEMPORARILY_UNAVAILABLE
        else:
            outcome = AuthOutcome.FAILED

        credential.save(
            update_fields=[
                "auth_status",
                "last_auth_attempt_at",
                "last_failure_at",
                "last_failure_stage",
                "last_error_category",
                "last_http_status",
                "last_error_message",
                "consecutive_auth_failures",
                "next_auth_recheck_at",
                "updated_at",
            ]
        )

        cls._record_auth_log(
            credential,
            outcome=outcome,
            trigger=trigger,
            failure=failure,
        )

        if failure.is_auth_failure or failure.is_credential_expired:
            cls.pause_devices_for_credential(
                credential,
                error_category=failure.error_category,
                error_message=failure.error_message,
            )

        log_event(
            logger,
            logging.WARNING if failure.is_transient else logging.ERROR,
            "aqms_auth_failed",
            credential_id=credential.pk,
            label=credential.label,
            trigger=trigger,
            outcome=outcome,
            stage=failure.failure_stage,
            category=failure.error_category,
            http_status=failure.http_status,
            duration_ms=failure.duration_ms,
        )

    @staticmethod
    def _exception_from_failure(failure: ClassifiedFailure) -> Exception:
        if failure.is_auth_failure or failure.is_credential_expired:
            return AQMSCredentialAuthError(
                failure.error_message,
                is_expired=failure.is_credential_expired,
                error_code=failure.error_code,
                http_status=failure.http_status,
                sanitized_response=failure.sanitized_response,
                duration_ms=failure.duration_ms,
                request_path=failure.request_path,
            )
        if failure.is_transient:
            return AQMSRemoteUnavailableError(
                failure.error_message,
                retry_after_seconds=failure.retry_after_seconds,
                is_unknown_outcome=failure.is_unknown_outcome,
                error_code=failure.error_code,
                http_status=failure.http_status,
                sanitized_response=failure.sanitized_response,
                duration_ms=failure.duration_ms,
                request_path=failure.request_path,
            )
        return AQMSConfigError(
            failure.error_message,
            error_code=failure.error_code,
            http_status=failure.http_status,
            sanitized_response=failure.sanitized_response,
            duration_ms=failure.duration_ms,
            request_path=failure.request_path,
        )

    @classmethod
    def test_credential(
        cls,
        credential: AQMSCredential,
        *,
        trigger: str = AuthTrigger.MANUAL_TEST,
    ) -> dict[str, object]:
        """
        Force a live authentication attempt against AQMS (used by manual test
        endpoint and periodic credential recheck task).
        """
        try:
            cls.get_session(
                credential,
                force_refresh=True,
                allow_recheck_blocked=True,
                trigger=trigger,
            )
            credential.refresh_from_db()
            unpaused_conn_ids = cls.unpause_devices_for_credential(credential)
            return {
                "success": True,
                "auth_status": credential.auth_status,
                "unpaused_connection_ids": unpaused_conn_ids,
                "error_category": "",
                "error_message": "",
            }
        except Exception as exc:
            credential.refresh_from_db()
            return {
                "success": False,
                "auth_status": credential.auth_status,
                "unpaused_connection_ids": [],
                "failure_stage": credential.last_failure_stage,
                "error_category": credential.last_error_category,
                "http_status": credential.last_http_status,
                "error_message": credential.last_error_message or sanitize_text(str(exc)),
            }

    @classmethod
    def recheck_due_credentials(cls) -> dict[str, object]:
        """
        Periodically recheck active credentials in ``AUTH_FAILED`` or ``EXPIRED``
        whose ``next_auth_recheck_at <= now``. On success, unpauses affected
        devices and returns their connection IDs for recovery dispatch.
        """
        now = timezone.now()
        due_credentials = list(
            AQMSCredential.objects.filter(
                is_active=True,
                auth_status__in=(
                    CredentialAuthStatus.AUTH_FAILED,
                    CredentialAuthStatus.EXPIRED,
                ),
            ).filter(
                next_auth_recheck_at__lte=now,
            )
            | AQMSCredential.objects.filter(
                is_active=True,
                auth_status__in=(
                    CredentialAuthStatus.AUTH_FAILED,
                    CredentialAuthStatus.EXPIRED,
                ),
                next_auth_recheck_at__isnull=True,
            )
        )
        # Deduplicate while preserving order
        seen_ids: set[int] = set()
        recovered_connections: list[int] = []
        checked = 0
        recovered_creds = 0

        for cred in due_credentials:
            if cred.pk in seen_ids or not cred.has_complete_secrets:
                continue
            seen_ids.add(cred.pk)
            checked += 1
            result = cls.test_credential(cred, trigger=AuthTrigger.PERIODIC_RECHECK)
            if result["success"]:
                recovered_creds += 1
                recovered_connections.extend(result["unpaused_connection_ids"])

        return {
            "checked": checked,
            "recovered_credentials": recovered_creds,
            "connection_ids_to_dispatch": sorted(set(recovered_connections)),
        }
