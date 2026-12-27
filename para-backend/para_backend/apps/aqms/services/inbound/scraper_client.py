"""
HTTP client for inbound scraping from ``https://aqms.doe.ir``.

Establishes an ``ASP.NET_SessionId`` cookie from the homepage using browser-like
headers and queries ``POST /Home/GetAQIData/`` for 24-hour (``type=1``) and
12-hour NowCast (``type=2``) AQI datasets.
"""

from __future__ import annotations

from datetime import datetime
import time
from typing import Any

from django.conf import settings
from django.utils import timezone
import jdatetime
import requests
from requests.adapters import HTTPAdapter

from para_backend.apps.device.utils import ensure_aware_datetime
from ...constants import (
    AQMS_REMOTE_TYPE_12H,
    AQMS_REMOTE_TYPE_24H,
    AQMS_SCRAPE_DEFAULT_HEADERS,
)
from ...exceptions import AQMSApplicationError
from ...models.enums import AQMSMeasurementGranularity
from ..outbound.failure_classifier import extract_request_path, sanitize_text


def granularity_to_remote_type(granularity: int) -> int:
    if int(granularity) == int(AQMSMeasurementGranularity.TWELVE_HOURS):
        return AQMS_REMOTE_TYPE_12H
    if int(granularity) == int(AQMSMeasurementGranularity.TWENTY_FOUR_HOURS):
        return AQMS_REMOTE_TYPE_24H
    raise ValueError(f"Unsupported AQMS measurement granularity: {granularity!r}")


def format_shamsi_query_hour(dt: datetime) -> str:
    """Format an aware datetime into ``YYYY/MM/DD HH:00`` in Shamsi (Asia/Tehran)."""
    local_dt = timezone.localtime(ensure_aware_datetime(dt)).replace(
        minute=0, second=0, microsecond=0
    )
    jdt = jdatetime.datetime.fromgregorian(datetime=local_dt.replace(tzinfo=None))
    return jdt.strftime("%Y/%m/%d %H:00")


class AQMSScraperClient:
    """Session-based HTTP scraper for ``https://aqms.doe.ir/Home/GetAQIData/``."""

    def __init__(self, *, base_url: str | None = None):
        self.base_url = (
            base_url
            or getattr(settings, "AQMS_SCRAPE_BASE_URL", "https://aqms.doe.ir")
        ).rstrip("/")
        self.connect_timeout = int(getattr(settings, "AQMS_CONNECT_TIMEOUT", 10))
        self.scrape_timeout = int(getattr(settings, "AQMS_SCRAPE_TIMEOUT", 30))
        self.verify_ssl = bool(getattr(settings, "AQMS_VERIFY_SSL", True))
        self.session = requests.Session()
        adapter = HTTPAdapter(pool_connections=4, pool_maxsize=4, max_retries=0)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)
        self.session.headers.update(
            {
                **AQMS_SCRAPE_DEFAULT_HEADERS,
                "Referer": f"{self.base_url}/",
            }
        )
        self._session_ready = False

    def close(self) -> None:
        self.session.close()

    def __enter__(self) -> "AQMSScraperClient":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def establish_session(self) -> str | None:
        """Fetch the AQMS homepage to obtain ``ASP.NET_SessionId`` cookie."""
        url = f"{self.base_url}/"
        resp = self.session.get(
            url,
            timeout=(self.connect_timeout, self.scrape_timeout),
            verify=self.verify_ssl,
        )
        resp.raise_for_status()
        sess_id = self.session.cookies.get("ASP.NET_SessionId")
        if sess_id:
            self.session.headers["Cookie"] = (
                f"AspxAutoDetectCookieSupport=1; ASP.NET_SessionId={sess_id};"
            )
        self._session_ready = True
        return sess_id

    def fetch_hour_rows(
        self,
        target_hour: datetime,
        granularity: int,
    ) -> tuple[list[dict[str, Any]], int, str]:
        """
        Fetch AQMS station measurement rows for one hourly timestamp and
        granularity (12 or 24). Returns ``(rows, duration_ms, request_path)``.
        """
        if not self._session_ready:
            self.establish_session()

        remote_type = granularity_to_remote_type(granularity)
        url = f"{self.base_url}/Home/GetAQIData/"
        request_path = extract_request_path(url)
        payload = {
            "Date": format_shamsi_query_hour(target_hour),
            "type": remote_type,
        }

        started = time.monotonic()
        resp = self.session.post(
            url,
            data=payload,
            timeout=(self.connect_timeout, self.scrape_timeout),
            verify=self.verify_ssl,
        )
        duration_ms = int((time.monotonic() - started) * 1000)

        if resp.status_code != 200:
            exc = requests.exceptions.HTTPError(
                f"AQMS scrape HTTP {resp.status_code}", response=resp
            )
            raise exc

        try:
            body = resp.json()
        except Exception as exc:
            raise AQMSApplicationError(
                "AQMS GetAQIData returned non-JSON body.",
                error_code="scrape_invalid_json",
                http_status=200,
                sanitized_response=sanitize_text(getattr(resp, "text", "")),
                duration_ms=duration_ms,
                request_path=request_path,
            ) from exc

        if not isinstance(body, dict) or "Data" not in body:
            raise AQMSApplicationError(
                "AQMS GetAQIData JSON response is missing 'Data' key.",
                error_code="scrape_missing_data_key",
                http_status=200,
                sanitized_response=sanitize_text(str(body)),
                duration_ms=duration_ms,
                request_path=request_path,
            )

        rows = body.get("Data")
        if rows is None:
            return [], duration_ms, request_path
        if not isinstance(rows, list):
            raise AQMSApplicationError(
                "AQMS GetAQIData 'Data' field is not a list.",
                error_code="scrape_invalid_data_type",
                http_status=200,
                sanitized_response=sanitize_text(str(body)),
                duration_ms=duration_ms,
                request_path=request_path,
            )
        return rows, duration_ms, request_path
