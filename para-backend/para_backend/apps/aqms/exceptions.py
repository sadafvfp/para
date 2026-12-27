"""Structured exception hierarchy for the AQMS app."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class AQMErrorBase(Exception):
    """Base exception for all AQMS errors."""

    def __init__(
        self,
        message: str = "",
        *,
        error_code: str = "",
        http_status: int | None = None,
        sanitized_response: str = "",
        duration_ms: int | None = None,
        request_path: str = "",
    ):
        super().__init__(message)
        self.error_code = error_code
        self.http_status = http_status
        self.sanitized_response = sanitized_response
        self.duration_ms = duration_ms
        self.request_path = request_path


class AQMSConfigError(AQMErrorBase):
    """Local configuration, missing secret, or master-key decryption error."""


class AQMSPayloadEncryptionError(AQMErrorBase):
    """Failure while encrypting outbound AQMS payload."""


class AQMSResponseDecryptionError(AQMErrorBase):
    """Failure while decrypting or parsing an HTTP 200 AQMS response."""


class AQMSApplicationError(AQMErrorBase):
    """Application-level rejection inside an AQMS response body."""


class AQMSAggregationError(AQMErrorBase):
    """Failure reading or validating local hourly measurements."""


class AQMSCredentialAuthError(AQMErrorBase):
    """Credential rejected by AQMS (expired, invalid_grant, disabled, unauthorized)."""

    def __init__(self, message: str = "", *, is_expired: bool = False, **kwargs: Any):
        super().__init__(message, **kwargs)
        self.is_expired = is_expired


class AQMSRemoteUnavailableError(AQMErrorBase):
    """Transient remote outage (network/DNS/connect/read timeout/5xx/429)."""

    def __init__(
        self,
        message: str = "",
        *,
        retry_after_seconds: int | None = None,
        is_unknown_outcome: bool = False,
        **kwargs: Any,
    ):
        super().__init__(message, **kwargs)
        self.retry_after_seconds = retry_after_seconds
        self.is_unknown_outcome = is_unknown_outcome


class AQMSRetryException(AQMErrorBase):
    """Backward-compatible retry signal."""


@dataclass(frozen=True)
class ClassifiedFailure:
    """Normalized diagnostic record produced by ``AQMSFailureClassifier``."""

    failure_stage: str
    error_category: str
    error_code: str
    exception_class: str
    is_transient: bool
    is_unknown_outcome: bool
    is_auth_failure: bool
    is_credential_expired: bool
    requires_attention: bool
    http_status: int | None = None
    retry_after_seconds: int | None = None
    request_path: str = ""
    duration_ms: int | None = None
    sanitized_response: str = ""
    error_message: str = ""
