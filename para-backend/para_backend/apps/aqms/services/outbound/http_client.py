"""
Low-level HTTP client for outbound communication with the external AQMS API.

Preserves full protocol compatibility with ``https://aqms.doe.ir``:
- Login: ``POST /Service/v1/login/`` (``application/x-www-form-urlencoded`` with
  ``username``, ``password``, ``grant_type=password``).
- Insert: ``POST /Service/api/v2/GasHourly/Insert`` (``application/x-www-form-urlencoded``
  with ``StationId``, ``Data`` = AES-256-CBC encrypted JSON list, and
  ``Authorization: Bearer <token>``).
- Decrypted HTTP 200 response ``data`` contains the list of accepted row datetimes
  (e.g. ``["2026-12-26 23:00:00"]``).
"""

from __future__ import annotations

from dataclasses import dataclass
import threading
import time
from typing import Any, Iterable

from django.conf import settings
import requests
from requests.adapters import HTTPAdapter

from ...crypto import AQMSTransportCrypto
from ...exceptions import AQMSApplicationError, AQMSResponseDecryptionError
from .failure_classifier import extract_request_path, sanitize_text

_http_local = threading.local()


@dataclass(frozen=True)
class HTTPExchangeResult:
    response: requests.Response
    duration_ms: int
    request_path: str


@dataclass(frozen=True)
class ParsedInsertResponse:
    confirmed_dates: frozenset[str]
    unconfirmed_dates: frozenset[str]
    decrypted_summary: str


def normalize_aqms_date_string(value: Any) -> str | None:
    """
    Normalize AQMS timestamp strings (e.g. ``'2026-12-26 23:00:00'`` or
    ``'2026-12-26T23:00:00'``) into canonical ``'YYYY-MM-DD HH:MM:SS'`` format.
    """
    if not isinstance(value, str):
        return None
    text = value.strip().replace("T", " ")
    if not text:
        return None
    # Strip optional fractional seconds or trailing Z/+offset if ever returned
    if "." in text:
        text = text.split(".", 1)[0]
    if text.endswith("Z"):
        text = text[:-1]
    if len(text) >= 19:
        text = text[:19]
    return text


class AQMSHttpClient:
    """Thread-safe pooled HTTP client for AQMS outbound login and hourly insert."""

    @staticmethod
    def _get_session() -> requests.Session:
        session = getattr(_http_local, "session", None)
        if session is None:
            session = requests.Session()
            # Explicitly disable hidden urllib3 retries so our failure classifier
            # sees every real transport error and applies stage-aware policies.
            adapter = HTTPAdapter(pool_connections=8, pool_maxsize=20, max_retries=0)
            session.mount("http://", adapter)
            session.mount("https://", adapter)
            _http_local.session = session
        return session

    @staticmethod
    def get_login_url() -> str:
        return getattr(
            settings, "AQMS_LOGIN_URL", "https://aqms.doe.ir/Service/v1/login/"
        )

    @staticmethod
    def get_insert_url() -> str:
        return getattr(
            settings,
            "AQMS_INSERT_URL",
            "https://aqms.doe.ir/Service/api/v2/GasHourly/Insert",
        )

    @classmethod
    def login(cls, *, username: str, password: str) -> HTTPExchangeResult:
        url = cls.get_login_url()
        request_path = extract_request_path(url)
        connect_timeout = int(getattr(settings, "AQMS_CONNECT_TIMEOUT", 10))
        auth_timeout = int(getattr(settings, "AQMS_AUTH_TIMEOUT", 30))
        verify_ssl = bool(getattr(settings, "AQMS_VERIFY_SSL", True))

        session = cls._get_session()
        started = time.monotonic()
        response = session.post(
            url,
            data={
                "username": username,
                "password": password,
                "grant_type": "password",
            },
            timeout=(connect_timeout, auth_timeout),
            verify=verify_ssl,
        )
        duration_ms = int((time.monotonic() - started) * 1000)
        return HTTPExchangeResult(
            response=response,
            duration_ms=duration_ms,
            request_path=request_path,
        )

    @classmethod
    def insert_hourly_batch(
        cls,
        *,
        station_id: int,
        records: list[dict[str, Any]],
        access_token: str,
        aes_key: bytes,
        aes_iv: bytes,
    ) -> HTTPExchangeResult:
        url = cls.get_insert_url()
        request_path = extract_request_path(url)
        connect_timeout = int(getattr(settings, "AQMS_CONNECT_TIMEOUT", 10))
        read_timeout = int(getattr(settings, "AQMS_READ_TIMEOUT", 40))
        verify_ssl = bool(getattr(settings, "AQMS_VERIFY_SSL", True))

        encrypted_data = AQMSTransportCrypto.encrypt_json(records, aes_key, aes_iv)
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Authorization": f"Bearer {access_token}",
        }
        body = {
            "StationId": station_id,
            "Data": encrypted_data,
        }

        session = cls._get_session()
        started = time.monotonic()
        response = session.post(
            url,
            data=body,
            headers=headers,
            timeout=(connect_timeout, read_timeout),
            verify=verify_ssl,
        )
        duration_ms = int((time.monotonic() - started) * 1000)
        return HTTPExchangeResult(
            response=response,
            duration_ms=duration_ms,
            request_path=request_path,
        )

    @classmethod
    def parse_insert_success_response(
        cls,
        response: requests.Response,
        *,
        aes_key: bytes,
        aes_iv: bytes,
        expected_dates: Iterable[str],
        duration_ms: int | None = None,
        request_path: str = "",
    ) -> ParsedInsertResponse:
        """
        Parse and validate an HTTP 200 response from ``GasHourly/Insert``.

        AQMS returns JSON containing encrypted ``data`` which decrypts to a list
        of confirmed datetime strings (e.g. ``["2026-12-26 23:00:00"]``), or in
        some endpoints a list of echoed record objects with ``"Date"``.
        """
        expected_set = {
            norm for d in expected_dates if (norm := normalize_aqms_date_string(d))
        }
        try:
            body = response.json()
        except Exception as exc:
            raise AQMSApplicationError(
                "AQMS returned HTTP 200 with non-JSON body.",
                error_code="invalid_json_response",
                http_status=200,
                sanitized_response=sanitize_text(getattr(response, "text", "")),
                duration_ms=duration_ms,
                request_path=request_path,
            ) from exc

        if not isinstance(body, dict):
            raise AQMSApplicationError(
                "AQMS returned HTTP 200 with unexpected JSON root type.",
                error_code="unexpected_response_format",
                http_status=200,
                sanitized_response=sanitize_text(str(body)),
                duration_ms=duration_ms,
                request_path=request_path,
            )

        encrypted_payload = body.get("data")
        if encrypted_payload is None:
            encrypted_payload = body.get("Data")

        if not encrypted_payload:
            err_msg = body.get("message") or body.get("error_description") or body.get("error")
            raise AQMSApplicationError(
                sanitize_text(
                    err_msg or "AQMS HTTP 200 response is missing encrypted 'data' field."
                ),
                error_code="missing_response_data",
                http_status=200,
                sanitized_response=sanitize_text(str(body)),
                duration_ms=duration_ms,
                request_path=request_path,
            )

        try:
            decrypted = AQMSTransportCrypto.decrypt_json(
                str(encrypted_payload), aes_key, aes_iv
            )
        except AQMSResponseDecryptionError as exc:
            raise AQMSResponseDecryptionError(
                str(exc),
                error_code="response_decrypt_error",
                http_status=200,
                sanitized_response=sanitize_text(
                    f"stationId={body.get('stationId') or body.get('StationId')} [ENCRYPTED_DATA_UNDCRYPTABLE]"
                ),
                duration_ms=duration_ms,
                request_path=request_path,
            ) from exc

        confirmed: set[str] = set()
        if isinstance(decrypted, list):
            for item in decrypted:
                if isinstance(item, str):
                    norm = normalize_aqms_date_string(item)
                    if norm and (not expected_set or norm in expected_set):
                        confirmed.add(norm)
                elif isinstance(item, dict):
                    raw_dt = item.get("Date") or item.get("date")
                    norm = normalize_aqms_date_string(raw_dt)
                    if norm and (not expected_set or norm in expected_set):
                        confirmed.add(norm)
        elif isinstance(decrypted, dict):
            if decrypted.get("success") is False or decrypted.get("error"):
                raise AQMSApplicationError(
                    sanitize_text(
                        decrypted.get("message")
                        or decrypted.get("error")
                        or "AQMS application-level rejection in decrypted response."
                    ),
                    error_code="aqms_rejected",
                    http_status=200,
                    sanitized_response=sanitize_text(str(decrypted)),
                    duration_ms=duration_ms,
                    request_path=request_path,
                )
            raw_dt = decrypted.get("Date") or decrypted.get("date")
            norm = normalize_aqms_date_string(raw_dt)
            if norm and (not expected_set or norm in expected_set):
                confirmed.add(norm)
        elif isinstance(decrypted, str):
            norm = normalize_aqms_date_string(decrypted)
            if norm and (not expected_set or norm in expected_set):
                confirmed.add(norm)
        else:
            raise AQMSApplicationError(
                "AQMS decrypted response had an unsupported structure.",
                error_code="unsupported_decrypted_format",
                http_status=200,
                sanitized_response=sanitize_text(str(decrypted)),
                duration_ms=duration_ms,
                request_path=request_path,
            )

        if not confirmed:
            raise AQMSApplicationError(
                "AQMS returned HTTP 200 but confirmed 0 submitted measurement hours.",
                error_code="empty_confirmation",
                http_status=200,
                sanitized_response=sanitize_text(str(decrypted)),
                duration_ms=duration_ms,
                request_path=request_path,
            )

        unconfirmed = expected_set - confirmed
        summary = sanitize_text(
            f"confirmed={sorted(confirmed)}"
            + (f" unconfirmed={sorted(unconfirmed)}" if unconfirmed else "")
        )
        return ParsedInsertResponse(
            confirmed_dates=frozenset(confirmed),
            unconfirmed_dates=frozenset(unconfirmed),
            decrypted_summary=summary,
        )
