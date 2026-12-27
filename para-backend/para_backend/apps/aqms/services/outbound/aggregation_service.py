"""
Hourly measurement retrieval and AQMS payload formatting.

Supports two data sources cleanly without duplicating submission logic:
1. ``INTERNAL_DB``: Reads fresh hourly averages directly from existing
   TimescaleDB continuous aggregates (``hourly_sapa``, ``hourly_ospm``,
   ``hourly_esps``, ``hourly_sata``) using an extensible pollutant registry.
2. ``SHIRAZ_SARV``: Fetches latest hourly averages for external Shiraz
   municipality stations from ``https://back.shiraz.ir/sarv/`` and snapshots
   them onto ``AQMSPendingHour.cached_payload`` so outages never lose data.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from difflib import SequenceMatcher
import logging
import math
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.utils import timezone
import requests

from para_backend.apps.device.utils import ensure_aware_datetime
from ...constants import (
    AQMS_HOURLY_CAGG_BY_DEVICE_TYPE,
    AQMS_POLLUTANT_SPECS,
)
from ...exceptions import AQMSAggregationError
from ...models import AQMSDeviceConnection, AQMSPendingHour, ConnectionDataSource

logger = logging.getLogger("para_backend.aqms.outbound")

_SARV_STATIONS_CACHE_KEY = "aqms:shiraz_sarv:stations_list"
_SARV_STATIONS_CACHE_TTL_SECONDS = 3600


def format_aqms_date_label(bucket_start: datetime) -> str:
    """
    Convert an aware hourly bucket start (e.g. ``13:00+03:30`` representing
    ``[13:00, 14:00)``) into AQMS's expected end-of-hour Tehran local string
    (``'YYYY-MM-DD 14:00:00'``).
    """
    local_start = timezone.localtime(ensure_aware_datetime(bucket_start))
    end_of_hour = (local_start + timedelta(hours=1)).replace(
        minute=0, second=0, microsecond=0
    )
    return end_of_hour.strftime("%Y-%m-%d %H:%M:%S")


def normalize_hour_bucket(dt: datetime) -> datetime:
    """Floor a datetime to an exact Asia/Tehran hourly bucket start."""
    local_dt = timezone.localtime(ensure_aware_datetime(dt))
    return local_dt.replace(minute=0, second=0, microsecond=0)


@dataclass
class PreparedBatchMeasurements:
    """Per-hour classification produced before encrypting/sending a batch."""

    valid_records: list[tuple[AQMSPendingHour, str, dict[str, Any]]] = field(
        default_factory=list
    )
    missing_data_hours: list[AQMSPendingHour] = field(default_factory=list)
    invalid_hours: list[tuple[AQMSPendingHour, str]] = field(default_factory=list)


class ShirazSarvClient:
    """Client for external Shiraz SARV air stations (non-local devices)."""

    @staticmethod
    def _base_url() -> str:
        return (
            getattr(settings, "SHIRAZ_SARV_BASE_URL", "https://back.shiraz.ir/sarv")
            or ""
        ).rstrip("/")

    @staticmethod
    def _headers() -> dict[str, str]:
        token = (getattr(settings, "SHIRAZ_SARV_API_TOKEN", "") or "").strip()
        if not token:
            raise AQMSAggregationError(
                "PARA_BACKEND_SHIRAZ_SARV_API_TOKEN is not configured.",
                error_code="shiraz_sarv_token_missing",
            )
        return {"Authorization": f"Api-Key {token}"}

    @classmethod
    def _get_station_list(cls) -> list[dict[str, Any]]:
        try:
            cached = cache.get(_SARV_STATIONS_CACHE_KEY)
            if isinstance(cached, list) and cached:
                return cached
        except Exception:
            pass

        url = f"{cls._base_url()}/devices/?device_type=air"
        timeout = int(getattr(settings, "SHIRAZ_SARV_TIMEOUT", 15))
        verify = bool(getattr(settings, "SHIRAZ_SARV_VERIFY_SSL", True))
        resp = requests.get(url, headers=cls._headers(), timeout=timeout, verify=verify)
        resp.raise_for_status()
        results = resp.json().get("results") or []
        try:
            cache.set(
                _SARV_STATIONS_CACHE_KEY,
                results,
                timeout=_SARV_STATIONS_CACHE_TTL_SECONDS,
            )
        except Exception:
            pass
        return results

    @classmethod
    def resolve_station_id(cls, conn: AQMSDeviceConnection) -> str | None:
        if conn.external_source_id:
            return conn.external_source_id.strip()

        target_name = (
            conn.external_station_name
            or conn.aqms_name
            or (conn.device.station_name if conn.device_id and conn.device else "")
        ).strip()
        if not target_name:
            return None

        results = cls._get_station_list()
        best_ratio = 0.0
        best_id: str | None = None
        for item in results:
            api_name = str(item.get("stationName") or "")
            ratio = SequenceMatcher(None, target_name, api_name).ratio()
            if ratio > best_ratio:
                best_ratio = ratio
                best_id = str(item["id"])

        if best_id and best_ratio >= 0.5:
            conn.external_source_id = best_id
            conn.save(update_fields=["external_source_id", "updated_at"])
            return best_id
        return None

    @classmethod
    def fetch_hourly_reading(
        cls,
        conn: AQMSDeviceConnection,
        bucket_start: datetime,
    ) -> dict[str, Any] | None:
        """
        Fetch latest hourly reading from SARV and return raw column values
        if SARV's timestamp matches ``bucket_start + 1h`` (end-of-hour label).
        """
        sarv_id = cls.resolve_station_id(conn)
        if not sarv_id:
            raise AQMSAggregationError(
                f"Unable to match Shiraz SARV station ID for connection AQMS #{conn.aqms_id}.",
                error_code="shiraz_sarv_station_not_found",
            )

        url = f"{cls._base_url()}/air/{sarv_id}/?granularity=1"
        timeout = int(getattr(settings, "SHIRAZ_SARV_TIMEOUT", 15))
        verify = bool(getattr(settings, "SHIRAZ_SARV_VERIFY_SSL", True))
        resp = requests.get(url, headers=cls._headers(), timeout=timeout, verify=verify)
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, dict):
            return None

        expected_iso_prefix = format_aqms_date_label(bucket_start).replace(" ", "T")
        actual_dt = str(data.get("created_datetime") or "").strip()
        if not actual_dt.startswith(expected_iso_prefix):
            return None

        return {
            "pm10": _coerce_optional_float(data.get("pm10")),
            "pm25": _coerce_optional_float(data.get("pm25")),
            "so2": _coerce_optional_float(data.get("so2")),
            "no2": _coerce_optional_float(data.get("no2")),
            "o3": _coerce_optional_float(data.get("o3")),
            "co": _coerce_optional_float(data.get("co")),
        }


def _coerce_optional_float(raw: Any) -> float | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, bool):
        raise ValueError(f"Boolean measurement value is invalid: {raw!r}")
    return float(raw)


class AQMSAggregationService:
    """Builds validated AQMS JSON records for a batch of ``AQMSPendingHour`` rows."""

    @staticmethod
    def _scale_for_pollutant(code: str) -> float:
        overrides = getattr(settings, "AQMS_POLLUTANT_SCALE_FACTORS", None) or {}
        if code in overrides:
            return float(overrides[code])
        return AQMS_POLLUTANT_SPECS[code].default_scale

    @classmethod
    def build_record_payload(
        cls,
        *,
        bucket_start: datetime,
        enabled_pollutants: list[str],
        raw_values: dict[str, float | None],
    ) -> tuple[dict[str, Any] | None, str | None]:
        """
        Convert raw hourly column values into one AQMS record dict.

        Returns ``(payload_dict, error_reason)``:
        - ``(None, None)`` if all enabled pollutants are ``None`` (missing data).
        - ``(None, "reason")`` if any pollutant value is invalid (NaN/Inf/out-of-bounds).
        - ``(payload_dict, None)`` when valid.
        """
        date_str = format_aqms_date_label(bucket_start)
        record: dict[str, Any] = {}
        has_any_non_null = False

        for code in enabled_pollutants:
            spec = AQMS_POLLUTANT_SPECS.get(code)
            if spec is None:
                return None, f"Unsupported AQMS pollutant code: {code!r}"

            raw_val = raw_values.get(spec.db_column)
            if raw_val is None:
                record[spec.aqms_value_key] = None
                record[spec.aqms_percent_key] = 0
                continue

            try:
                num = float(raw_val)
            except (TypeError, ValueError):
                return None, f"Non-numeric hourly value for {code}: {raw_val!r}"

            if not math.isfinite(num):
                return None, f"Non-finite hourly value for {code}: {num!r}"

            scaled = num * cls._scale_for_pollutant(code)
            if spec.min_valid is not None and scaled < spec.min_valid:
                return (
                    None,
                    f"Hourly {code} value {scaled} is below minimum valid bound {spec.min_valid}.",
                )
            if spec.max_valid is not None and scaled > spec.max_valid:
                return (
                    None,
                    f"Hourly {code} value {scaled} exceeds maximum valid bound {spec.max_valid}.",
                )

            has_any_non_null = True
            rounded = round(scaled, spec.decimals)
            record[spec.aqms_value_key] = rounded
            # Intentional AQMS percent bypass: 100 when positive value exists, else 0.
            record[spec.aqms_percent_key] = 100 if rounded > 0 else 0

        if not has_any_non_null:
            return None, None

        record["Date"] = date_str
        return record, None

    @classmethod
    def _fetch_internal_hourly_rows(
        cls,
        conn: AQMSDeviceConnection,
        hours: list[datetime],
    ) -> dict[datetime, dict[str, float | None]]:
        if not hours:
            return {}
        if conn.device_id is None or conn.device is None:
            raise AQMSAggregationError(
                f"Connection AQMS #{conn.aqms_id} has data_source=INTERNAL_DB but no linked Device.",
                error_code="missing_device",
            )

        device_type = conn.device.device_type
        cagg_cfg = AQMS_HOURLY_CAGG_BY_DEVICE_TYPE.get(device_type)
        if cagg_cfg is None:
            raise AQMSAggregationError(
                f"Device type '{device_type}' is not supported for AQMS hourly aggregation.",
                error_code="unsupported_device_type",
            )

        view_name, supported_cols = cagg_cfg
        requested_cols = []
        for code in conn.enabled_pollutants:
            spec = AQMS_POLLUTANT_SPECS.get(code)
            if spec is None or spec.db_column not in supported_cols:
                raise AQMSAggregationError(
                    f"Pollutant '{code}' is not available on view '{view_name}'.",
                    error_code="unsupported_pollutant",
                )
            if spec.db_column not in requested_cols:
                requested_cols.append(spec.db_column)

        col_sql = ", ".join(requested_cols)
        normalized_hours = [normalize_hour_bucket(h) for h in hours]

        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT hour, {col_sql}
                FROM {view_name}
                WHERE device_id = %s
                  AND hour = ANY(%s)
                ORDER BY hour ASC;
                """,
                [conn.device.device_id, normalized_hours],
            )
            fetched = cursor.fetchall()

        by_hour: dict[datetime, dict[str, float | None]] = {}
        for row in fetched:
            hour_key = normalize_hour_bucket(row[0])
            by_hour[hour_key] = {
                col_name: row[idx]
                for idx, col_name in enumerate(requested_cols, start=1)
            }
        return by_hour

    @classmethod
    def prepare_batch(
        cls,
        conn: AQMSDeviceConnection,
        pending_hours: list[AQMSPendingHour],
    ) -> PreparedBatchMeasurements:
        """
        Prepare validated AQMS records for ``pending_hours``, separating valid
        hours, missing-data hours, and invalid-measurement hours so a single
        corrupt hour never blocks healthy hours in the same batch.
        """
        result = PreparedBatchMeasurements()
        if not pending_hours:
            return result

        if conn.data_source == ConnectionDataSource.SHIRAZ_SARV:
            return cls._prepare_shiraz_sarv_batch(conn, pending_hours)

        hours_map = cls._fetch_internal_hourly_rows(
            conn, [ph.measurement_hour for ph in pending_hours]
        )

        for ph in pending_hours:
            hour_key = normalize_hour_bucket(ph.measurement_hour)
            raw_values = hours_map.get(hour_key)
            if raw_values is None:
                result.missing_data_hours.append(ph)
                continue

            record, err = cls.build_record_payload(
                bucket_start=hour_key,
                enabled_pollutants=list(conn.enabled_pollutants),
                raw_values=raw_values,
            )
            if err is not None:
                result.invalid_hours.append((ph, err))
            elif record is None:
                result.missing_data_hours.append(ph)
            else:
                result.valid_records.append((ph, record["Date"], record))

        return result

    @classmethod
    def _prepare_shiraz_sarv_batch(
        cls,
        conn: AQMSDeviceConnection,
        pending_hours: list[AQMSPendingHour],
    ) -> PreparedBatchMeasurements:
        result = PreparedBatchMeasurements()
        now_closed = normalize_hour_bucket(timezone.now()) - timedelta(hours=1)

        for ph in pending_hours:
            hour_key = normalize_hour_bucket(ph.measurement_hour)

            # Reuse snapshotted SARV payload if previously fetched during an AQMS outage
            if isinstance(ph.cached_payload, dict) and ph.cached_payload.get("Date"):
                date_str = str(ph.cached_payload["Date"])
                result.valid_records.append((ph, date_str, dict(ph.cached_payload)))
                continue

            # SARV only exposes the latest closed hour; skip re-fetching older uncached hours
            if hour_key < now_closed - timedelta(hours=1):
                result.missing_data_hours.append(ph)
                continue

            raw_values = ShirazSarvClient.fetch_hourly_reading(conn, hour_key)
            if raw_values is None:
                result.missing_data_hours.append(ph)
                continue

            record, err = cls.build_record_payload(
                bucket_start=hour_key,
                enabled_pollutants=list(conn.enabled_pollutants),
                raw_values=raw_values,
            )
            if err is not None:
                result.invalid_hours.append((ph, err))
            elif record is None:
                result.missing_data_hours.append(ph)
            else:
                # Persist snapshot so SARV measurement survives AQMS outages
                ph.cached_payload = record
                ph.save(update_fields=["cached_payload", "updated_at"])
                result.valid_records.append((ph, record["Date"], record))

        return result
