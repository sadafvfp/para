"""
Comprehensive logging, failure classification, and deduplicated email alerting
for Shiraz Municipality data forwarding (``forwards_to_municipality=True``).

All requests are recorded to ``logs/municipality_shrz/access.log`` (one clean
line per attempt) and all warnings, retries, errors, alerts, and recoveries are
recorded to ``logs/municipality_shrz/error.log``.

Alert deduplication uses a PostgreSQL ``MunicipalityAlertState`` table paired
with short-lived Redis locks and counters so:
- Multi-day outages send ONE alert email on incident start (and optional
  recovery email when forwarding succeeds again) instead of flooding inboxes.
- Concurrent gevent greenlets never race to send duplicate emails.
- Healthy traffic performs ZERO database queries.
- Operators can toggle email notifications on/off live in Django Admin via
  ``MunicipalityAlertConfig`` (with an env var master switch in settings).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
import logging
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone
import requests

from para_backend.logging_config import (
    MUNICIPALITY_ACCESS_LOGGER,
    MUNICIPALITY_ERROR_LOGGER,
    log_event,
    redact_text,
)

from .exceptions import (
    MunicipalityAPIError,
    MunicipalityClientError,
    MunicipalityConfigError,
    UnsupportedMunicipalityDevice,
)
from .models.municipality import (
    MUNICIPALITY_ALERT_CONFIG_CACHE_KEY,
    MUNICIPALITY_ALERT_OPEN_CACHE_KEY,
    MunicipalityAlertConfig,
    MunicipalityAlertState,
)
from .utils import (
    format_duration as _format_duration,
    parse_email_list,
    refresh_db_connections as _refresh_db_connections,
)

access_logger = logging.getLogger(MUNICIPALITY_ACCESS_LOGGER)
error_logger = logging.getLogger(MUNICIPALITY_ERROR_LOGGER)

_LOCK_TTL_SECONDS = 15
_CONFIG_CACHE_TTL_SECONDS = 30
_HEALTHY_CACHE_TTL_SECONDS = 300
_FALLBACK_DEDUP_TTL_SECONDS = 24 * 60 * 60
_MAX_RESPONSE_EXCERPT = 500
_MAX_ERROR_DETAIL = 600

_DEVICE_SCOPED_CATEGORIES = frozenset(
    {
        "unsupported_device",
        "format_error",
        "client_error",
        "endpoint_not_found",
    }
)


@dataclass(frozen=True)
class MunicipalityForwardResult:
    url: str
    http_method: str
    status_code: int | None
    latency_ms: int
    response_excerpt: str = ""


@dataclass(frozen=True)
class MunicipalityFailureInfo:
    stage: str
    category: str
    message: str
    retryable: bool
    alert_immediately: bool
    status_code: int | None = None
    url: str = ""
    http_method: str = ""
    latency_ms: int | None = None
    response_excerpt: str = ""
    scope_device_type: str = ""

    @property
    def fingerprint(self) -> str:
        parts = [self.stage, self.category]
        if self.status_code is not None:
            parts.append(str(self.status_code))
        if self.scope_device_type:
            parts.append(self.scope_device_type)
        return ":".join(parts)


@dataclass(frozen=True)
class EffectiveAlertConfig:
    email_enabled: bool
    notify_on_recovery: bool
    reminder_interval_hours: int
    recipients: tuple[str, ...]
    disabled_reason: str = ""


def _truncate(text: Any, max_len: int) -> str:
    if not isinstance(text, str):
        return ""
    compact = " ".join(redact_text(text).split())
    if len(compact) <= max_len:
        return compact
    return compact[: max_len - 3] + "..."


def extract_response_excerpt(response: Any, max_len: int = _MAX_RESPONSE_EXCERPT) -> str:
    if response is None:
        return ""
    raw_text = getattr(response, "text", None)
    if not isinstance(raw_text, str):
        return ""
    return _truncate(raw_text, max_len)


def extract_device_id(payload: dict[str, Any] | None) -> int | None:
    if not isinstance(payload, dict):
        return None
    raw = payload.get("device_id")
    if raw is None:
        raw = payload.get("parent_device_id")
    try:
        return int(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None


def extract_reading_datetime(payload: dict[str, Any] | None) -> str:
    if not isinstance(payload, dict):
        return "-"
    value = payload.get("created_datetime")
    return str(value) if value else "-"


def _format_device_ref(device_type: str, device_id: int | None) -> str:
    return f"{device_type}:{device_id}" if device_id is not None else str(device_type)


def _classify_connection_error(exc: requests.exceptions.ConnectionError) -> str:
    text = str(exc).lower()
    if any(
        needle in text
        for needle in (
            "nameresolutionerror",
            "failed to resolve",
            "temporary failure in name resolution",
            "getaddrinfo",
            "nodename nor servname",
            "name or service not known",
        )
    ):
        return "dns_error"
    if any(
        needle in text
        for needle in (
            "connection refused",
            "no route to host",
            "network is unreachable",
            "host is down",
            "failed to establish a new connection",
        )
    ):
        return "connection_refused"
    return "connection_error"


def classify_request_exception(
    exc: requests.exceptions.RequestException,
    *,
    url: str,
    http_method: str,
    latency_ms: int,
) -> MunicipalityAPIError | MunicipalityClientError | MunicipalityConfigError:
    """
    Convert any ``requests`` exception into a rich municipality exception carrying
    explicit stage (``config`` / ``connect`` / ``send``), category, latency, and
    truncated response excerpt.
    """
    message = _truncate(str(exc), _MAX_ERROR_DETAIL) or exc.__class__.__name__

    if isinstance(
        exc,
        (
            requests.exceptions.InvalidURL,
            requests.exceptions.MissingSchema,
            requests.exceptions.InvalidSchema,
        ),
    ):
        return MunicipalityConfigError(
            message,
            stage="config",
            category="invalid_url",
            url=url,
            http_method=http_method,
            alert_immediately=True,
        )

    if isinstance(exc, requests.exceptions.HTTPError):
        response = exc.response
        status_code = response.status_code if response is not None else None
        excerpt = extract_response_excerpt(response)

        if status_code in (408, 429):
            return MunicipalityAPIError(
                message,
                status_code=status_code,
                stage="send",
                category="request_timeout" if status_code == 408 else "rate_limited",
                url=url,
                http_method=http_method,
                latency_ms=latency_ms,
                response_excerpt=excerpt,
                alert_immediately=False,
            )

        if status_code is not None and 400 <= status_code < 500:
            if status_code in (401, 403):
                category = "auth_error"
            elif status_code == 404:
                category = "endpoint_not_found"
            else:
                category = "client_error"
            return MunicipalityClientError(
                message,
                response=response,
                request=exc.request,
                status_code=status_code,
                stage="send",
                category=category,
                url=url,
                http_method=http_method,
                latency_ms=latency_ms,
                response_excerpt=excerpt,
                alert_immediately=True,
            )

        return MunicipalityAPIError(
            message,
            status_code=status_code,
            stage="send",
            category="server_error",
            url=url,
            http_method=http_method,
            latency_ms=latency_ms,
            response_excerpt=excerpt,
            alert_immediately=False,
        )

    if isinstance(exc, requests.exceptions.SSLError):
        return MunicipalityAPIError(
            message,
            stage="connect",
            category="ssl_error",
            url=url,
            http_method=http_method,
            latency_ms=latency_ms,
            alert_immediately=True,
        )

    if isinstance(exc, requests.exceptions.ConnectTimeout):
        return MunicipalityAPIError(
            message,
            stage="connect",
            category="connect_timeout",
            url=url,
            http_method=http_method,
            latency_ms=latency_ms,
            alert_immediately=False,
        )

    if isinstance(exc, requests.exceptions.ReadTimeout):
        return MunicipalityAPIError(
            message,
            stage="send",
            category="read_timeout",
            url=url,
            http_method=http_method,
            latency_ms=latency_ms,
            alert_immediately=False,
        )

    if isinstance(exc, requests.exceptions.Timeout):
        return MunicipalityAPIError(
            message,
            stage="connect",
            category="timeout",
            url=url,
            http_method=http_method,
            latency_ms=latency_ms,
            alert_immediately=False,
        )

    if isinstance(exc, requests.exceptions.ProxyError):
        return MunicipalityAPIError(
            message,
            stage="connect",
            category="proxy_error",
            url=url,
            http_method=http_method,
            latency_ms=latency_ms,
            alert_immediately=False,
        )

    if isinstance(exc, requests.exceptions.ConnectionError):
        return MunicipalityAPIError(
            message,
            stage="connect",
            category=_classify_connection_error(exc),
            url=url,
            http_method=http_method,
            latency_ms=latency_ms,
            alert_immediately=False,
        )

    return MunicipalityAPIError(
        message,
        stage="send",
        category="transport_error",
        url=url,
        http_method=http_method,
        latency_ms=latency_ms,
        alert_immediately=False,
    )


def build_failure_info(
    exc: Exception,
    *,
    device_type: str,
    fallback_url: str = "",
) -> MunicipalityFailureInfo:
    """Normalize any forwarding exception into a uniform ``MunicipalityFailureInfo``."""
    if isinstance(exc, UnsupportedMunicipalityDevice):
        return MunicipalityFailureInfo(
            stage="config",
            category="unsupported_device",
            message=_truncate(str(exc), _MAX_ERROR_DETAIL) or "Unsupported device",
            retryable=False,
            alert_immediately=True,
            url=fallback_url,
            scope_device_type=device_type,
        )

    if isinstance(exc, MunicipalityConfigError):
        scope = device_type if exc.category in _DEVICE_SCOPED_CATEGORIES else ""
        return MunicipalityFailureInfo(
            stage=exc.stage,
            category=exc.category,
            message=_truncate(str(exc), _MAX_ERROR_DETAIL) or exc.__class__.__name__,
            retryable=False,
            alert_immediately=exc.alert_immediately,
            url=exc.url or fallback_url,
            http_method=exc.http_method or "",
            scope_device_type=scope,
        )

    if isinstance(exc, MunicipalityAPIError):
        scope = device_type if exc.category in _DEVICE_SCOPED_CATEGORIES else ""
        return MunicipalityFailureInfo(
            stage=exc.stage,
            category=exc.category,
            message=_truncate(str(exc), _MAX_ERROR_DETAIL) or exc.__class__.__name__,
            retryable=True,
            alert_immediately=exc.alert_immediately,
            status_code=exc.status_code,
            url=exc.url or fallback_url,
            http_method=exc.http_method or "",
            latency_ms=exc.latency_ms,
            response_excerpt=exc.response_excerpt or "",
            scope_device_type=scope,
        )

    if isinstance(exc, MunicipalityClientError):
        scope = device_type if exc.category in _DEVICE_SCOPED_CATEGORIES else ""
        return MunicipalityFailureInfo(
            stage=exc.stage,
            category=exc.category,
            message=_truncate(str(exc), _MAX_ERROR_DETAIL) or exc.__class__.__name__,
            retryable=False,
            alert_immediately=exc.alert_immediately,
            status_code=exc.status_code,
            url=exc.url or fallback_url,
            http_method=exc.http_method or "",
            latency_ms=exc.latency_ms,
            response_excerpt=exc.response_excerpt or "",
            scope_device_type=scope,
        )

    if isinstance(exc, requests.exceptions.HTTPError):
        response = exc.response
        status_code = response.status_code if response is not None else None
        if status_code in (401, 403):
            category = "auth_error"
        elif status_code == 404:
            category = "endpoint_not_found"
        else:
            category = "client_error"
        scope = device_type if category in _DEVICE_SCOPED_CATEGORIES else ""
        return MunicipalityFailureInfo(
            stage="send",
            category=category,
            message=_truncate(str(exc), _MAX_ERROR_DETAIL) or "HTTP error",
            retryable=False,
            alert_immediately=True,
            status_code=status_code,
            url=fallback_url,
            response_excerpt=extract_response_excerpt(response),
            scope_device_type=scope,
        )

    return MunicipalityFailureInfo(
        stage="unexpected",
        category="unexpected_error",
        message=_truncate(str(exc), _MAX_ERROR_DETAIL) or exc.__class__.__name__,
        retryable=False,
        alert_immediately=True,
        url=fallback_url,
    )


class MunicipalityLogger:
    """Clean, consistent facade for writing ``municipality_shrz`` access & error logs."""

    @staticmethod
    def log_access_success(
        *,
        device_type: str,
        device_id: int | None,
        reading_dt: str,
        result: MunicipalityForwardResult | None,
        attempt: int,
        max_attempts: int,
        task_id: str | None = None,
    ) -> None:
        log_event(
            access_logger,
            logging.INFO,
            "OK",
            device=_format_device_ref(device_type, device_id),
            status=result.status_code if result and result.status_code is not None else 200,
            latency_ms=result.latency_ms if result else None,
            attempt=f"{attempt}/{max_attempts}",
            method=result.http_method if result else None,
            url=result.url if result else None,
            reading_dt=reading_dt,
            task_id=task_id,
        )

    @staticmethod
    def log_access_failure(
        *,
        device_type: str,
        device_id: int | None,
        reading_dt: str,
        failure: MunicipalityFailureInfo,
        attempt: int,
        max_attempts: int,
        task_id: str | None = None,
    ) -> None:
        log_event(
            access_logger,
            logging.WARNING,
            "FAIL",
            device=_format_device_ref(device_type, device_id),
            status=failure.status_code if failure.status_code is not None else "-",
            latency_ms=failure.latency_ms,
            attempt=f"{attempt}/{max_attempts}",
            stage=failure.stage,
            category=failure.category,
            method=failure.http_method or None,
            url=failure.url or None,
            reading_dt=reading_dt,
            task_id=task_id,
        )

    @staticmethod
    def log_retry_scheduled(
        *,
        device_type: str,
        device_id: int | None,
        reading_dt: str,
        failure: MunicipalityFailureInfo,
        attempt: int,
        max_attempts: int,
        countdown: int,
        task_id: str | None = None,
    ) -> None:
        log_event(
            error_logger,
            logging.WARNING,
            "retry_scheduled",
            fingerprint=failure.fingerprint,
            stage=failure.stage,
            category=failure.category,
            device=_format_device_ref(device_type, device_id),
            status=failure.status_code if failure.status_code is not None else "-",
            latency_ms=failure.latency_ms,
            attempt=f"{attempt}/{max_attempts}",
            retry_in_s=countdown,
            method=failure.http_method or None,
            url=failure.url or None,
            reading_dt=reading_dt,
            task_id=task_id,
            response=failure.response_excerpt or None,
            detail=failure.message,
        )

    @staticmethod
    def log_final_failure(
        *,
        device_type: str,
        device_id: int | None,
        reading_dt: str,
        failure: MunicipalityFailureInfo,
        attempt: int,
        max_attempts: int,
        task_id: str | None = None,
        exc_info: bool = False,
    ) -> None:
        log_event(
            error_logger,
            logging.ERROR,
            "delivery_failed_final",
            exc_info=exc_info,
            fingerprint=failure.fingerprint,
            stage=failure.stage,
            category=failure.category,
            device=_format_device_ref(device_type, device_id),
            status=failure.status_code if failure.status_code is not None else "-",
            latency_ms=failure.latency_ms,
            attempt=f"{attempt}/{max_attempts}",
            method=failure.http_method or None,
            url=failure.url or None,
            reading_dt=reading_dt,
            task_id=task_id,
            response=failure.response_excerpt or None,
            detail=failure.message,
        )

    @staticmethod
    def log_skipped_unsupported(
        *,
        device_type: str,
        device_id: int | None,
        reading_dt: str,
        failure: MunicipalityFailureInfo,
        task_id: str | None = None,
    ) -> None:
        log_event(
            error_logger,
            logging.WARNING,
            "unsupported_device_skipped",
            fingerprint=failure.fingerprint,
            stage=failure.stage,
            category=failure.category,
            device=_format_device_ref(device_type, device_id),
            reading_dt=reading_dt,
            task_id=task_id,
            detail=failure.message,
        )

    @staticmethod
    def log_recovery(
        *,
        fingerprint: str,
        device_type: str,
        device_id: int | None,
        downtime: timedelta,
        occurrence_count: int,
        suppressed_count: int,
    ) -> None:
        fields = dict(
            fingerprint=fingerprint,
            device=_format_device_ref(device_type, device_id),
            downtime=_format_duration(downtime),
            failures=occurrence_count,
            suppressed=suppressed_count,
        )
        log_event(access_logger, logging.INFO, "RECOVERED", **fields)
        log_event(error_logger, logging.WARNING, "outage_recovered", **fields)


class MunicipalityAlertManager:
    """
    DB-backed + Redis-guarded deduplicated alerting for Shiraz Municipality forwarding.
    """

    @staticmethod
    def _lock_key(fingerprint: str) -> str:
        return f"muni_alert:lock:{fingerprint}"

    @staticmethod
    def _pending_key(fingerprint: str) -> str:
        return f"muni_alert:pending:{fingerprint}"

    @staticmethod
    def _flush_gate_key(fingerprint: str) -> str:
        return f"muni_alert:flush_gate:{fingerprint}"

    @staticmethod
    def _fallback_open_key(fingerprint: str) -> str:
        return f"muni_alert:fallback_open:{fingerprint}"

    @staticmethod
    def _default_recipients_from_settings() -> tuple[str, ...]:
        configured = getattr(settings, "SHRZ_MUNICIPALITY_ALERT_RECIPIENTS", None)
        items = parse_email_list(configured)
        if items:
            return tuple(items)

        admins = getattr(settings, "ADMINS", ()) or ()
        admin_emails = parse_email_list(
            email for _, email in admins if isinstance(email, str)
        )
        return tuple(admin_emails)

    @classmethod
    def get_effective_config(cls) -> EffectiveAlertConfig:
        env_enabled = bool(
            getattr(settings, "SHRZ_MUNICIPALITY_EMAIL_ALERTS_ENABLED", True)
        )
        env_recovery = bool(
            getattr(settings, "SHRZ_MUNICIPALITY_ALERT_ON_RECOVERY", True)
        )
        env_reminder_hours = int(
            getattr(settings, "SHRZ_MUNICIPALITY_ALERT_REMINDER_HOURS", 0) or 0
        )
        default_recipients = cls._default_recipients_from_settings()

        cached = None
        try:
            cached = cache.get(MUNICIPALITY_ALERT_CONFIG_CACHE_KEY)
        except Exception:
            cached = None

        if isinstance(cached, dict):
            if cached.get("exists", True) is False:
                db_enabled = True
                db_recovery = True
                db_reminder = env_reminder_hours
                db_recipients = ()
            else:
                db_enabled = bool(cached.get("email_notifications_enabled", True))
                db_recovery = bool(cached.get("notify_on_recovery", True))
                db_reminder = int(cached.get("reminder_interval_hours", env_reminder_hours))
                db_recipients = tuple(cached.get("recipients") or ())
        else:
            db_enabled = True
            db_recovery = True
            db_reminder = env_reminder_hours
            db_recipients = ()
            try:
                _refresh_db_connections()
                if connection.in_atomic_block:
                    with transaction.atomic():
                        cfg = MunicipalityAlertConfig.objects.filter(
                            singleton_key=1
                        ).first()
                else:
                    cfg = MunicipalityAlertConfig.objects.filter(
                        singleton_key=1
                    ).first()
                if cfg is not None:
                    db_enabled = cfg.email_notifications_enabled
                    db_recovery = cfg.notify_on_recovery
                    db_reminder = cfg.reminder_interval_hours
                    db_recipients = tuple(cfg.get_recipient_list())
                    cache_payload = {
                        "exists": True,
                        "email_notifications_enabled": db_enabled,
                        "notify_on_recovery": db_recovery,
                        "reminder_interval_hours": db_reminder,
                        "recipients": list(db_recipients),
                    }
                else:
                    # Cache negative result so empty-table deployments don't query DB every time.
                    cache_payload = {"exists": False}
                try:
                    cache.set(
                        MUNICIPALITY_ALERT_CONFIG_CACHE_KEY,
                        cache_payload,
                        timeout=_CONFIG_CACHE_TTL_SECONDS,
                    )
                except Exception:
                    pass
            except Exception:
                # DB unavailable or non-DB unit test: safely fall back to settings defaults.
                pass

        recipients = db_recipients or default_recipients
        disabled_reason = ""
        if not env_enabled:
            disabled_reason = "disabled_by_env"
        elif not db_enabled:
            disabled_reason = "disabled_in_admin_config"
        elif not recipients:
            disabled_reason = "no_recipients_configured"

        return EffectiveAlertConfig(
            email_enabled=env_enabled and db_enabled and bool(recipients),
            notify_on_recovery=env_recovery and db_recovery,
            reminder_interval_hours=max(db_reminder, 0),
            recipients=recipients,
            disabled_reason=disabled_reason,
        )

    @classmethod
    def _increment_pending(cls, fingerprint: str) -> None:
        key = cls._pending_key(fingerprint)
        try:
            cache.incr(key)
        except ValueError:
            try:
                cache.set(key, 1, timeout=24 * 60 * 60)
            except Exception:
                pass
        except Exception:
            pass

    @classmethod
    def _pop_pending(cls, fingerprint: str) -> int:
        key = cls._pending_key(fingerprint)
        try:
            val = cache.get(key)
            if val:
                cache.delete(key)
                return int(val)
        except Exception:
            pass
        return 0

    @classmethod
    def _acquire_lock(cls, fingerprint: str) -> bool:
        try:
            acquired = cache.add(
                cls._lock_key(fingerprint), "1", timeout=_LOCK_TTL_SECONDS
            )
        except Exception:
            # If Redis is unreachable, proceed without lock so alerting still works.
            return True
        # Under django-redis with IGNORE_EXCEPTIONS=True, cache.add returns None
        # when Redis is down; only explicit False means another worker holds the lock.
        return acquired is not False

    @classmethod
    def _release_lock(cls, fingerprint: str) -> None:
        try:
            cache.delete(cls._lock_key(fingerprint))
        except Exception:
            pass

    @classmethod
    def _send_email_safe(
        cls,
        *,
        subject: str,
        body: str,
        recipients: tuple[str, ...],
        fingerprint: str,
        kind: str,
    ) -> bool:
        from_email = getattr(settings, "SERVER_EMAIL", None) or getattr(
            settings, "DEFAULT_FROM_EMAIL", "noreply@localhost"
        )
        try:
            send_mail(
                subject=subject,
                message=body,
                from_email=from_email,
                recipient_list=list(recipients),
                fail_silently=False,
            )
            log_event(
                error_logger,
                logging.WARNING if kind != "recovery" else logging.INFO,
                f"email_{kind}_sent",
                fingerprint=fingerprint,
                recipients=",".join(recipients),
            )
            return True
        except Exception as exc:
            log_event(
                error_logger,
                logging.ERROR,
                "email_alert_failed",
                fingerprint=fingerprint,
                kind=kind,
                recipients=",".join(recipients),
                detail=_truncate(str(exc), _MAX_ERROR_DETAIL),
            )
            return False

    @staticmethod
    def _format_alert_email(
        *,
        failure: MunicipalityFailureInfo,
        device_type: str,
        device_id: int | None,
        reading_dt: str,
        first_seen_at,
        last_seen_at,
        occurrence_count: int,
        suppressed_count: int,
        is_reminder: bool,
    ) -> tuple[str, str]:
        device_ref = _format_device_ref(device_type, device_id)
        status_part = f" HTTP {failure.status_code}" if failure.status_code else ""
        if is_reminder:
            elapsed = _format_duration(last_seen_at - first_seen_at)
            subject = (
                f"[SHRZ Municipality][STILL DOWN] {failure.stage}/{failure.category}"
                f"{status_part} ({occurrence_count} occurrences over {elapsed})"
            )
            header = "Shiraz Municipality forwarding is STILL failing."
        else:
            subject = (
                f"[SHRZ Municipality][ERROR] {failure.stage}/{failure.category}"
                f"{status_part} ({device_ref})"
            )
            header = "Shiraz Municipality forwarding encountered an error."

        first_local = timezone.localtime(first_seen_at).strftime("%Y-%m-%d %H:%M:%S %Z")
        last_local = timezone.localtime(last_seen_at).strftime("%Y-%m-%d %H:%M:%S %Z")

        lines = [
            header,
            "",
            f"Fingerprint      : {failure.fingerprint}",
            f"Stage / Category : {failure.stage} / {failure.category}",
            f"HTTP Status      : {failure.status_code or '-'}",
            f"Endpoint URL     : {failure.url or '-'}",
            f"HTTP Method      : {failure.http_method or '-'}",
            f"Sample Device    : {device_ref}",
            f"Reading Datetime : {reading_dt}",
            f"First Seen       : {first_local}",
            f"Last Seen        : {last_local}",
            f"Occurrences      : {occurrence_count} (suppressed repeats: {suppressed_count})",
            "",
            f"Error Detail     : {failure.message}",
        ]
        if failure.response_excerpt:
            lines.append(f"Response Excerpt : {failure.response_excerpt}")
        lines.extend(
            [
                "",
                "Note: Repeated occurrences of this same error will continue to be",
                "recorded in logs/municipality_shrz/error.log without sending duplicate",
                "emails until the issue recovers (or the configured reminder interval elapses).",
            ]
        )
        return subject, "\n".join(lines)

    @staticmethod
    def _format_recovery_email(
        *,
        state: MunicipalityAlertState,
        device_type: str,
        device_id: int | None,
        downtime: timedelta,
    ) -> tuple[str, str]:
        device_ref = _format_device_ref(device_type, device_id)
        downtime_str = _format_duration(downtime)
        subject = (
            f"[SHRZ Municipality][RECOVERED] {state.stage}/{state.category} "
            f"(down {downtime_str}, {state.occurrence_count} failures)"
        )
        first_local = timezone.localtime(state.first_seen_at).strftime("%Y-%m-%d %H:%M:%S %Z")
        resolved_local = timezone.localtime(state.resolved_at).strftime("%Y-%m-%d %H:%M:%S %Z")
        body = "\n".join(
            [
                "Shiraz Municipality forwarding has RECOVERED.",
                "",
                f"Fingerprint        : {state.fingerprint}",
                f"Stage / Category   : {state.stage} / {state.category}",
                f"Recovered By       : {device_ref}",
                f"Outage Started     : {first_local}",
                f"Recovered At       : {resolved_local}",
                f"Total Downtime     : {downtime_str}",
                f"Total Failures     : {state.occurrence_count} (suppressed repeats: {state.suppressed_count})",
                f"Endpoint URL       : {state.endpoint_url or '-'}",
            ]
        )
        return subject, body

    @classmethod
    def _handle_db_unavailable_failure(
        cls,
        *,
        failure: MunicipalityFailureInfo,
        device_type: str,
        device_id: int | None,
        reading_dt: str,
        config: EffectiveAlertConfig,
        now,
    ) -> None:
        """Redis-only fallback so outages still deduplicate even when Postgres is down."""
        fallback_key = cls._fallback_open_key(failure.fingerprint)
        try:
            is_first = bool(cache.add(fallback_key, "1", timeout=_FALLBACK_DEDUP_TTL_SECONDS))
        except Exception:
            is_first = False

        if not is_first:
            return
        if not config.email_enabled:
            log_event(
                error_logger,
                logging.INFO,
                "email_alert_skipped",
                fingerprint=failure.fingerprint,
                reason=config.disabled_reason,
            )
            return

        subject, body = cls._format_alert_email(
            failure=failure,
            device_type=device_type,
            device_id=device_id,
            reading_dt=reading_dt,
            first_seen_at=now,
            last_seen_at=now,
            occurrence_count=1,
            suppressed_count=0,
            is_reminder=False,
        )
        cls._send_email_safe(
            subject=subject,
            body=body,
            recipients=config.recipients,
            fingerprint=failure.fingerprint,
            kind="alert",
        )

    @classmethod
    def record_failure(
        cls,
        failure: MunicipalityFailureInfo,
        *,
        device_type: str,
        device_id: int | None,
        reading_dt: str,
    ) -> None:
        """
        Record a municipality forwarding failure, persist/update its deduplicated
        ``MunicipalityAlertState`` row, and send at most one email per outage
        (or reminder if ``reminder_interval_hours > 0``).
        """
        fingerprint = failure.fingerprint
        now = timezone.now()

        if not cls._acquire_lock(fingerprint):
            # Another greenlet is already opening/updating this exact incident.
            cls._increment_pending(fingerprint)
            return

        try:
            config = cls.get_effective_config()
            flush_interval = int(
                getattr(settings, "SHRZ_MUNICIPALITY_DB_FLUSH_INTERVAL_SECONDS", 30)
            )

            try:
                _refresh_db_connections()
                state = MunicipalityAlertState.objects.filter(
                    fingerprint=fingerprint
                ).first()
            except Exception:
                cls._handle_db_unavailable_failure(
                    failure=failure,
                    device_type=device_type,
                    device_id=device_id,
                    reading_dt=reading_dt,
                    config=config,
                    now=now,
                )
                return

            # Case 1: Already OPEN incident -> deduplicate & optionally remind.
            if state is not None and state.status == MunicipalityAlertState.Status.OPEN:
                try:
                    cache.set(MUNICIPALITY_ALERT_OPEN_CACHE_KEY, "1", timeout=None)
                except Exception:
                    pass

                reminder_due = False
                if config.email_enabled and not state.mute_email:
                    if state.last_notified_at is None:
                        reminder_due = True
                    elif config.reminder_interval_hours > 0:
                        elapsed = now - state.last_notified_at
                        if elapsed >= timedelta(hours=config.reminder_interval_hours):
                            reminder_due = True

                should_flush = reminder_due or flush_interval <= 0
                if not should_flush:
                    try:
                        added = cache.add(
                            cls._flush_gate_key(fingerprint),
                            "1",
                            timeout=flush_interval,
                        )
                        should_flush = added is not False
                    except Exception:
                        should_flush = True

                if not should_flush:
                    cls._increment_pending(fingerprint)
                    return

                pending = cls._pop_pending(fingerprint)
                delta_count = 1 + pending
                state.occurrence_count += delta_count
                state.suppressed_count += delta_count
                state.last_seen_at = now
                state.device_type = device_type
                state.last_device_id = device_id
                if failure.url:
                    state.endpoint_url = failure.url[:512]
                state.last_error_message = failure.message
                state.last_response_excerpt = failure.response_excerpt

                if reminder_due:
                    is_reminder = state.last_notified_at is not None
                    subject, body = cls._format_alert_email(
                        failure=failure,
                        device_type=device_type,
                        device_id=device_id,
                        reading_dt=reading_dt,
                        first_seen_at=state.first_seen_at,
                        last_seen_at=now,
                        occurrence_count=state.occurrence_count,
                        suppressed_count=state.suppressed_count,
                        is_reminder=is_reminder,
                    )
                    if cls._send_email_safe(
                        subject=subject,
                        body=body,
                        recipients=config.recipients,
                        fingerprint=fingerprint,
                        kind="reminder" if is_reminder else "alert",
                    ):
                        state.last_notified_at = now
                        state.email_sent_count += 1

                try:
                    state.save(
                        update_fields=[
                            "occurrence_count",
                            "suppressed_count",
                            "last_seen_at",
                            "device_type",
                            "last_device_id",
                            "endpoint_url",
                            "last_error_message",
                            "last_response_excerpt",
                            "last_notified_at",
                            "email_sent_count",
                        ]
                    )
                except Exception:
                    pass
                return

            # Case 2: Brand-new outage OR previously RESOLVED incident reopening.
            pending = cls._pop_pending(fingerprint)
            initial_count = 1 + pending

            if state is None:
                state = MunicipalityAlertState(
                    fingerprint=fingerprint,
                    status=MunicipalityAlertState.Status.OPEN,
                    stage=failure.stage,
                    category=failure.category,
                    status_code=failure.status_code,
                    scope_device_type=failure.scope_device_type,
                    device_type=device_type,
                    last_device_id=device_id,
                    endpoint_url=(failure.url or "")[:512],
                    first_seen_at=now,
                    last_seen_at=now,
                    last_notified_at=None,
                    resolved_at=None,
                    occurrence_count=initial_count,
                    suppressed_count=pending,
                    email_sent_count=0,
                    mute_email=False,
                    last_error_message=failure.message,
                    last_response_excerpt=failure.response_excerpt,
                )
            else:
                state.status = MunicipalityAlertState.Status.OPEN
                state.stage = failure.stage
                state.category = failure.category
                state.status_code = failure.status_code
                state.scope_device_type = failure.scope_device_type
                state.device_type = device_type
                state.last_device_id = device_id
                state.endpoint_url = (failure.url or "")[:512]
                state.first_seen_at = now
                state.last_seen_at = now
                state.last_notified_at = None
                state.resolved_at = None
                state.occurrence_count = initial_count
                state.suppressed_count = pending
                state.last_error_message = failure.message
                state.last_response_excerpt = failure.response_excerpt

            try:
                state.save()
            except Exception:
                cls._handle_db_unavailable_failure(
                    failure=failure,
                    device_type=device_type,
                    device_id=device_id,
                    reading_dt=reading_dt,
                    config=config,
                    now=now,
                )
                return

            try:
                cache.set(MUNICIPALITY_ALERT_OPEN_CACHE_KEY, "1", timeout=None)
                if flush_interval > 0:
                    cache.set(
                        cls._flush_gate_key(fingerprint), "1", timeout=flush_interval
                    )
            except Exception:
                pass

            log_event(
                error_logger,
                logging.ERROR,
                "outage_opened",
                fingerprint=fingerprint,
                stage=failure.stage,
                category=failure.category,
                device=_format_device_ref(device_type, device_id),
                status=failure.status_code if failure.status_code is not None else "-",
                url=failure.url or None,
            )

            if state.mute_email:
                log_event(
                    error_logger,
                    logging.INFO,
                    "email_alert_skipped",
                    fingerprint=fingerprint,
                    reason="muted_in_admin",
                )
                return

            if not config.email_enabled:
                log_event(
                    error_logger,
                    logging.INFO,
                    "email_alert_skipped",
                    fingerprint=fingerprint,
                    reason=config.disabled_reason,
                )
                return

            subject, body = cls._format_alert_email(
                failure=failure,
                device_type=device_type,
                device_id=device_id,
                reading_dt=reading_dt,
                first_seen_at=state.first_seen_at,
                last_seen_at=state.last_seen_at,
                occurrence_count=state.occurrence_count,
                suppressed_count=state.suppressed_count,
                is_reminder=False,
            )
            if cls._send_email_safe(
                subject=subject,
                body=body,
                recipients=config.recipients,
                fingerprint=fingerprint,
                kind="alert",
            ):
                state.last_notified_at = now
                state.email_sent_count += 1
                try:
                    state.save(update_fields=["last_notified_at", "email_sent_count"])
                except Exception:
                    pass
        finally:
            cls._release_lock(fingerprint)

    @classmethod
    def record_success(
        cls,
        *,
        device_type: str,
        device_id: int | None,
    ) -> None:
        """
        Fast-path no-op when healthy (0 DB queries). When an open outage exists
        for global scope or ``device_type``, marks it RESOLVED, logs recovery,
        and sends one recovery email if enabled.
        """
        try:
            has_open = cache.get(MUNICIPALITY_ALERT_OPEN_CACHE_KEY)
        except Exception:
            has_open = None

        if has_open == "0":
            return

        try:
            _refresh_db_connections()
            open_states = list(
                MunicipalityAlertState.objects.filter(
                    status=MunicipalityAlertState.Status.OPEN
                ).filter(Q(scope_device_type="") | Q(scope_device_type=device_type))
            )
            if not open_states:
                still_open = MunicipalityAlertState.objects.filter(
                    status=MunicipalityAlertState.Status.OPEN
                ).exists()
                try:
                    cache.set(
                        MUNICIPALITY_ALERT_OPEN_CACHE_KEY,
                        "1" if still_open else "0",
                        timeout=None if still_open else _HEALTHY_CACHE_TTL_SECONDS,
                    )
                except Exception:
                    pass
                return
        except Exception:
            return

        config = cls.get_effective_config()
        now = timezone.now()

        for state in open_states:
            fp = state.fingerprint
            if not cls._acquire_lock(fp):
                continue
            try:
                fresh = MunicipalityAlertState.objects.filter(
                    pk=state.pk,
                    status=MunicipalityAlertState.Status.OPEN,
                ).first()
                if fresh is None:
                    continue

                pending = cls._pop_pending(fp)
                if pending:
                    fresh.occurrence_count += pending
                    fresh.suppressed_count += pending

                fresh.status = MunicipalityAlertState.Status.RESOLVED
                fresh.resolved_at = now
                fresh.save(
                    update_fields=[
                        "status",
                        "resolved_at",
                        "occurrence_count",
                        "suppressed_count",
                    ]
                )
                try:
                    cache.delete(cls._flush_gate_key(fp))
                except Exception:
                    pass

                downtime = now - fresh.first_seen_at
                MunicipalityLogger.log_recovery(
                    fingerprint=fp,
                    device_type=device_type,
                    device_id=device_id,
                    downtime=downtime,
                    occurrence_count=fresh.occurrence_count,
                    suppressed_count=fresh.suppressed_count,
                )

                if (
                    config.email_enabled
                    and config.notify_on_recovery
                    and not fresh.mute_email
                    and fresh.last_notified_at is not None
                ):
                    subject, body = cls._format_recovery_email(
                        state=fresh,
                        device_type=device_type,
                        device_id=device_id,
                        downtime=downtime,
                    )
                    cls._send_email_safe(
                        subject=subject,
                        body=body,
                        recipients=config.recipients,
                        fingerprint=fp,
                        kind="recovery",
                    )
            except Exception:
                pass
            finally:
                cls._release_lock(fp)

        try:
            still_open = MunicipalityAlertState.objects.filter(
                status=MunicipalityAlertState.Status.OPEN
            ).exists()
            cache.set(
                MUNICIPALITY_ALERT_OPEN_CACHE_KEY,
                "1" if still_open else "0",
                timeout=None if still_open else _HEALTHY_CACHE_TTL_SECONDS,
            )
        except Exception:
            pass
