"""
Side-by-side comparison service between internal Para devices and scraped
external AQMS station measurements (12h NowCast & 24h).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from django.utils import timezone

from para_backend.apps.aqi.AQICalculator import AQICalculator
from para_backend.apps.device.models import (
    AirNowCast,
    AirRolling24h,
    DataStatus,
    Granularity,
    LatestData,
)
from para_backend.apps.device.utils import ensure_aware_datetime
from ...models import (
    AQMSLatestMeasurement,
    AQMSMeasurementGranularity,
    AQMSStation,
    Measurement12h,
    Measurement24h,
)

_POLLUTANT_AQI_KEYS = (
    "pm10_aqi",
    "pm25_aqi",
    "so2_aqi",
    "no2_aqi",
    "o3_aqi",
    "co_aqi",
    "aqi",
)


def _compute_deltas(
    internal_aqi: dict[str, Any] | None,
    aqms_aqi: dict[str, Any] | None,
) -> dict[str, float | None]:
    deltas: dict[str, float | None] = {}
    for key in _POLLUTANT_AQI_KEYS:
        left = internal_aqi.get(key) if internal_aqi else None
        right = aqms_aqi.get(key) if aqms_aqi else None
        if left is not None and right is not None:
            deltas[f"{key}_diff"] = round(float(left) - float(right), 2)
        else:
            deltas[f"{key}_diff"] = None
    return deltas


def _internal_latest_granularity(aqms_granularity: int) -> int:
    if int(aqms_granularity) == int(AQMSMeasurementGranularity.TWELVE_HOURS):
        return int(Granularity.TWELVE_HOURS)
    if int(aqms_granularity) == int(AQMSMeasurementGranularity.TWENTY_FOUR_HOURS):
        return int(Granularity.TWENTY_FOUR_HOURS)
    raise ValueError(f"Unsupported AQMS granularity: {aqms_granularity!r}")


class AQMSComparisonService:
    """
    Efficiently compares internal ``device.Device`` AQI measurements against
    scraped ``AQMSStation`` AQI measurements without mixing the two data sources.
    """

    @classmethod
    def compare_latest(
        cls,
        *,
        granularity: int = AQMSMeasurementGranularity.TWELVE_HOURS,
        state_name: str | None = None,
        only_linked: bool = True,
        company_owned_only: bool = False,
        aqi_standard: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Compare latest internal ``LatestData`` against ``AQMSLatestMeasurement``
        across all matching stations in 3 small O(N) queries (zero hypertable scans).
        """
        gran_int = int(granularity)
        internal_gran = _internal_latest_granularity(gran_int)

        stations_qs = AQMSStation.objects.select_related("linked_device").order_by(
            "state_name", "station_name"
        )
        if only_linked:
            stations_qs = stations_qs.filter(linked_device__isnull=False)
        if company_owned_only:
            stations_qs = stations_qs.filter(is_company_owned=True)
        if state_name:
            stations_qs = stations_qs.filter(state_name__icontains=state_name.strip())

        stations = list(stations_qs)
        if not stations:
            return []

        station_ids = [s.pk for s in stations]
        device_ids = [s.linked_device_id for s in stations if s.linked_device_id is not None]

        aqms_latest_map = {
            row.station_id: row
            for row in AQMSLatestMeasurement.objects.filter(
                station_id__in=station_ids,
                granularity=gran_int,
            )
        }

        internal_latest_map = {
            row.device_id: row
            for row in LatestData.objects.filter(
                device_id__in=device_ids,
                sub_device__isnull=True,
                status=DataStatus.PRODUCTION,
                granularity=internal_gran,
            )
        }

        comparisons: list[dict[str, Any]] = []
        for station in stations:
            aqms_row = aqms_latest_map.get(station.pk)
            internal_row = (
                internal_latest_map.get(station.linked_device_id)
                if station.linked_device_id is not None
                else None
            )

            aqms_payload = None
            aqms_time = None
            if aqms_row is not None:
                aqms_time = timezone.localtime(aqms_row.measured_at)
                aqms_payload = {
                    "measured_at": aqms_time,
                    "scraped_at": timezone.localtime(aqms_row.scraped_at),
                    "pm10_aqi": aqms_row.pm10_aqi,
                    "pm25_aqi": aqms_row.pm25_aqi,
                    "so2_aqi": aqms_row.so2_aqi,
                    "no2_aqi": aqms_row.no2_aqi,
                    "o3_aqi": aqms_row.o3_aqi,
                    "co_aqi": aqms_row.co_aqi,
                    "aqi": aqms_row.aqi,
                    "pollutant": aqms_row.pollutant,
                }

            internal_payload = None
            internal_time = None
            if internal_row is not None and isinstance(internal_row.data, dict):
                calc = AQICalculator.calculate_all(
                    internal_row.data, standard=aqi_standard
                )
                # Internal hourly/12h/24h LatestData stores bucket start; add +1h to match
                # AQMS end-of-hour reporting timestamp.
                internal_time = (
                    timezone.localtime(internal_row.created_datetime) + timedelta(hours=1)
                    if internal_row.created_datetime is not None
                    else None
                )
                internal_payload = {
                    "measured_at": internal_time,
                    "pm10_aqi": calc.get("pm10_aqi"),
                    "pm25_aqi": calc.get("pm25_aqi"),
                    "so2_aqi": calc.get("so2_aqi"),
                    "no2_aqi": calc.get("no2_aqi"),
                    "o3_aqi": calc.get("o3_aqi"),
                    "co_aqi": calc.get("co_aqi"),
                    "aqi": calc.get("aqi"),
                    "pollutant": calc.get("main_pollutant") or "",
                }

            timestamp_diff_minutes = None
            if internal_time is not None and aqms_time is not None:
                timestamp_diff_minutes = round(
                    (internal_time - aqms_time).total_seconds() / 60.0, 1
                )

            device = station.linked_device
            comparisons.append(
                {
                    "granularity": gran_int,
                    "aqms_station": {
                        "id": station.pk,
                        "station_name": station.station_name,
                        "state_name": station.state_name,
                        "station_name_en": station.station_name_en,
                        "state_name_en": station.state_name_en,
                        "is_company_owned": station.is_company_owned,
                    },
                    "internal_device": (
                        {
                            "id": device.pk,
                            "device_type": device.device_type,
                            "device_id": device.device_id,
                            "station_name": device.station_name,
                            "city": device.city,
                            "province": device.province,
                        }
                        if device is not None
                        else None
                    ),
                    "internal_measurement": internal_payload,
                    "aqms_measurement": aqms_payload,
                    "differences": _compute_deltas(internal_payload, aqms_payload),
                    "timestamp_diff_minutes": timestamp_diff_minutes,
                }
            )

        return comparisons

    @classmethod
    def compare_history(
        cls,
        station: AQMSStation,
        *,
        granularity: int = AQMSMeasurementGranularity.TWELVE_HOURS,
        start_dt: datetime,
        end_dt: datetime,
        aqi_standard: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Return time-aligned historical series comparing scraped AQMS measurements
        (``device_aqms12`` / ``device_aqms24``) against the linked internal device's
        ``AirNowCast`` (``device_air12``) or ``AirRolling24h`` (``device_air24``).
        """
        gran_int = int(granularity)
        start_aware = ensure_aware_datetime(start_dt)
        end_aware = ensure_aware_datetime(end_dt)

        aqms_model = (
            Measurement12h
            if gran_int == int(AQMSMeasurementGranularity.TWELVE_HOURS)
            else Measurement24h
        )
        aqms_rows = aqms_model.objects.filter(
            station_id=station.pk,
            created_datetime__gte=start_aware,
            created_datetime__lte=end_aware,
        ).order_by("created_datetime")

        aqms_by_ts: dict[datetime, dict[str, Any]] = {}
        for row in aqms_rows:
            ts = timezone.localtime(ensure_aware_datetime(row.created_datetime))
            aqms_by_ts[ts] = {
                "pm10_aqi": row.pm10_aqi,
                "pm25_aqi": row.pm25_aqi,
                "so2_aqi": row.so2_aqi,
                "no2_aqi": row.no2_aqi,
                "o3_aqi": row.o3_aqi,
                "co_aqi": row.co_aqi,
                "aqi": row.aqi,
                "pollutant": row.pollutant or "",
            }

        internal_by_ts: dict[datetime, dict[str, Any]] = {}
        if station.linked_device_id is not None and station.linked_device is not None:
            dev = station.linked_device
            internal_model = (
                AirNowCast
                if gran_int == int(AQMSMeasurementGranularity.TWELVE_HOURS)
                else AirRolling24h
            )
            # Internal bucket starts are shifted +1h to match AQMS end-of-hour labels
            internal_rows = internal_model.objects.filter(
                device_type=dev.device_type,
                device_id=dev.device_id,
                created_datetime__gte=start_aware - timedelta(hours=1),
                created_datetime__lte=end_aware - timedelta(hours=1),
            ).order_by("created_datetime")

            for row in internal_rows:
                aligned_ts = timezone.localtime(
                    ensure_aware_datetime(row.created_datetime) + timedelta(hours=1)
                )
                calc = AQICalculator.calculate_all(row, standard=aqi_standard)
                internal_by_ts[aligned_ts] = {
                    "pm10_aqi": calc.get("pm10_aqi"),
                    "pm25_aqi": calc.get("pm25_aqi"),
                    "so2_aqi": calc.get("so2_aqi"),
                    "no2_aqi": calc.get("no2_aqi"),
                    "o3_aqi": calc.get("o3_aqi"),
                    "co_aqi": calc.get("co_aqi"),
                    "aqi": calc.get("aqi"),
                    "pollutant": calc.get("main_pollutant") or "",
                }

        all_timestamps = sorted(set(aqms_by_ts.keys()) | set(internal_by_ts.keys()))
        points: list[dict[str, Any]] = []
        for ts in all_timestamps:
            internal_item = internal_by_ts.get(ts)
            aqms_item = aqms_by_ts.get(ts)
            points.append(
                {
                    "timestamp": ts,
                    "internal": internal_item,
                    "aqms": aqms_item,
                    "differences": _compute_deltas(internal_item, aqms_item),
                }
            )
        return points
