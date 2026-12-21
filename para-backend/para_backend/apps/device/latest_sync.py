from collections import defaultdict
from datetime import datetime, timedelta
import logging
from typing import Iterable

from django.db import connection
from django.utils import timezone

from para_backend.apps.aqi.nowcast import (
    GAS_24H_WINDOW_HOURS,
    PM_NOWCAST_WINDOW_HOURS,
    compute_air_nowcast_payload,
)
from .models import DataStatus, DeviceStatus, DeviceType, Granularity
from .registry import DeviceSpec, get_device_spec
from .services import LatestDataService

logger = logging.getLogger(__name__)

AIR_AGGREGATE_DEVICE_TYPES = (
    DeviceType.SAPA.value,
    DeviceType.SATA.value,
    DeviceType.OSPM.value,
    DeviceType.ESPS.value,
)
SOUND_AGGREGATE_DEVICE_TYPES = (DeviceType.OSPL.value,)
ALL_AGGREGATE_DEVICE_TYPES = AIR_AGGREGATE_DEVICE_TYPES + SOUND_AGGREGATE_DEVICE_TYPES

_THIRTY_MIN_SYNC_CONFIG = {
    DeviceType.OSPL.value: (
        "thirty_min_ospl",
        (
            "leq",
            "leq_min",
            "leq_max",
            "pressure",
            "humidity",
            "temperature",
            "temperature_min",
            "temperature_max",
        ),
    ),
}

_SOUND_PERIOD_CONFIG = {
    Granularity.DAYTIME: ("daytime_leq_cagg", "2 hours"),
    Granularity.NIGHTTIME: ("nighttime_leq_cagg", "15 hours"),
}

_HOURLY_SYNC_CONFIG = {
    DeviceType.SAPA.value: (
        "hourly_sapa",
        (
            "pm10",
            "pm10_min",
            "pm10_max",
            "pm25",
            "pm25_min",
            "pm25_max",
            "so2",
            "so2_min",
            "so2_max",
            "no2",
            "no2_min",
            "no2_max",
            "co",
            "co_min",
            "co_max",
            "o3",
            "o3_min",
            "o3_max",
            "temperature",
            "temperature_min",
            "temperature_max",
            "humidity",
        ),
    ),
    DeviceType.SATA.value: (
        "hourly_sata",
        (
            "pm10",
            "pm10_min",
            "pm10_max",
            "pm25",
            "pm25_min",
            "pm25_max",
            "so2",
            "so2_min",
            "so2_max",
            "no2",
            "no2_min",
            "no2_max",
            "co",
            "co_min",
            "co_max",
            "o3",
            "o3_min",
            "o3_max",
            "temperature",
            "temperature_min",
            "temperature_max",
            "humidity",
            "pressure",
            "wind_speed",
            "wind_direction",
            "spl",
            "tvoc",
        ),
    ),
    DeviceType.OSPM.value: (
        "hourly_ospm",
        (
            "pm10",
            "pm10_min",
            "pm10_max",
            "pm25",
            "pm25_min",
            "pm25_max",
            "temperature",
            "temperature_min",
            "temperature_max",
            "humidity",
        ),
    ),
    DeviceType.ESPS.value: (
        "hourly_esps",
        (
            "pm10",
            "pm10_min",
            "pm10_max",
            "pm25",
            "pm25_min",
            "pm25_max",
            "temperature",
            "temperature_min",
            "temperature_max",
            "humidity",
        ),
    ),
    DeviceType.OSPL.value: (
        "hourly_ospl",
        (
            "leq",
            "leq_min",
            "leq_max",
            "pressure",
            "humidity",
            "temperature",
            "temperature_min",
            "temperature_max",
        ),
    ),
}

_NOWCAST_SYNC_CONFIG = {
    DeviceType.SAPA.value: ("hourly_sapa", True, GAS_24H_WINDOW_HOURS),
    DeviceType.SATA.value: ("hourly_sata", True, GAS_24H_WINDOW_HOURS),
    DeviceType.OSPM.value: ("hourly_ospm", False, PM_NOWCAST_WINDOW_HOURS),
    DeviceType.ESPS.value: ("hourly_esps", False, PM_NOWCAST_WINDOW_HOURS),
}

_ROLLING_24H_SYNC_CONFIG = {
    DeviceType.SAPA.value: ("hourly_sapa", True),
    DeviceType.SATA.value: ("hourly_sata", True),
    DeviceType.OSPM.value: ("hourly_ospm", False),
    DeviceType.ESPS.value: ("hourly_esps", False),
}

_DAILY_PARTICLE_CAGGS = {
    DeviceType.OSPM.value: "daily_ospm",
    DeviceType.ESPS.value: "daily_esps",
}

_DAILY_GAS_HOURLY_SOURCES = {
    DeviceType.SAPA.value: "hourly_sapa",
    DeviceType.SATA.value: "hourly_sata",
}

_DAILY_TEMP_CAGGS = {
    DeviceType.OSPM.value: "daily_ospm_temp",
    DeviceType.SAPA.value: "daily_sapa_temp",
    DeviceType.ESPS.value: "daily_esps_temp",
    DeviceType.SATA.value: "daily_sata_temp",
}

_AIR_ROLLING_TABLES = frozenset({"device_air12", "device_air24"})
_AIR_ROLLING_UPSERT_BATCH_SIZE = 1000


def _bulk_upsert_air_rolling_table(table_name: str, rows: list[tuple]) -> int:
    """
    Bulk upsert hourly EPA rolling rows into ``device_air12`` or ``device_air24``
    in 1,000-row chunks. Each row is:
    ``(created_datetime, device_type, device_id, pm10, pm25, so2_24h, so2_1h, no2, co, o3_8h, o3_1h)``.
    """
    if table_name not in _AIR_ROLLING_TABLES:
        raise ValueError(f"Unsupported air rolling hypertable: {table_name!r}")
    if not rows:
        return 0

    with connection.cursor() as cursor:
        for offset in range(0, len(rows), _AIR_ROLLING_UPSERT_BATCH_SIZE):
            batch = rows[offset : offset + _AIR_ROLLING_UPSERT_BATCH_SIZE]
            placeholders = ", ".join(
                "(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)" for _ in batch
            )
            params = []
            for row in batch:
                params.extend(row)
            cursor.execute(
                f"""
                INSERT INTO {table_name} (
                    created_datetime, device_type, device_id,
                    pm10, pm25, so2_24h, so2_1h, no2, co, o3_8h, o3_1h
                )
                VALUES {placeholders}
                ON CONFLICT (created_datetime, device_type, device_id)
                DO UPDATE SET
                    pm10 = EXCLUDED.pm10,
                    pm25 = EXCLUDED.pm25,
                    so2_24h = EXCLUDED.so2_24h,
                    so2_1h = EXCLUDED.so2_1h,
                    no2 = EXCLUDED.no2,
                    co = EXCLUDED.co,
                    o3_8h = EXCLUDED.o3_8h,
                    o3_1h = EXCLUDED.o3_1h;
                """,
                params,
            )
    return len(rows)


def _air_rolling_row_tuple(
    created_dt: datetime, device_type: str, device_id: int, payload: dict
) -> tuple:
    return (
        created_dt,
        device_type,
        device_id,
        payload.get("pm10"),
        payload.get("pm25"),
        payload.get("so2_24h"),
        payload.get("so2_1h"),
        payload.get("no2"),
        payload.get("co"),
        payload.get("o3_8h"),
        payload.get("o3_1h"),
    )


def _resolve_air_hour_range(
    *,
    anchor_hour: datetime | None,
    start_hour: datetime | None,
    end_hour: datetime | None,
    lookback_hours: int,
    now: datetime | None,
) -> tuple[datetime, datetime] | None:
    latest_closed = default_nowcast_anchor_hour(now)
    if start_hour is not None or end_hour is not None:
        resolved_end = (
            timezone.localtime(end_hour).replace(minute=0, second=0, microsecond=0)
            if end_hour is not None
            else latest_closed
        )
        resolved_start = (
            timezone.localtime(start_hour).replace(minute=0, second=0, microsecond=0)
            if start_hour is not None
            else resolved_end
        )
    elif anchor_hour is not None:
        anchored = timezone.localtime(anchor_hour).replace(
            minute=0, second=0, microsecond=0
        )
        resolved_start = anchored
        resolved_end = anchored
    else:
        resolved_end = latest_closed
        resolved_start = resolved_end - timedelta(hours=max(lookback_hours - 1, 0))

    if resolved_start > resolved_end:
        return None
    return resolved_start, resolved_end


def _format_aggregate_payload(spec: DeviceSpec, device_id: int, values: dict) -> dict | None:
    """
    Build an aggregate payload preserving full unrounded float precision so
    downstream EPA AQI calculations truncate exact concentrations without
    pre-rounding across breakpoint boundaries.
    """
    formatted = {"device_id": device_id}
    has_any_value = False
    for field_name, raw_val in values.items():
        if raw_val is None:
            formatted[field_name] = None
            continue
        has_any_value = True
        formatted[field_name] = float(raw_val)
    return formatted if has_any_value else None


def default_nowcast_anchor_hour(now: datetime | None = None) -> datetime:
    """Return the most recently completed hourly bucket start in Asia/Tehran."""
    local_now = timezone.localtime(now or timezone.now())
    return local_now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)


def current_thirty_min_start(now: datetime | None = None) -> datetime:
    """Return the start of the currently in-progress 30-minute bucket in Asia/Tehran."""
    local_now = timezone.localtime(now or timezone.now())
    minute = 0 if local_now.minute < 30 else 30
    return local_now.replace(minute=minute, second=0, microsecond=0)


def current_aqi_day_start(now: datetime | None = None) -> datetime:
    """
    Return the start of the currently in-progress 10:00->10:00 Asia/Tehran AQI day
    (which represents the 11 AM -> next day 11 AM AQI reporting window).
    """
    local_now = timezone.localtime(now or timezone.now())
    today_10 = local_now.replace(hour=10, minute=0, second=0, microsecond=0)
    if local_now < today_10:
        return today_10 - timedelta(days=1)
    return today_10


def current_sound_day_start(now: datetime | None = None) -> datetime:
    """
    Return the start of the currently in-progress 22:00->22:00 Asia/Tehran acoustic
    day (matches daytime_leq_cagg's 22:00 origin; daytime closes at 22:00).
    """
    local_now = timezone.localtime(now or timezone.now())
    today_22 = local_now.replace(hour=22, minute=0, second=0, microsecond=0)
    if local_now < today_22:
        return today_22 - timedelta(days=1)
    return today_22


def current_sound_night_start(now: datetime | None = None) -> datetime:
    """
    Return the start of the currently in-progress 07:00->07:00 Asia/Tehran nighttime
    bucket (matches nighttime_leq_cagg's 07:00 origin; nighttime closes at 07:00).
    """
    local_now = timezone.localtime(now or timezone.now())
    today_07 = local_now.replace(hour=7, minute=0, second=0, microsecond=0)
    if local_now < today_07:
        return today_07 - timedelta(days=1)
    return today_07


class LatestAggregateSyncService:
    """
    Optimized bulk synchronization of ``LatestData`` aggregate rows for:
    - ``Granularity.THIRTY_MINUTE (30)``: 30-min online sound index (OSPL)
    - ``Granularity.HOURLY (1)``: Air (SAPA, SATA, OSPM, ESPS) + Sound (OSPL)
    - ``Granularity.TWELVE_HOURS (12)``: EPA NowCast for all Air devices
    - ``Granularity.TWENTY_FOUR_HOURS (24)``: EPA Rolling 24-hour averages for all Air devices
    - ``Granularity.DAYTIME (7)``: Sound daytime LEQ 07:00->22:00 (OSPL)
    - ``Granularity.NIGHTTIME (22)``: Sound nighttime LEQ 22:00->07:00 (OSPL)
    - ``Granularity.DAILY (2)``: EPA Daily concentrations (Air) + Daily Ldn (OSPL)
    - ``Granularity.DAILY_TEMPERATURE (20)``: Calendar-day temp min/max & humidity (Air)

    Each sync executes one chunk-excluded SQL query per device type and a single
    batched PostgreSQL ``ON CONFLICT DO UPDATE`` upsert across all stations.
    """

    @classmethod
    def sync_thirty_min_latest(
        cls,
        *,
        device_types: Iterable[str] | None = None,
        lookback_hours: int = 48,
        now: datetime | None = None,
    ) -> int:
        ref_now = timezone.localtime(now or timezone.now())
        open_bucket = current_thirty_min_start(ref_now)
        cutoff = open_bucket - timedelta(hours=lookback_hours)
        target_types = (
            tuple(device_types)
            if device_types is not None
            else tuple(_THIRTY_MIN_SYNC_CONFIG.keys())
        )

        entries = []
        with connection.cursor() as cursor:
            for code in target_types:
                cfg = _THIRTY_MIN_SYNC_CONFIG.get(code)
                if cfg is None:
                    continue
                thirty_min_view, cols = cfg
                spec = get_device_spec(code)
                col_sql = ", ".join(f"t.{c}" for c in cols)
                cursor.execute(
                    f"""
                    SELECT DISTINCT ON (t.device_id)
                        d.id AS device_pk,
                        t.device_id,
                        t.bucket AS created_datetime,
                        {col_sql}
                    FROM {thirty_min_view} t
                    JOIN device d
                      ON d.device_id = t.device_id
                     AND d.device_type = %s
                     AND d.status = %s
                    WHERE t.bucket >= %s
                      AND t.bucket < %s
                      AND (
                          t.leq IS NOT NULL
                          OR t.pressure IS NOT NULL
                          OR t.humidity IS NOT NULL
                          OR t.temperature IS NOT NULL
                      )
                    ORDER BY t.device_id, t.bucket DESC;
                    """,
                    [code, int(DeviceStatus.PRODUCTION), cutoff, open_bucket],
                )
                for row in cursor.fetchall():
                    device_pk, device_id, created_dt = row[0], row[1], row[2]
                    values = {
                        col_name: row[idx]
                        for idx, col_name in enumerate(cols, start=3)
                    }
                    payload = _format_aggregate_payload(spec, device_id, values)
                    if payload is not None:
                        entries.append((device_pk, created_dt, payload))

        return LatestDataService.bulk_upsert_main_devices(
            Granularity.THIRTY_MINUTE,
            DataStatus.PRODUCTION,
            entries,
            allow_equal=True,
        )

    @classmethod
    def sync_air_nowcast(
        cls,
        *,
        anchor_hour: datetime | None = None,
        start_hour: datetime | None = None,
        end_hour: datetime | None = None,
        lookback_hours: int = 2,
        device_types: Iterable[str] | None = None,
        now: datetime | None = None,
    ) -> int:
        """
        Compute EPA 12-hour NowCast concentrations across air devices over
        ``[start_hour, end_hour]`` (or ``anchor_hour``, or the last ``lookback_hours``
        completed hours), bulk-upsert all rows into ``device_air12``, and update
        ``LatestData(Granularity.TWELVE_HOURS)`` with the newest row per station.
        """
        hour_range = _resolve_air_hour_range(
            anchor_hour=anchor_hour,
            start_hour=start_hour,
            end_hour=end_hour,
            lookback_hours=lookback_hours,
            now=now,
        )
        if hour_range is None:
            return 0
        range_start, range_end = hour_range
        target_types = (
            tuple(device_types)
            if device_types is not None
            else AIR_AGGREGATE_DEVICE_TYPES
        )

        hypertable_rows: list[tuple] = []
        latest_by_device: dict[int, tuple[datetime, dict]] = {}

        with connection.cursor() as cursor:
            for code in target_types:
                cfg = _NOWCAST_SYNC_CONFIG.get(code)
                if cfg is None:
                    continue
                hourly_view, include_gases, window_lookback = cfg
                spec = get_device_spec(code)
                input_start = range_start - timedelta(hours=window_lookback)

                cols = (
                    ("pm10", "pm25", "co", "no2", "so2", "o3")
                    if include_gases
                    else ("pm10", "pm25")
                )
                col_sql = ", ".join(f"h.{c}" for c in cols)
                cursor.execute(
                    f"""
                    SELECT
                        d.id AS device_pk,
                        h.device_id,
                        h.hour,
                        {col_sql}
                    FROM {hourly_view} h
                    JOIN device d
                      ON d.device_id = h.device_id
                     AND d.device_type = %s
                     AND d.status = %s
                    WHERE h.hour > %s
                      AND h.hour <= %s
                    ORDER BY d.id, h.hour ASC;
                    """,
                    [code, int(DeviceStatus.PRODUCTION), input_start, range_end],
                )

                grouped: dict[tuple[int, int], dict[datetime, dict]] = defaultdict(dict)
                for row in cursor.fetchall():
                    device_pk, device_id, hour_dt = row[0], row[1], row[2]
                    row_dict = {"hour": hour_dt}
                    for idx, col_name in enumerate(cols, start=3):
                        row_dict[col_name] = row[idx]
                    grouped[(device_pk, device_id)][hour_dt] = row_dict

                for (device_pk, device_id), hour_map in grouped.items():
                    min_h = min(hour_map)
                    max_h = max(hour_map)
                    eval_start = max(range_start, min_h)
                    eval_end = min(
                        range_end, max_h + timedelta(hours=min(window_lookback - 1, 6))
                    )
                    cur = eval_start
                    while cur <= eval_end:
                        window_rows = []
                        for lag in range(window_lookback):
                            row_at_lag = hour_map.get(cur - timedelta(hours=lag))
                            if row_at_lag is not None:
                                window_rows.append(row_at_lag)
                        if window_rows:
                            payload = compute_air_nowcast_payload(
                                device_id=device_id,
                                hourly_rows=window_rows,
                                anchor_hour=cur,
                                include_gases=include_gases,
                            )
                            if payload is not None:
                                hypertable_rows.append(
                                    _air_rolling_row_tuple(cur, code, device_id, payload)
                                )
                                latest_by_device[device_pk] = (cur, payload)
                        cur += timedelta(hours=1)

        written = _bulk_upsert_air_rolling_table("device_air12", hypertable_rows)
        if latest_by_device:
            LatestDataService.bulk_upsert_main_devices(
                Granularity.TWELVE_HOURS,
                DataStatus.PRODUCTION,
                [(pk, dt, pl) for pk, (dt, pl) in latest_by_device.items()],
                allow_equal=True,
            )
        return written

    @classmethod
    def sync_air_rolling_24h(
        cls,
        *,
        anchor_hour: datetime | None = None,
        start_hour: datetime | None = None,
        end_hour: datetime | None = None,
        lookback_hours: int = 2,
        device_types: Iterable[str] | None = None,
        now: datetime | None = None,
    ) -> int:
        """
        Compute EPA 24-hour rolling concentrations across air devices over
        ``[start_hour, end_hour]`` (or ``anchor_hour``, or the last ``lookback_hours``
        completed hours), bulk-upsert all rows into ``device_air24``, and update
        ``LatestData(Granularity.TWENTY_FOUR_HOURS)`` with the newest row per station.
        """
        hour_range = _resolve_air_hour_range(
            anchor_hour=anchor_hour,
            start_hour=start_hour,
            end_hour=end_hour,
            lookback_hours=lookback_hours,
            now=now,
        )
        if hour_range is None:
            return 0
        range_start, range_end = hour_range
        target_types = (
            tuple(device_types)
            if device_types is not None
            else AIR_AGGREGATE_DEVICE_TYPES
        )

        hypertable_rows: list[tuple] = []
        latest_by_device: dict[int, tuple[datetime, dict]] = {}

        with connection.cursor() as cursor:
            for code in target_types:
                cfg = _ROLLING_24H_SYNC_CONFIG.get(code)
                if cfg is None:
                    continue
                hourly_view, include_gases = cfg
                if include_gases:
                    fetched = cls._fetch_rolling_24h_gas_rows(
                        cursor,
                        code,
                        hourly_view,
                        range_start - timedelta(hours=30),
                        range_start,
                        range_end,
                    )
                else:
                    fetched = cls._fetch_rolling_24h_particle_rows(
                        cursor,
                        code,
                        hourly_view,
                        range_start - timedelta(hours=23),
                        range_start,
                        range_end,
                    )
                for device_pk, device_id, created_dt, payload in fetched:
                    hypertable_rows.append(
                        _air_rolling_row_tuple(created_dt, code, device_id, payload)
                    )
                    latest_by_device[device_pk] = (created_dt, payload)

        written = _bulk_upsert_air_rolling_table("device_air24", hypertable_rows)
        if latest_by_device:
            LatestDataService.bulk_upsert_main_devices(
                Granularity.TWENTY_FOUR_HOURS,
                DataStatus.PRODUCTION,
                [(pk, dt, pl) for pk, (dt, pl) in latest_by_device.items()],
                allow_equal=True,
            )
        return written

    @classmethod
    def backfill_air_rolling_range(
        cls,
        device_code: str,
        start: datetime,
        end: datetime,
        *,
        now: datetime | None = None,
    ) -> dict:
        """
        Recompute and upsert every ``device_air12`` and ``device_air24`` hour affected
        by a historical batch covering ``[start, end]`` (extended by +23h for rolling
        tail effects, capped at the most recently completed hour).
        """
        spec = get_device_spec(device_code)
        if spec.code not in AIR_AGGREGATE_DEVICE_TYPES:
            return {"air12": 0, "air24": 0}

        ref_now = timezone.localtime(now or timezone.now())
        latest_closed = default_nowcast_anchor_hour(ref_now)
        start_hour = timezone.localtime(start).replace(minute=0, second=0, microsecond=0)
        end_hour = min(
            timezone.localtime(end).replace(minute=0, second=0, microsecond=0)
            + timedelta(hours=23),
            latest_closed,
        )
        if start_hour > end_hour:
            return {"air12": 0, "air24": 0}

        air12 = cls.sync_air_nowcast(
            start_hour=start_hour,
            end_hour=end_hour,
            device_types=(spec.code,),
            now=ref_now,
        )
        air24 = cls.sync_air_rolling_24h(
            start_hour=start_hour,
            end_hour=end_hour,
            device_types=(spec.code,),
            now=ref_now,
        )
        return {"air12": air12, "air24": air24}

    @classmethod
    def sync_hourly_latest(
        cls,
        *,
        device_types: Iterable[str] | None = None,
        lookback_hours: int = 48,
        now: datetime | None = None,
    ) -> int:
        ref_now = timezone.localtime(now or timezone.now())
        open_hour = ref_now.replace(minute=0, second=0, microsecond=0)
        cutoff = open_hour - timedelta(hours=lookback_hours)
        target_types = (
            tuple(device_types)
            if device_types is not None
            else ALL_AGGREGATE_DEVICE_TYPES
        )

        entries = []
        with connection.cursor() as cursor:
            for code in target_types:
                cfg = _HOURLY_SYNC_CONFIG.get(code)
                if cfg is None:
                    continue
                hourly_view, cols = cfg
                spec = get_device_spec(code)
                col_sql = ", ".join(f"h.{c}" for c in cols)
                cursor.execute(
                    f"""
                    SELECT DISTINCT ON (h.device_id)
                        d.id AS device_pk,
                        h.device_id,
                        h.hour AS created_datetime,
                        {col_sql}
                    FROM {hourly_view} h
                    JOIN device d
                      ON d.device_id = h.device_id
                     AND d.device_type = %s
                     AND d.status = %s
                    WHERE h.hour >= %s
                      AND h.hour < %s
                    ORDER BY h.device_id, h.hour DESC;
                    """,
                    [code, int(DeviceStatus.PRODUCTION), cutoff, open_hour],
                )
                for row in cursor.fetchall():
                    device_pk, device_id, created_dt = row[0], row[1], row[2]
                    values = {
                        col_name: row[idx]
                        for idx, col_name in enumerate(cols, start=3)
                    }
                    payload = _format_aggregate_payload(spec, device_id, values)
                    if payload is not None:
                        entries.append((device_pk, created_dt, payload))

        return LatestDataService.bulk_upsert_main_devices(
            Granularity.HOURLY,
            DataStatus.PRODUCTION,
            entries,
            allow_equal=True,
        )

    @classmethod
    def _sync_sound_period_latest(
        cls,
        granularity: Granularity,
        *,
        open_window: datetime,
        lookback_days: int = 7,
    ) -> int:
        cagg_view, label_shift = _SOUND_PERIOD_CONFIG[granularity]
        cutoff = open_window - timedelta(days=lookback_days)
        spec = get_device_spec(DeviceType.OSPL.value)
        cols = (
            "leq",
            "leq_min",
            "leq_max",
            "humidity",
            "pressure",
            "temperature_min",
            "temperature_max",
        )

        entries = []
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT DISTINCT ON (c.device_id)
                    dev.id AS device_pk,
                    c.device_id,
                    c.day + INTERVAL '{label_shift}' AS created_datetime,
                    c.leq,
                    c.leq_min,
                    c.leq_max,
                    c.humidity / NULLIF(c.humidity_count::double precision, 0) AS humidity,
                    c.pressure / NULLIF(c.pressure_count::double precision, 0) AS pressure,
                    c.temperature_min,
                    c.temperature_max
                FROM {cagg_view} c
                JOIN device dev
                  ON dev.device_id = c.device_id
                 AND dev.device_type = %s
                 AND dev.status = %s
                WHERE c.day >= %s
                  AND c.day < %s
                  AND c.leq IS NOT NULL
                ORDER BY c.device_id, c.day DESC;
                """,
                [DeviceType.OSPL.value, int(DeviceStatus.PRODUCTION), cutoff, open_window],
            )
            for row in cursor.fetchall():
                values = {col_name: row[idx] for idx, col_name in enumerate(cols, start=3)}
                payload = _format_aggregate_payload(spec, row[1], values)
                if payload is not None:
                    entries.append((row[0], row[2], payload))

        return LatestDataService.bulk_upsert_main_devices(
            granularity,
            DataStatus.PRODUCTION,
            entries,
            allow_equal=True,
        )

    @classmethod
    def sync_sound_daytime_latest(
        cls,
        *,
        lookback_days: int = 7,
        now: datetime | None = None,
    ) -> int:
        """
        Sync LatestData for Granularity.DAYTIME (7) from daytime_leq_cagg (07:00->22:00).
        Only completed daytime windows (closed at 22:00 Asia/Tehran) are published.
        """
        ref_now = timezone.localtime(now or timezone.now())
        return cls._sync_sound_period_latest(
            Granularity.DAYTIME,
            open_window=current_sound_day_start(ref_now),
            lookback_days=lookback_days,
        )

    @classmethod
    def sync_sound_nighttime_latest(
        cls,
        *,
        lookback_days: int = 7,
        now: datetime | None = None,
    ) -> int:
        """
        Sync LatestData for Granularity.NIGHTTIME (22) from nighttime_leq_cagg (22:00->07:00).
        Only completed nighttime windows (closed at 07:00 Asia/Tehran) are published.
        """
        ref_now = timezone.localtime(now or timezone.now())
        return cls._sync_sound_period_latest(
            Granularity.NIGHTTIME,
            open_window=current_sound_night_start(ref_now),
            lookback_days=lookback_days,
        )

    @classmethod
    def sync_daily_latest(
        cls,
        *,
        device_types: Iterable[str] | None = None,
        lookback_days: int = 7,
        now: datetime | None = None,
    ) -> int:
        ref_now = timezone.localtime(now or timezone.now())
        aqi_open_day = current_aqi_day_start(ref_now)
        day_cutoff = aqi_open_day - timedelta(days=lookback_days)
        # Include 7 extra hours before day_cutoff so rolling 8h windows at day_cutoff are complete.
        hourly_cutoff = day_cutoff - timedelta(hours=7)
        open_sound_day = current_sound_day_start(ref_now)
        open_sound_night = current_sound_night_start(ref_now)
        sound_cutoff = (ref_now - timedelta(days=lookback_days)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )

        target_types = (
            tuple(device_types)
            if device_types is not None
            else ALL_AGGREGATE_DEVICE_TYPES
        )

        entries = []
        with connection.cursor() as cursor:
            for code in target_types:
                if code in _DAILY_PARTICLE_CAGGS:
                    entries.extend(
                        cls._fetch_daily_particle_rows(
                            cursor,
                            code,
                            _DAILY_PARTICLE_CAGGS[code],
                            day_cutoff,
                            aqi_open_day,
                        )
                    )
                elif code in _DAILY_GAS_HOURLY_SOURCES:
                    entries.extend(
                        cls._fetch_daily_gas_rows(
                            cursor,
                            code,
                            _DAILY_GAS_HOURLY_SOURCES[code],
                            hourly_cutoff,
                            day_cutoff,
                            aqi_open_day,
                        )
                    )
                elif code == DeviceType.OSPL.value:
                    entries.extend(
                        cls._fetch_daily_sound_rows(
                            cursor, sound_cutoff, open_sound_day, open_sound_night
                        )
                    )

        return LatestDataService.bulk_upsert_main_devices(
            Granularity.DAILY,
            DataStatus.PRODUCTION,
            entries,
            allow_equal=True,
        )

    @classmethod
    def sync_daily_temperature_latest(
        cls,
        *,
        device_types: Iterable[str] | None = None,
        lookback_days: int = 7,
        now: datetime | None = None,
    ) -> int:
        ref_now = timezone.localtime(now or timezone.now())
        cutoff = (ref_now - timedelta(days=lookback_days)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        target_types = (
            tuple(device_types)
            if device_types is not None
            else AIR_AGGREGATE_DEVICE_TYPES
        )

        entries = []
        with connection.cursor() as cursor:
            for code in target_types:
                temp_view = _DAILY_TEMP_CAGGS.get(code)
                if temp_view is None:
                    continue
                spec = get_device_spec(code)
                cursor.execute(
                    f"""
                    SELECT DISTINCT ON (t.device_id)
                        d.id AS device_pk,
                        t.device_id,
                        t.day AS created_datetime,
                        t.temperature_min,
                        t.temperature_max,
                        t.humidity
                    FROM {temp_view} t
                    JOIN device d
                      ON d.device_id = t.device_id
                     AND d.device_type = %s
                     AND d.status = %s
                    WHERE t.day >= %s
                      AND (
                          t.temperature_min IS NOT NULL
                          OR t.temperature_max IS NOT NULL
                          OR t.humidity IS NOT NULL
                      )
                    ORDER BY t.device_id, t.day DESC;
                    """,
                    [code, int(DeviceStatus.PRODUCTION), cutoff],
                )
                for row in cursor.fetchall():
                    device_pk, device_id, created_dt = row[0], row[1], row[2]
                    payload = _format_aggregate_payload(
                        spec,
                        device_id,
                        {
                            "temperature_min": row[3],
                            "temperature_max": row[4],
                            "humidity": row[5],
                        },
                    )
                    if payload is not None:
                        entries.append((device_pk, created_dt, payload))

        return LatestDataService.bulk_upsert_main_devices(
            Granularity.DAILY_TEMPERATURE,
            DataStatus.PRODUCTION,
            entries,
            allow_equal=True,
        )

    @classmethod
    def sync_for_device_type(
        cls,
        device_code: str,
        *,
        now: datetime | None = None,
        include_air_rolling: bool = True,
    ) -> dict:
        """Refresh all applicable aggregate LatestData granularities for one device type."""
        spec = get_device_spec(device_code)
        code = spec.code
        summary = {
            "thirty_min": 0,
            "hourly": 0,
            "nowcast": 0,
            "rolling_24h": 0,
            "daytime": 0,
            "nighttime": 0,
            "daily": 0,
            "daily_temp": 0,
        }
        if code in _THIRTY_MIN_SYNC_CONFIG:
            summary["thirty_min"] = cls.sync_thirty_min_latest(
                device_types=(code,), now=now
            )
        if code in _HOURLY_SYNC_CONFIG:
            summary["hourly"] = cls.sync_hourly_latest(device_types=(code,), now=now)
        if include_air_rolling and code in _NOWCAST_SYNC_CONFIG:
            summary["nowcast"] = cls.sync_air_nowcast(
                anchor_hour=default_nowcast_anchor_hour(now),
                device_types=(code,),
            )
        if include_air_rolling and code in _ROLLING_24H_SYNC_CONFIG:
            summary["rolling_24h"] = cls.sync_air_rolling_24h(
                anchor_hour=default_nowcast_anchor_hour(now),
                device_types=(code,),
            )
        if code in SOUND_AGGREGATE_DEVICE_TYPES:
            summary["daytime"] = cls.sync_sound_daytime_latest(now=now)
            summary["nighttime"] = cls.sync_sound_nighttime_latest(now=now)
        if code in ALL_AGGREGATE_DEVICE_TYPES:
            summary["daily"] = cls.sync_daily_latest(device_types=(code,), now=now)
        if code in _DAILY_TEMP_CAGGS:
            summary["daily_temp"] = cls.sync_daily_temperature_latest(
                device_types=(code,), now=now
            )
        return summary

    @staticmethod
    def _fetch_rolling_24h_particle_rows(
        cursor,
        code: str,
        hourly_view: str,
        input_cutoff: datetime,
        range_start: datetime,
        range_end: datetime,
    ):
        spec = get_device_spec(code)
        cursor.execute(
            f"""
            WITH recent_hourly AS (
                SELECT
                    d.id AS device_pk,
                    h.device_id,
                    h.hour,
                    h.pm10,
                    h.pm25
                FROM {hourly_view} h
                JOIN device d
                  ON d.device_id = h.device_id
                 AND d.device_type = %s
                 AND d.status = %s
                WHERE h.hour >= %s
                  AND h.hour <= %s
            ),
            active_devices AS (
                SELECT
                    device_pk,
                    device_id,
                    min(hour) AS first_hour,
                    max(hour) AS last_hour
                FROM recent_hourly
                GROUP BY device_pk, device_id
            ),
            hour_spine AS (
                SELECT
                    a.device_pk,
                    a.device_id,
                    gs AS hour
                FROM active_devices a
                CROSS JOIN LATERAL generate_series(
                    a.first_hour,
                    LEAST(%s::timestamptz, a.last_hour + INTERVAL '6 hours'),
                    INTERVAL '1 hour'
                ) AS gs
            ),
            padded_hourly AS (
                SELECT
                    s.device_pk,
                    s.device_id,
                    s.hour,
                    r.pm10,
                    r.pm25
                FROM hour_spine s
                LEFT JOIN recent_hourly r
                  ON r.device_id = s.device_id
                 AND r.hour = s.hour
            ),
            rolling AS (
                SELECT
                    device_pk,
                    device_id,
                    hour,
                    CASE WHEN count(pm10) OVER w24 >= 18 THEN avg(pm10) OVER w24 ELSE NULL END AS pm10,
                    CASE WHEN count(pm25) OVER w24 >= 18 THEN avg(pm25) OVER w24 ELSE NULL END AS pm25
                FROM padded_hourly
                WINDOW w24 AS (
                    PARTITION BY device_id
                    ORDER BY hour
                    RANGE BETWEEN INTERVAL '23 hours' PRECEDING AND CURRENT ROW
                )
            )
            SELECT
                device_pk,
                device_id,
                hour AS created_datetime,
                pm10,
                pm25
            FROM rolling
            WHERE hour >= %s
              AND hour <= %s
              AND (pm10 IS NOT NULL OR pm25 IS NOT NULL)
            ORDER BY device_id, hour ASC;
            """,
            [
                code,
                int(DeviceStatus.PRODUCTION),
                input_cutoff,
                range_end,
                range_end,
                range_start,
                range_end,
            ],
        )
        results = []
        for row in cursor.fetchall():
            payload = _format_aggregate_payload(
                spec, row[1], {"pm10": row[3], "pm25": row[4]}
            )
            if payload is not None:
                results.append((row[0], row[1], row[2], payload))
        return results

    @staticmethod
    def _fetch_rolling_24h_gas_rows(
        cursor,
        code: str,
        hourly_view: str,
        input_cutoff: datetime,
        range_start: datetime,
        range_end: datetime,
    ):
        spec = get_device_spec(code)
        cols = ("pm10", "pm25", "so2_24h", "so2_1h", "no2", "co", "o3_8h", "o3_1h")
        cursor.execute(
            f"""
            WITH recent_hourly AS (
                SELECT
                    d.id AS device_pk,
                    h.device_id,
                    h.hour,
                    h.pm10,
                    h.pm25,
                    h.so2,
                    h.no2,
                    h.co,
                    h.o3
                FROM {hourly_view} h
                JOIN device d
                  ON d.device_id = h.device_id
                 AND d.device_type = %s
                 AND d.status = %s
                WHERE h.hour >= %s
                  AND h.hour <= %s
            ),
            active_devices AS (
                SELECT
                    device_pk,
                    device_id,
                    min(hour) AS first_hour,
                    max(hour) AS last_hour
                FROM recent_hourly
                GROUP BY device_pk, device_id
            ),
            hour_spine AS (
                SELECT
                    a.device_pk,
                    a.device_id,
                    gs AS hour
                FROM active_devices a
                CROSS JOIN LATERAL generate_series(
                    a.first_hour,
                    LEAST(%s::timestamptz, a.last_hour + INTERVAL '6 hours'),
                    INTERVAL '1 hour'
                ) AS gs
            ),
            padded_hourly AS (
                SELECT
                    s.device_pk,
                    s.device_id,
                    s.hour,
                    r.pm10,
                    r.pm25,
                    r.so2,
                    r.no2,
                    r.co,
                    r.o3
                FROM hour_spine s
                LEFT JOIN recent_hourly r
                  ON r.device_id = s.device_id
                 AND r.hour = s.hour
            ),
            rolling_8h AS (
                SELECT
                    device_pk,
                    device_id,
                    hour,
                    pm10,
                    pm25,
                    so2,
                    no2,
                    o3,
                    CASE WHEN count(co) OVER w8 >= 6 THEN avg(co) OVER w8 ELSE NULL END AS co_8h,
                    CASE WHEN count(o3) OVER w8 >= 6 THEN avg(o3) OVER w8 ELSE NULL END AS o3_8h
                FROM padded_hourly
                WINDOW w8 AS (
                    PARTITION BY device_id
                    ORDER BY hour
                    RANGE BETWEEN INTERVAL '7 hours' PRECEDING AND CURRENT ROW
                )
            ),
            rolling_24h AS (
                SELECT
                    device_pk,
                    device_id,
                    hour,
                    CASE WHEN count(pm10) OVER w24 >= 18 THEN avg(pm10) OVER w24 ELSE NULL END AS pm10,
                    CASE WHEN count(pm25) OVER w24 >= 18 THEN avg(pm25) OVER w24 ELSE NULL END AS pm25,
                    CASE WHEN count(so2) OVER w24 >= 18 THEN avg(so2) OVER w24 ELSE NULL END AS so2_24h,
                    CASE WHEN count(so2) OVER w24 >= 18 THEN max(so2) OVER w24 ELSE NULL END AS so2_1h,
                    CASE WHEN count(no2) OVER w24 >= 18 THEN max(no2) OVER w24 ELSE NULL END AS no2,
                    CASE WHEN count(co_8h) OVER w24 >= 18 THEN max(co_8h) OVER w24 ELSE NULL END AS co,
                    CASE WHEN count(o3_8h) OVER w24 >= 18 THEN max(o3_8h) OVER w24 ELSE NULL END AS o3_8h,
                    CASE WHEN count(o3) OVER w24 >= 18 THEN max(o3) OVER w24 ELSE NULL END AS o3_1h
                FROM rolling_8h
                WINDOW w24 AS (
                    PARTITION BY device_id
                    ORDER BY hour
                    RANGE BETWEEN INTERVAL '23 hours' PRECEDING AND CURRENT ROW
                )
            )
            SELECT
                device_pk,
                device_id,
                hour AS created_datetime,
                pm10, pm25, so2_24h, so2_1h, no2, co, o3_8h, o3_1h
            FROM rolling_24h
            WHERE hour >= %s
              AND hour <= %s
              AND (
                  pm10 IS NOT NULL OR pm25 IS NOT NULL
                  OR so2_24h IS NOT NULL OR so2_1h IS NOT NULL
                  OR no2 IS NOT NULL OR co IS NOT NULL
                  OR o3_8h IS NOT NULL OR o3_1h IS NOT NULL
              )
            ORDER BY device_id, hour ASC;
            """,
            [
                code,
                int(DeviceStatus.PRODUCTION),
                input_cutoff,
                range_end,
                range_end,
                range_start,
                range_end,
            ],
        )
        results = []
        for row in cursor.fetchall():
            values = {col_name: row[idx] for idx, col_name in enumerate(cols, start=3)}
            payload = _format_aggregate_payload(spec, row[1], values)
            if payload is not None:
                results.append((row[0], row[1], row[2], payload))
        return results

    @staticmethod
    def _fetch_daily_particle_rows(
        cursor, code: str, daily_view: str, day_cutoff, aqi_open_day
    ):
        spec = get_device_spec(code)
        cursor.execute(
            f"""
            SELECT DISTINCT ON (c.device_id)
                d.id AS device_pk,
                c.device_id,
                c.day AS created_datetime,
                c.pm10,
                c.pm25
            FROM {daily_view} c
            JOIN device d
              ON d.device_id = c.device_id
             AND d.device_type = %s
             AND d.status = %s
            WHERE c.day >= %s
              AND c.day < %s
              AND (c.pm10 IS NOT NULL OR c.pm25 IS NOT NULL)
            ORDER BY c.device_id, c.day DESC;
            """,
            [code, int(DeviceStatus.PRODUCTION), day_cutoff, aqi_open_day],
        )
        results = []
        for row in cursor.fetchall():
            payload = _format_aggregate_payload(
                spec, row[1], {"pm10": row[3], "pm25": row[4]}
            )
            if payload is not None:
                results.append((row[0], row[2], payload))
        return results

    @staticmethod
    def _fetch_daily_gas_rows(
        cursor,
        code: str,
        hourly_view: str,
        hourly_cutoff: datetime,
        day_cutoff: datetime,
        aqi_open_day: datetime,
    ):
        spec = get_device_spec(code)
        cols = ("pm10", "pm25", "so2_24h", "so2_1h", "no2", "co", "o3_8h", "o3_1h")
        cursor.execute(
            f"""
            WITH recent_hourly AS (
                SELECT
                    d.id AS device_pk,
                    h.device_id,
                    h.hour,
                    h.pm10,
                    h.pm25,
                    h.so2,
                    h.no2,
                    h.co,
                    h.o3
                FROM {hourly_view} h
                JOIN device d
                  ON d.device_id = h.device_id
                 AND d.device_type = %s
                 AND d.status = %s
                WHERE h.hour >= %s
                  AND h.hour < %s
            ),
            rolling AS (
                SELECT
                    device_pk,
                    device_id,
                    hour,
                    pm10,
                    pm25,
                    so2,
                    no2,
                    o3,
                    CASE
                        WHEN count(co) OVER (
                            PARTITION BY device_id
                            ORDER BY hour
                            RANGE BETWEEN INTERVAL '7 hours' PRECEDING AND CURRENT ROW
                        ) >= 6
                        THEN avg(co) OVER (
                            PARTITION BY device_id
                            ORDER BY hour
                            RANGE BETWEEN INTERVAL '7 hours' PRECEDING AND CURRENT ROW
                        )
                        ELSE NULL
                    END AS co_8h,
                    CASE
                        WHEN count(o3) OVER (
                            PARTITION BY device_id
                            ORDER BY hour
                            RANGE BETWEEN INTERVAL '7 hours' PRECEDING AND CURRENT ROW
                        ) >= 6
                        THEN avg(o3) OVER (
                            PARTITION BY device_id
                            ORDER BY hour
                            RANGE BETWEEN INTERVAL '7 hours' PRECEDING AND CURRENT ROW
                        )
                        ELSE NULL
                    END AS o3_8h
                FROM recent_hourly
            ),
            daily AS (
                SELECT
                    device_pk,
                    device_id,
                    time_bucket('1 day', hour, 'Asia/Tehran',
                                TIMESTAMPTZ '2000-01-01 10:00:00+03:30') AS day,
                    CASE WHEN count(pm10) >= 18 THEN avg(pm10) ELSE NULL END AS pm10,
                    CASE WHEN count(pm25) >= 18 THEN avg(pm25) ELSE NULL END AS pm25,
                    CASE WHEN count(so2) >= 18 THEN avg(so2) ELSE NULL END AS so2_24h,
                    CASE WHEN count(so2) >= 18 THEN max(so2) ELSE NULL END AS so2_1h,
                    CASE WHEN count(no2) >= 18 THEN max(no2) ELSE NULL END AS no2,
                    CASE WHEN count(co_8h) >= 18 THEN max(co_8h) ELSE NULL END AS co,
                    CASE WHEN count(o3_8h) >= 18 THEN max(o3_8h) ELSE NULL END AS o3_8h,
                    CASE WHEN count(o3) >= 18 THEN max(o3) ELSE NULL END AS o3_1h
                FROM rolling
                GROUP BY device_pk, device_id, day
            )
            SELECT DISTINCT ON (device_id)
                device_pk,
                device_id,
                day AS created_datetime,
                pm10, pm25, so2_24h, so2_1h, no2, co, o3_8h, o3_1h
            FROM daily
            WHERE day >= %s
              AND day < %s
              AND (
                  pm10 IS NOT NULL OR pm25 IS NOT NULL
                  OR so2_24h IS NOT NULL OR so2_1h IS NOT NULL
                  OR no2 IS NOT NULL OR co IS NOT NULL
                  OR o3_8h IS NOT NULL OR o3_1h IS NOT NULL
              )
            ORDER BY device_id, day DESC;
            """,
            [
                code,
                int(DeviceStatus.PRODUCTION),
                hourly_cutoff,
                aqi_open_day,
                day_cutoff,
                aqi_open_day,
            ],
        )
        results = []
        for row in cursor.fetchall():
            values = {col_name: row[idx] for idx, col_name in enumerate(cols, start=3)}
            payload = _format_aggregate_payload(spec, row[1], values)
            if payload is not None:
                results.append((row[0], row[2], payload))
        return results

    @staticmethod
    def _fetch_daily_sound_rows(
        cursor,
        sound_cutoff: datetime,
        open_sound_day: datetime,
        open_sound_night: datetime,
    ):
        spec = get_device_spec(DeviceType.OSPL.value)
        cols = (
            "leq",
            "daytime_leq",
            "nighttime_leq",
            "leq_min",
            "leq_max",
            "humidity",
            "pressure",
            "temperature_min",
            "temperature_max",
        )
        cursor.execute(
            """
            WITH d_recent AS (
                SELECT
                    device_id,
                    day + INTERVAL '2 hours' AS day,
                    leq_min,
                    leq_max,
                    humidity,
                    humidity_count,
                    pressure,
                    pressure_count,
                    temperature_min,
                    temperature_max,
                    leq_count,
                    leq
                FROM daytime_leq_cagg
                WHERE day >= %s - INTERVAL '2 hours'
                  AND day < %s
            ),
            n_recent AS (
                SELECT
                    device_id,
                    day + INTERVAL '15 hours' AS day,
                    leq_min,
                    leq_max,
                    humidity,
                    humidity_count,
                    pressure,
                    pressure_count,
                    temperature_min,
                    temperature_max,
                    leq_count,
                    leq
                FROM nighttime_leq_cagg
                WHERE day >= %s - INTERVAL '17 hours'
                  AND day < %s
            ),
            joined AS (
                SELECT
                    COALESCE(d.day, n.day + INTERVAL '2 hours') AS day,
                    COALESCE(d.device_id, n.device_id) AS device_id,
                    CASE
                        WHEN d.leq IS NOT NULL AND n.leq IS NOT NULL THEN
                            10.0::double precision * log10(
                                NULLIF(
                                    (
                                        15.0::double precision * power(10.0::double precision, d.leq / 10.0::double precision)
                                        + 9.0::double precision * power(10.0::double precision, (n.leq + 10.0::double precision) / 10.0::double precision)
                                    ) / 24.0::double precision,
                                    0
                                )
                            )
                        ELSE NULL
                    END AS leq,
                    d.leq AS daytime_leq,
                    n.leq AS nighttime_leq,
                    LEAST(d.leq_min, n.leq_min) AS leq_min,
                    GREATEST(d.leq_max, n.leq_max) AS leq_max,
                    (COALESCE(d.humidity, 0) + COALESCE(n.humidity, 0))
                        / NULLIF((COALESCE(d.humidity_count, 0) + COALESCE(n.humidity_count, 0))::double precision, 0)
                        AS humidity,
                    (COALESCE(d.pressure, 0) + COALESCE(n.pressure, 0))
                        / NULLIF((COALESCE(d.pressure_count, 0) + COALESCE(n.pressure_count, 0))::double precision, 0)
                        AS pressure,
                    LEAST(d.temperature_min, n.temperature_min) AS temperature_min,
                    GREATEST(d.temperature_max, n.temperature_max) AS temperature_max
                FROM d_recent d
                FULL OUTER JOIN n_recent n
                    ON d.device_id = n.device_id
                   AND d.day = n.day + INTERVAL '2 hours'
            )
            SELECT DISTINCT ON (j.device_id)
                dev.id AS device_pk,
                j.device_id,
                j.day AS created_datetime,
                j.leq,
                j.daytime_leq,
                j.nighttime_leq,
                j.leq_min,
                j.leq_max,
                j.humidity,
                j.pressure,
                j.temperature_min,
                j.temperature_max
            FROM joined j
            JOIN device dev
              ON dev.device_id = j.device_id
             AND dev.device_type = %s
             AND dev.status = %s
            WHERE j.leq IS NOT NULL
            ORDER BY j.device_id, j.day DESC;
            """,
            [
                sound_cutoff,
                open_sound_day,
                sound_cutoff,
                open_sound_night,
                DeviceType.OSPL.value,
                int(DeviceStatus.PRODUCTION),
            ],
        )
        results = []
        for row in cursor.fetchall():
            values = {col_name: row[idx] for idx, col_name in enumerate(cols, start=3)}
            payload = _format_aggregate_payload(spec, row[1], values)
            if payload is not None:
                results.append((row[0], row[2], payload))
        return results
