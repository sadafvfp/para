"""
Structured failure classification, response sanitization, and intelligent retry
delay calculations for the AQMS integration.
"""

from __future__ import annotations

from email.utils import parsedate_to_datetime
import random
import re
import socket
from typing import Any
from urllib.parse import urlparse

from django.db import DatabaseError, InterfaceError, OperationalError
from django.utils import timezone
import requests

from para_backend.logging_config import redact_text
from ...constants import (
    AQMS_MAX_ERROR_MESSAGE_LENGTH,
    AQMS_MAX_SANITIZED_RESPONSE_LENGTH,
    AQMS_TRANSIENT_BACKOFF_BASE_SECONDS,
    AQMS_TRANSIENT_BACKOFF_CAP_SECONDS,
)
from ...exceptions import (
    AQMSAggregationError,
    AQMSApplicationError,
    AQMSConfigError,
    AQMSCredentialAuthError,
    AQMSPayloadEncryptionError,
    AQMSRemoteUnavailableError,
    AQMSResponseDecryptionError,
    ClassifiedFailure,
)
from ...models.enums import ErrorCategory, FailureStage

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_JSON_SECRET_RE = re.compile(
    r'(?i)("(?:access_token|refresh_token|password|aes_key|aes_iv|token|secret)"\s*:\s*")([^"]*)(")'
)
_FORM_SECRET_RE = re.compile(
    r"(?i)\b(password|access_token|aes_key|aes_iv)=([^&\s]+)"
)


def extract_request_path(url: str) -> str:
    if not url:
        return ""
    parsed = urlparse(url)
    return parsed.path or url[:255]


def sanitize_text(text: Any, *, max_len: int = AQMS_MAX_ERROR_MESSAGE_LENGTH) -> str:
    """
    Strip HTML markup (e.g. IIS 503 HTML error pages), redact tokens/passwords,
    collapse whitespace, and cap length so logs stay clean and secret-free.
    """
    if text is None:
        return ""
    raw = str(text)
    if "<html" in raw.lower() or "<!doctype" in raw.lower() or "<body" in raw.lower():
        raw = _HTML_TAG_RE.sub(" ", raw)
    raw = redact_text(raw)
    raw = _JSON_SECRET_RE.sub(r"\1[REDACTED]\3", raw)
    raw = _FORM_SECRET_RE.sub(r"\1=[REDACTED]", raw)
    compact = " ".join(raw.split())
    if len(compact) <= max_len:
        return compact
    return compact[: max_len - 3] + "..."


def parse_retry_after(header_value: str | None) -> int | None:
    """Parse HTTP Retry-After header (delta-seconds or HTTP-date) into positive seconds."""
    if not header_value:
        return None
    raw = header_value.strip()
    if raw.isdigit():
        return max(int(raw), 1)
    try:
        target_dt = parsedate_to_datetime(raw)
        if target_dt.tzinfo is None:
            target_dt = timezone.make_aware(target_dt, timezone.utc)
        delta = int((target_dt - timezone.now()).total_seconds())
        return max(delta, 1)
    except Exception:
        return None


def compute_retry_delay_seconds(
    attempt: int,
    *,
    base_seconds: int = AQMS_TRANSIENT_BACKOFF_BASE_SECONDS,
    cap_seconds: int = AQMS_TRANSIENT_BACKOFF_CAP_SECONDS,
    retry_after_seconds: int | None = None,
) -> int:
    """
    Calculate retry delay with exponential backoff and random jitter (75%-100%),
    respecting HTTP Retry-After when supplied by the remote server.
    """
    if retry_after_seconds is not None and retry_after_seconds > 0:
        jitter = random.uniform(0.0, min(retry_after_seconds * 0.1, 15.0))
        return int(retry_after_seconds + jitter)

    exponent = max(attempt - 1, 0)
    raw_delay = min(base_seconds * (2**exponent), cap_seconds)
    return max(int(random.uniform(raw_delay * 0.75, raw_delay)), 1)


def _walk_exception_chain(exc: BaseException) -> list[BaseException]:
    chain: list[BaseException] = []
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        chain.append(cur)
        for arg in getattr(cur, "args", ()):
            if isinstance(arg, BaseException) and id(arg) not in seen:
                seen.add(id(arg))
                chain.append(arg)
        cur = cur.__cause__ or cur.__context__
    return chain


def _classify_connection_error(
    exc: requests.exceptions.ConnectionError,
    *,
    stage_context: str,
) -> tuple[str, str, str, bool]:
    """
    Distinguish DNS failure (before reaching AQMS), TCP connection failure,
    and mid-response connection drop (after bytes were already sent).
    Returns (failure_stage, error_category, error_code, is_unknown_outcome).
    """
    chain = _walk_exception_chain(exc)
    combined_text = " ".join(
        f"{item.__class__.__name__}: {item}" for item in chain
    ).lower()

    if any(isinstance(item, socket.gaierror) for item in chain) or any(
        needle in combined_text
        for needle in (
            "nameresolutionerror",
            "failed to resolve",
            "temporary failure in name resolution",
            "getaddrinfo",
            "nodename nor servname",
            "name or service not known",
        )
    ):
        return (
            FailureStage.NETWORK_DNS,
            ErrorCategory.DNS_RESOLUTION_FAILED,
            "dns_error",
            False,
        )

    if any(
        needle in combined_text
        for needle in (
            "remotedisconnected",
            "remote end closed connection without response",
            "connection reset by peer",
            "connection aborted",
            "broken pipe",
            "badstatusline",
        )
    ):
        return (
            FailureStage.NETWORK_READ,
            ErrorCategory.RESPONSE_INCOMPLETE,
            "response_incomplete",
            stage_context == "submit",
        )

    if any(
        needle in combined_text
        for needle in (
            "connection refused",
            "actively refused",
        )
    ):
        return (
            FailureStage.NETWORK_CONNECT,
            ErrorCategory.CONNECTION_REFUSED,
            "connection_refused",
            False,
        )

    if any(
        needle in combined_text
        for needle in (
            "network is unreachable",
            "no route to host",
            "host is down",
            "unreachable network",
        )
    ):
        return (
            FailureStage.NETWORK_CONNECT,
            ErrorCategory.NETWORK_UNREACHABLE,
            "network_unreachable",
            False,
        )

    return (
        FailureStage.NETWORK_CONNECT,
        ErrorCategory.TCP_CONNECTION_ERROR,
        "tcp_connection_error",
        False,
    )


def _safe_response_json(response: Any) -> dict[str, Any] | None:
    try:
        parsed = response.json()
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


class AQMSFailureClassifier:
    """Normalizes transport, HTTP, AQMS-body, and local failures into ``ClassifiedFailure``."""

    @classmethod
    def classify_requests_exception(
        cls,
        exc: requests.exceptions.RequestException,
        *,
        stage_context: str = "submit",
        request_path: str = "",
        duration_ms: int | None = None,
    ) -> ClassifiedFailure:
        exc_cls = exc.__class__.__name__
        msg = sanitize_text(str(exc), max_len=AQMS_MAX_ERROR_MESSAGE_LENGTH) or exc_cls

        if isinstance(
            exc,
            (
                requests.exceptions.InvalidURL,
                requests.exceptions.MissingSchema,
                requests.exceptions.InvalidSchema,
            ),
        ):
            return ClassifiedFailure(
                failure_stage=FailureStage.LOCAL_CONFIG,
                error_category=ErrorCategory.CONFIG_ERROR,
                error_code="invalid_url",
                exception_class=exc_cls,
                is_transient=False,
                is_unknown_outcome=False,
                is_auth_failure=False,
                is_credential_expired=False,
                requires_attention=True,
                request_path=request_path,
                duration_ms=duration_ms,
                error_message=msg,
            )

        if isinstance(exc, requests.exceptions.SSLError):
            return ClassifiedFailure(
                failure_stage=FailureStage.NETWORK_TLS,
                error_category=ErrorCategory.TLS_CERTIFICATE_ERROR,
                error_code="tls_error",
                exception_class=exc_cls,
                is_transient=False,
                is_unknown_outcome=False,
                is_auth_failure=False,
                is_credential_expired=False,
                requires_attention=True,
                request_path=request_path,
                duration_ms=duration_ms,
                error_message=f"TLS/SSL handshake or certificate validation failed: {msg}",
            )

        if isinstance(exc, requests.exceptions.ProxyError):
            return ClassifiedFailure(
                failure_stage=FailureStage.NETWORK_CONNECT,
                error_category=ErrorCategory.PROXY_ERROR,
                error_code="proxy_error",
                exception_class=exc_cls,
                is_transient=True,
                is_unknown_outcome=False,
                is_auth_failure=False,
                is_credential_expired=False,
                requires_attention=False,
                request_path=request_path,
                duration_ms=duration_ms,
                error_message=msg,
            )

        if isinstance(exc, requests.exceptions.ConnectTimeout):
            return ClassifiedFailure(
                failure_stage=FailureStage.NETWORK_CONNECT,
                error_category=ErrorCategory.CONNECT_TIMEOUT,
                error_code="connect_timeout",
                exception_class=exc_cls,
                is_transient=True,
                is_unknown_outcome=False,
                is_auth_failure=False,
                is_credential_expired=False,
                requires_attention=False,
                request_path=request_path,
                duration_ms=duration_ms,
                error_message=f"Connection to AQMS timed out before request was sent: {msg}",
            )

        if isinstance(exc, requests.exceptions.ReadTimeout):
            unknown = stage_context == "submit"
            return ClassifiedFailure(
                failure_stage=FailureStage.NETWORK_READ,
                error_category=ErrorCategory.READ_TIMEOUT,
                error_code="read_timeout",
                exception_class=exc_cls,
                is_transient=True,
                is_unknown_outcome=unknown,
                is_auth_failure=False,
                is_credential_expired=False,
                requires_attention=False,
                request_path=request_path,
                duration_ms=duration_ms,
                error_message=(
                    "Timed out waiting for AQMS response after request was sent "
                    f"(outcome unknown; safe overwrite retry scheduled): {msg}"
                    if unknown
                    else f"Timed out waiting for AQMS response: {msg}"
                ),
            )

        if isinstance(exc, requests.exceptions.Timeout):
            return ClassifiedFailure(
                failure_stage=FailureStage.NETWORK_CONNECT,
                error_category=ErrorCategory.CONNECT_TIMEOUT,
                error_code="timeout",
                exception_class=exc_cls,
                is_transient=True,
                is_unknown_outcome=stage_context == "submit",
                is_auth_failure=False,
                is_credential_expired=False,
                requires_attention=False,
                request_path=request_path,
                duration_ms=duration_ms,
                error_message=msg,
            )

        if isinstance(
            exc,
            (
                requests.exceptions.ChunkedEncodingError,
                requests.exceptions.ContentDecodingError,
            ),
        ):
            return ClassifiedFailure(
                failure_stage=FailureStage.NETWORK_READ,
                error_category=ErrorCategory.RESPONSE_INCOMPLETE,
                error_code="response_incomplete",
                exception_class=exc_cls,
                is_transient=True,
                is_unknown_outcome=stage_context == "submit",
                is_auth_failure=False,
                is_credential_expired=False,
                requires_attention=False,
                request_path=request_path,
                duration_ms=duration_ms,
                error_message=msg,
            )

        if isinstance(exc, requests.exceptions.ConnectionError):
            stage, category, code, unknown = _classify_connection_error(
                exc, stage_context=stage_context
            )
            return ClassifiedFailure(
                failure_stage=stage,
                error_category=category,
                error_code=code,
                exception_class=exc_cls,
                is_transient=True,
                is_unknown_outcome=unknown,
                is_auth_failure=False,
                is_credential_expired=False,
                requires_attention=False,
                request_path=request_path,
                duration_ms=duration_ms,
                error_message=msg,
            )

        return ClassifiedFailure(
            failure_stage=FailureStage.NETWORK_CONNECT,
            error_category=ErrorCategory.TCP_CONNECTION_ERROR,
            error_code="request_exception",
            exception_class=exc_cls,
            is_transient=True,
            is_unknown_outcome=False,
            is_auth_failure=False,
            is_credential_expired=False,
            requires_attention=False,
            request_path=request_path,
            duration_ms=duration_ms,
            error_message=msg,
        )

    @classmethod
    def classify_http_response(
        cls,
        response: Any,
        *,
        stage_context: str = "submit",
        request_path: str = "",
        duration_ms: int | None = None,
    ) -> ClassifiedFailure:
        status_code = int(getattr(response, "status_code", 0) or 0)
        raw_text = getattr(response, "text", "") or ""
        sanitized_resp = sanitize_text(
            raw_text, max_len=AQMS_MAX_SANITIZED_RESPONSE_LENGTH
        )
        headers = getattr(response, "headers", None) or {}
        retry_after = parse_retry_after(
            headers.get("Retry-After") or headers.get("retry-after")
        )
        body_json = _safe_response_json(response)

        if stage_context == "auth":
            stage = FailureStage.HTTP_AUTH
        elif stage_context == "scrape":
            stage = FailureStage.HTTP_SCRAPE
        else:
            stage = FailureStage.HTTP_SUBMIT

        # Rate limiting (429)
        if status_code == 429:
            return ClassifiedFailure(
                failure_stage=stage,
                error_category=ErrorCategory.RATE_LIMITED,
                error_code="http_429",
                exception_class="HTTPError",
                is_transient=True,
                is_unknown_outcome=False,
                is_auth_failure=False,
                is_credential_expired=False,
                requires_attention=False,
                http_status=429,
                retry_after_seconds=retry_after,
                request_path=request_path,
                duration_ms=duration_ms,
                sanitized_response=sanitized_resp,
                error_message="AQMS rate limit exceeded (HTTP 429).",
            )

        # Request timeout (408)
        if status_code == 408:
            return ClassifiedFailure(
                failure_stage=stage,
                error_category=ErrorCategory.HTTP_REQUEST_TIMEOUT,
                error_code="http_408",
                exception_class="HTTPError",
                is_transient=True,
                is_unknown_outcome=(stage_context == "submit"),
                is_auth_failure=False,
                is_credential_expired=False,
                requires_attention=False,
                http_status=408,
                request_path=request_path,
                duration_ms=duration_ms,
                sanitized_response=sanitized_resp,
                error_message="AQMS returned HTTP 408 Request Timeout.",
            )

        # Server errors (500-599, including IIS HTML 503 Service Unavailable)
        if 500 <= status_code < 600:
            is_gw_timeout = status_code == 504
            category = (
                ErrorCategory.GATEWAY_TIMEOUT
                if is_gw_timeout
                else ErrorCategory.REMOTE_SERVER_ERROR
            )
            detail_hint = f": {sanitized_resp[:200]}" if sanitized_resp else ""
            return ClassifiedFailure(
                failure_stage=stage,
                error_category=category,
                error_code=f"http_{status_code}",
                exception_class="HTTPError",
                is_transient=True,
                is_unknown_outcome=(is_gw_timeout and stage_context == "submit"),
                is_auth_failure=False,
                is_credential_expired=False,
                requires_attention=False,
                http_status=status_code,
                retry_after_seconds=retry_after,
                request_path=request_path,
                duration_ms=duration_ms,
                sanitized_response=sanitized_resp,
                error_message=f"Remote AQMS server error (HTTP {status_code}){detail_hint}",
            )

        # Auth endpoint 4xx (including AQMS exact expired payload:
        # HTTP 400 {"error":"invalid_grant","error_description":"User Expired."})
        if stage_context == "auth":
            err_code_body = str((body_json or {}).get("error") or "").strip()
            err_desc = str(
                (body_json or {}).get("error_description")
                or (body_json or {}).get("message")
                or ""
            ).strip()
            combined_lower = f"{err_code_body} {err_desc} {sanitized_resp}".lower()
            is_expired = any(
                kw in combined_lower
                for kw in ("expired", "expire", "deactivated", "disabled", "suspended")
            )
            if is_expired:
                return ClassifiedFailure(
                    failure_stage=FailureStage.HTTP_AUTH,
                    error_category=ErrorCategory.CREDENTIAL_EXPIRED,
                    error_code=err_code_body or "credential_expired",
                    exception_class="AQMSCredentialAuthError",
                    is_transient=False,
                    is_unknown_outcome=False,
                    is_auth_failure=True,
                    is_credential_expired=True,
                    requires_attention=True,
                    http_status=status_code,
                    request_path=request_path,
                    duration_ms=duration_ms,
                    sanitized_response=sanitized_resp,
                    error_message=sanitize_text(
                        err_desc or f"AQMS credential expired (HTTP {status_code})."
                    ),
                )

            return ClassifiedFailure(
                failure_stage=FailureStage.HTTP_AUTH,
                error_category=ErrorCategory.INVALID_CREDENTIALS,
                error_code=err_code_body or f"http_{status_code}",
                exception_class="AQMSCredentialAuthError",
                is_transient=False,
                is_unknown_outcome=False,
                is_auth_failure=True,
                is_credential_expired=False,
                requires_attention=True,
                http_status=status_code,
                request_path=request_path,
                duration_ms=duration_ms,
                sanitized_response=sanitized_resp,
                error_message=sanitize_text(
                    err_desc
                    or f"AQMS rejected authentication credentials (HTTP {status_code})."
                ),
            )

        # Submit endpoint 404 -> AQMS uses 404 for unauthorized / expired access token
        if stage_context == "submit" and status_code == 404:
            return ClassifiedFailure(
                failure_stage=FailureStage.HTTP_SUBMIT,
                error_category=ErrorCategory.TOKEN_EXPIRED,
                error_code="http_404_unauthorized",
                exception_class="HTTPError",
                is_transient=False,
                is_unknown_outcome=False,
                is_auth_failure=True,
                is_credential_expired=False,
                requires_attention=True,
                http_status=404,
                request_path=request_path,
                duration_ms=duration_ms,
                sanitized_response=sanitized_resp,
                error_message="AQMS returned HTTP 404 (unauthorized access or expired token).",
            )

        if status_code in (401, 403):
            return ClassifiedFailure(
                failure_stage=stage,
                error_category=ErrorCategory.AUTH_REJECTED,
                error_code=f"http_{status_code}",
                exception_class="HTTPError",
                is_transient=False,
                is_unknown_outcome=False,
                is_auth_failure=True,
                is_credential_expired=False,
                requires_attention=True,
                http_status=status_code,
                request_path=request_path,
                duration_ms=duration_ms,
                sanitized_response=sanitized_resp,
                error_message=f"AQMS authorization rejected (HTTP {status_code}).",
            )

        if status_code == 400:
            lowered = sanitized_resp.lower()
            is_station_err = "station" in lowered and (
                "not found" in lowered or "invalid" in lowered or "unknown" in lowered
            )
            return ClassifiedFailure(
                failure_stage=stage,
                error_category=(
                    ErrorCategory.INVALID_STATION_ID
                    if is_station_err
                    else ErrorCategory.BAD_REQUEST
                ),
                error_code="invalid_station_id" if is_station_err else "http_400",
                exception_class="HTTPError",
                is_transient=False,
                is_unknown_outcome=False,
                is_auth_failure=False,
                is_credential_expired=False,
                requires_attention=True,
                http_status=400,
                request_path=request_path,
                duration_ms=duration_ms,
                sanitized_response=sanitized_resp,
                error_message=(
                    f"AQMS rejected submission payload (HTTP 400): {sanitized_resp[:300]}"
                    if sanitized_resp
                    else "AQMS rejected submission payload (HTTP 400 Bad Request)."
                ),
            )

        if status_code == 404:
            return ClassifiedFailure(
                failure_stage=stage,
                error_category=ErrorCategory.ENDPOINT_NOT_FOUND,
                error_code="http_404",
                exception_class="HTTPError",
                is_transient=False,
                is_unknown_outcome=False,
                is_auth_failure=False,
                is_credential_expired=False,
                requires_attention=True,
                http_status=404,
                request_path=request_path,
                duration_ms=duration_ms,
                sanitized_response=sanitized_resp,
                error_message=f"AQMS endpoint not found (HTTP 404) on {request_path}.",
            )

        return ClassifiedFailure(
            failure_stage=stage,
            error_category=ErrorCategory.HTTP_CLIENT_ERROR,
            error_code=f"http_{status_code}",
            exception_class="HTTPError",
            is_transient=False,
            is_unknown_outcome=False,
            is_auth_failure=False,
            is_credential_expired=False,
            requires_attention=True,
            http_status=status_code or None,
            request_path=request_path,
            duration_ms=duration_ms,
            sanitized_response=sanitized_resp,
            error_message=f"Unexpected AQMS HTTP {status_code}: {sanitized_resp[:300]}",
        )

    @classmethod
    def classify_exception(
        cls,
        exc: Exception,
        *,
        stage_context: str = "submit",
        request_path: str = "",
        duration_ms: int | None = None,
    ) -> ClassifiedFailure:
        if isinstance(exc, requests.exceptions.RequestException):
            return cls.classify_requests_exception(
                exc,
                stage_context=stage_context,
                request_path=request_path,
                duration_ms=duration_ms,
            )

        exc_cls = exc.__class__.__name__
        msg = sanitize_text(str(exc)) or exc_cls

        if isinstance(exc, AQMSConfigError):
            return ClassifiedFailure(
                failure_stage=FailureStage.LOCAL_CONFIG,
                error_category=ErrorCategory.CONFIG_ERROR,
                error_code=exc.error_code or "config_error",
                exception_class=exc_cls,
                is_transient=False,
                is_unknown_outcome=False,
                is_auth_failure=False,
                is_credential_expired=False,
                requires_attention=True,
                request_path=request_path or exc.request_path,
                duration_ms=duration_ms if duration_ms is not None else exc.duration_ms,
                error_message=msg,
            )

        if isinstance(exc, AQMSPayloadEncryptionError):
            return ClassifiedFailure(
                failure_stage=FailureStage.PAYLOAD_ENCRYPTION,
                error_category=ErrorCategory.ENCRYPTION_ERROR,
                error_code=exc.error_code or "encryption_error",
                exception_class=exc_cls,
                is_transient=False,
                is_unknown_outcome=False,
                is_auth_failure=False,
                is_credential_expired=False,
                requires_attention=True,
                request_path=request_path,
                duration_ms=duration_ms,
                error_message=msg,
            )

        if isinstance(exc, AQMSResponseDecryptionError):
            return ClassifiedFailure(
                failure_stage=FailureStage.AQMS_APPLICATION,
                error_category=ErrorCategory.RESPONSE_DECRYPT_ERROR,
                error_code=exc.error_code or "response_decrypt_error",
                exception_class=exc_cls,
                is_transient=False,
                is_unknown_outcome=False,
                is_auth_failure=False,
                is_credential_expired=False,
                requires_attention=True,
                http_status=exc.http_status,
                request_path=request_path or exc.request_path,
                duration_ms=duration_ms if duration_ms is not None else exc.duration_ms,
                sanitized_response=sanitize_text(
                    exc.sanitized_response, max_len=AQMS_MAX_SANITIZED_RESPONSE_LENGTH
                ),
                error_message=msg,
            )

        if isinstance(exc, AQMSApplicationError):
            return ClassifiedFailure(
                failure_stage=FailureStage.AQMS_APPLICATION,
                error_category=(
                    ErrorCategory.AQMS_EMPTY_CONFIRMATION
                    if exc.error_code == "empty_confirmation"
                    else ErrorCategory.AQMS_PAYLOAD_REJECTED
                ),
                error_code=exc.error_code or "aqms_application_error",
                exception_class=exc_cls,
                is_transient=False,
                is_unknown_outcome=False,
                is_auth_failure=False,
                is_credential_expired=False,
                requires_attention=True,
                http_status=exc.http_status,
                request_path=request_path or exc.request_path,
                duration_ms=duration_ms if duration_ms is not None else exc.duration_ms,
                sanitized_response=sanitize_text(
                    exc.sanitized_response, max_len=AQMS_MAX_SANITIZED_RESPONSE_LENGTH
                ),
                error_message=msg,
            )

        if isinstance(exc, AQMSAggregationError):
            return ClassifiedFailure(
                failure_stage=FailureStage.LOCAL_AGGREGATION,
                error_category=ErrorCategory.AGGREGATION_ERROR,
                error_code=exc.error_code or "aggregation_error",
                exception_class=exc_cls,
                is_transient=False,
                is_unknown_outcome=False,
                is_auth_failure=False,
                is_credential_expired=False,
                requires_attention=True,
                error_message=msg,
            )

        if isinstance(exc, AQMSCredentialAuthError):
            return ClassifiedFailure(
                failure_stage=FailureStage.HTTP_AUTH,
                error_category=(
                    ErrorCategory.CREDENTIAL_EXPIRED
                    if exc.is_expired
                    else ErrorCategory.INVALID_CREDENTIALS
                ),
                error_code=exc.error_code or "auth_error",
                exception_class=exc_cls,
                is_transient=False,
                is_unknown_outcome=False,
                is_auth_failure=True,
                is_credential_expired=exc.is_expired,
                requires_attention=True,
                http_status=exc.http_status,
                request_path=request_path or exc.request_path,
                duration_ms=duration_ms if duration_ms is not None else exc.duration_ms,
                sanitized_response=sanitize_text(
                    exc.sanitized_response, max_len=AQMS_MAX_SANITIZED_RESPONSE_LENGTH
                ),
                error_message=msg,
            )

        if isinstance(exc, AQMSRemoteUnavailableError):
            return ClassifiedFailure(
                failure_stage=(
                    FailureStage.NETWORK_READ
                    if exc.is_unknown_outcome
                    else FailureStage.HTTP_SUBMIT
                ),
                error_category=ErrorCategory.REMOTE_SERVER_ERROR,
                error_code=exc.error_code or "remote_unavailable",
                exception_class=exc_cls,
                is_transient=True,
                is_unknown_outcome=exc.is_unknown_outcome,
                is_auth_failure=False,
                is_credential_expired=False,
                requires_attention=False,
                http_status=exc.http_status,
                retry_after_seconds=exc.retry_after_seconds,
                request_path=request_path or exc.request_path,
                duration_ms=duration_ms if duration_ms is not None else exc.duration_ms,
                sanitized_response=sanitize_text(
                    exc.sanitized_response, max_len=AQMS_MAX_SANITIZED_RESPONSE_LENGTH
                ),
                error_message=msg,
            )

        if isinstance(exc, (OperationalError, InterfaceError, DatabaseError)):
            return ClassifiedFailure(
                failure_stage=FailureStage.LOCAL_PERSISTENCE,
                error_category=ErrorCategory.LOCAL_DB_ERROR,
                error_code="local_db_error",
                exception_class=exc_cls,
                is_transient=True,
                is_unknown_outcome=False,
                is_auth_failure=False,
                is_credential_expired=False,
                requires_attention=True,
                error_message=msg,
            )

        return ClassifiedFailure(
            failure_stage=FailureStage.UNEXPECTED,
            error_category=ErrorCategory.UNEXPECTED_ERROR,
            error_code="unexpected_error",
            exception_class=exc_cls,
            is_transient=False,
            is_unknown_outcome=False,
            is_auth_failure=False,
            is_credential_expired=False,
            requires_attention=True,
            request_path=request_path,
            duration_ms=duration_ms,
            error_message=msg,
        )
