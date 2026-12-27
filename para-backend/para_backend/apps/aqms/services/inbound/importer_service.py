"""
Inbound AQMS scraper importer service.

Populates BOTH unmanaged TimescaleDB hypertables (``device_aqms12`` and
``device_aqms24``) via atomic upserts, maintains ``AQMSStation`` metadata,
synchronizes ``AQMSLatestMeasurement``, and writes structured ``AQMSScrapeLog``
diagnostics.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
import math
import time
from typing import Any
import uuid

from django.core.cache import cache
from django.db import connection, transaction
from django.utils import timezone
import jdatetime
import requests

from para_backend.apps.device.utils import ensure_aware_datetime
from para_backend.logging_config import log_event
from ...constants import AQMS_SCRAPE_LOCK_KEY, AQMS_SCRAPE_LOCK_TTL_SECONDS
from ...models import (
    AQMSConfig,
    AQMSLatestMeasurement,
    AQMSMeasurementGranularity,
    AQMSScrapeLog,
    AQMSStation,
    ErrorCategory,
    FailureStage,
    ScrapeOutcome,
    compute_overall_aqi_and_pollutant,
    normalize_persian_text,
)
from ..outbound.aggregation_service import normalize_hour_bucket
from ..outbound.failure_classifier import AQMSFailureClassifier
from .scraper_client import AQMSScraperClient

logger = logging.getLogger("para_backend.aqms.inbound")

_TABLE_BY_GRANULARITY = {
    int(AQMSMeasurementGranularity.TWELVE_HOURS): "device_aqms12",
    int(AQMSMeasurementGranularity.TWENTY_FOUR_HOURS): "device_aqms24",
}
_UPSERT_BATCH_SIZE = 1000


def parse_shamsi_datetime_aware(
    raw_value: Any,
    *,
    fallback: datetime,
) -> datetime:
    """
    Parse AQMS ``Date_Shamsi`` (e.g. ``'1405/04/01 11:00:00'``) into an exact
    timezone-aware ``Asia/Tehran`` hourly timestamp.
    """
    if isinstance(raw_value, str) and raw_value.strip():
        text = raw_value.strip()
        for fmt in ("%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M"):
            try:
                jdt = jdatetime.datetime.strptime(text, fmt)
                naive_greg = jdt.togregorian()
                return normalize_hour_bucket(ensure_aware_datetime(naive_greg))
            except ValueError:
                continue
    return normalize_hour_bucket(fallback)


def parse_optional_aqi(raw: Any) -> float | None:
    if raw is None or raw == "" or isinstance(raw, bool):
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(val) or val < 0:
        return None
    return val


class AQMSImporterService:
    """
    Scrapes external AQMS hourly AQI tables (12h NowCast & 24h) and persists
    stations, hypertable measurements, latest cache rows, and scrape logs.
    """

    @staticmethod
    def _acquire_scrape_lock() -> str | None:
        token = uuid.uuid4().hex
        try:
            acquired = cache.add(
                AQMS_SCRAPE_LOCK_KEY, token, timeout=AQMS_SCRAPE_LOCK_TTL_SECONDS
            )
        except Exception:
            return ""
        if acquired is True:
            return token
        if acquired is None:
            return ""
        return None

    @staticmethod
    def _release_scrape_lock(token: str | None) -> None:
        if not token:
            return
        try:
            if cache.get(AQMS_SCRAPE_LOCK_KEY) == token:
                cache.delete(AQMS_SCRAPE_LOCK_KEY)
        except Exception:
            pass

    @classmethod
    def _resolve_hours(
        cls,
        *,
        start_hour: datetime | None = None,
        end_hour: datetime | None = None,
        lookback_hours: int | None = None,
        now: datetime | None = None,
    ) -> list[datetime]:
        ref_now = normalize_hour_bucket(now or timezone.now())
        if start_hour is not None or end_hour is not None:
            resolved_end = normalize_hour_bucket(end_hour) if end_hour else ref_now
            resolved_start = (
                normalize_hour_bucket(start_hour) if start_hour else resolved_end
            )
        else:
            lb = (
                int(lookback_hours)
                if lookback_hours is not None
                else int(AQMSConfig.get_effective()["scrape_lookback_hours"])
            )
            resolved_end = ref_now
            resolved_start = resolved_end - timedelta(hours=max(lb - 1, 0))

        if resolved_start > resolved_end:
            return []

        hours: list[datetime] = []
        cur = resolved_start
        while cur <= resolved_end:
            hours.append(cur)
            cur += timedelta(hours=1)
        return hours

    @classmethod
    def _upsert_stations(
        cls,
        raw_rows: list[dict[str, Any]],
        *,
        scraped_at: datetime,
    ) -> tuple[dict[str, int], int]:
        """
        Ensure every ``(station_name, state_name)`` exists in ``AQMSStation``,
        update changed metadata and ``last_seen_at``, and return
        ``(station_key_to_id, newly_created_count)``.
        """
        existing_by_key: dict[str, AQMSStation] = {
            f"{s.state_name}|{s.station_name}": s
            for s in AQMSStation.objects.only(
                "id",
                "station_name",
                "state_name",
                "station_name_en",
                "state_name_en",
                "region_name",
                "is_active",
                "last_seen_at",
            )
        }

        missing: dict[str, AQMSStation] = {}
        seen_metadata: dict[str, tuple[str, str, str]] = {}

        for row in raw_rows:
            st_name = normalize_persian_text(row.get("StationName_Fa"))
            state_name = normalize_persian_text(row.get("StateName_Fa"))
            if not st_name or not state_name:
                continue
            key = f"{state_name}|{st_name}"
            st_en = str(row.get("StationName_En") or "").strip()
            state_en = str(row.get("StateName_En") or "").strip()
            region = normalize_persian_text(row.get("Region_Fa"))
            seen_metadata[key] = (st_en, state_en, region)

            if key not in existing_by_key and key not in missing:
                missing[key] = AQMSStation(
                    station_name=st_name,
                    state_name=state_name,
                    station_name_en=st_en,
                    state_name_en=state_en,
                    region_name=region,
                    is_active=True,
                    last_seen_at=scraped_at,
                )

        new_created = 0
        if missing:
            AQMSStation.objects.bulk_create(
                list(missing.values()),
                batch_size=500,
                ignore_conflicts=True,
            )
            new_created = len(missing)
            refreshed = AQMSStation.objects.filter(
                station_name__in=[s.station_name for s in missing.values()],
                state_name__in=[s.state_name for s in missing.values()],
            ).only(
                "id",
                "station_name",
                "state_name",
                "station_name_en",
                "state_name_en",
                "region_name",
                "is_active",
                "last_seen_at",
            )
            for s in refreshed:
                existing_by_key[f"{s.state_name}|{s.station_name}"] = s

        # Update metadata & last_seen_at for existing seen stations
        to_update: list[AQMSStation] = []
        for key, (st_en, state_en, region) in seen_metadata.items():
            if key in missing:
                continue
            station = existing_by_key.get(key)
            if station is None:
                continue
            changed = False
            if st_en and station.station_name_en != st_en:
                station.station_name_en = st_en
                changed = True
            if state_en and station.state_name_en != state_en:
                station.state_name_en = state_en
                changed = True
            if region and station.region_name != region:
                station.region_name = region
                changed = True
            if not station.is_active:
                station.is_active = True
                changed = True
            if station.last_seen_at is None or scraped_at > station.last_seen_at:
                station.last_seen_at = scraped_at
                changed = True
            if changed:
                to_update.append(station)

        if to_update:
            AQMSStation.objects.bulk_update(
                to_update,
                fields=[
                    "station_name_en",
                    "state_name_en",
                    "region_name",
                    "is_active",
                    "last_seen_at",
                ],
                batch_size=500,
            )

        station_id_map = {k: s.pk for k, s in existing_by_key.items()}
        return station_id_map, new_created

    @classmethod
    def _bulk_upsert_hypertable(
        cls,
        table_name: str,
        rows_by_pk: dict[tuple[datetime, int], tuple],
    ) -> int:
        if table_name not in ("device_aqms12", "device_aqms24"):
            raise ValueError(f"Unsupported AQMS table: {table_name!r}")
        if not rows_by_pk:
            return 0

        items = list(rows_by_pk.values())
        with connection.cursor() as cursor:
            for offset in range(0, len(items), _UPSERT_BATCH_SIZE):
                chunk = items[offset : offset + _UPSERT_BATCH_SIZE]
                placeholders = ", ".join(
                    "(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)" for _ in chunk
                )
                params: list[Any] = []
                for row_tuple in chunk:
                    params.extend(row_tuple)
                cursor.execute(
                    f"""
                    INSERT INTO public.{table_name} (
                        created_datetime, station_id,
                        pm10_aqi, pm25_aqi, so2_aqi, no2_aqi, o3_aqi, co_aqi,
                        aqi, pollutant
                    )
                    VALUES {placeholders}
                    ON CONFLICT (created_datetime, station_id)
                    DO UPDATE SET
                        pm10_aqi = EXCLUDED.pm10_aqi,
                        pm25_aqi = EXCLUDED.pm25_aqi,
                        so2_aqi = EXCLUDED.so2_aqi,
                        no2_aqi = EXCLUDED.no2_aqi,
                        o3_aqi = EXCLUDED.o3_aqi,
                        co_aqi = EXCLUDED.co_aqi,
                        aqi = EXCLUDED.aqi,
                        pollutant = EXCLUDED.pollutant;
                    """,
                    params,
                )
        return len(items)

    @classmethod
    def _bulk_upsert_latest(
        cls,
        granularity: int,
        latest_by_station: dict[int, tuple],
        *,
        scraped_at: datetime,
    ) -> int:
        if not latest_by_station:
            return 0

        items = list(latest_by_station.values())
        with connection.cursor() as cursor:
            for offset in range(0, len(items), _UPSERT_BATCH_SIZE):
                chunk = items[offset : offset + _UPSERT_BATCH_SIZE]
                placeholders = ", ".join(
                    "(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)" for _ in chunk
                )
                params: list[Any] = []
                for (
                    measured_at,
                    station_id,
                    pm10,
                    pm25,
                    so2,
                    no2,
                    o3,
                    co,
                    aqi,
                    pollutant,
                ) in chunk:
                    params.extend(
                        [
                            station_id,
                            int(granularity),
                            measured_at,
                            pm10,
                            pm25,
                            so2,
                            no2,
                            o3,
                            co,
                            aqi,
                            pollutant or "",
                            scraped_at,
                        ]
                    )
                cursor.execute(
                    f"""
                    INSERT INTO public.aqms_latest_measurement (
                        station_id, granularity, measured_at,
                        pm10_aqi, pm25_aqi, so2_aqi, no2_aqi, o3_aqi, co_aqi,
                        aqi, pollutant, scraped_at
                    )
                    VALUES {placeholders}
                    ON CONFLICT (station_id, granularity)
                    DO UPDATE SET
                        measured_at = EXCLUDED.measured_at,
                        pm10_aqi = EXCLUDED.pm10_aqi,
                        pm25_aqi = EXCLUDED.pm25_aqi,
                        so2_aqi = EXCLUDED.so2_aqi,
                        no2_aqi = EXCLUDED.no2_aqi,
                        o3_aqi = EXCLUDED.o3_aqi,
                        co_aqi = EXCLUDED.co_aqi,
                        aqi = EXCLUDED.aqi,
                        pollutant = EXCLUDED.pollutant,
                        scraped_at = EXCLUDED.scraped_at
                    WHERE EXCLUDED.measured_at >= aqms_latest_measurement.measured_at;
                    """,
                    params,
                )
        return len(items)

    @classmethod
    def scrape_granularity(
        cls,
        granularity: int,
        *,
        start_hour: datetime | None = None,
        end_hour: datetime | None = None,
        lookback_hours: int | None = None,
        now: datetime | None = None,
        client: AQMSScraperClient | None = None,
    ) -> dict[str, Any]:
        """
        Scrape a single granularity (``12`` -> ``device_aqms12`` or ``24`` ->
        ``device_aqms24``) across the target hourly window, upserting stations,
        measurements, ``AQMSLatestMeasurement``, and writing ``AQMSScrapeLog``.
        """
        gran_int = int(granularity)
        if gran_int not in _TABLE_BY_GRANULARITY:
            raise ValueError(f"Unsupported AQMS granularity: {granularity!r}")
        table_name = _TABLE_BY_GRANULARITY[gran_int]

        hours = cls._resolve_hours(
            start_hour=start_hour,
            end_hour=end_hour,
            lookback_hours=lookback_hours,
            now=now,
        )
        if not hours:
            return {
                "granularity": gran_int,
                "outcome": ScrapeOutcome.SUCCESS,
                "hours_requested": 0,
                "hours_succeeded": 0,
                "records_upserted": 0,
                "new_stations_created": 0,
            }

        window_start, window_end = hours[0], hours[-1]
        scraped_at = now or timezone.now()
        started = time.monotonic()

        owns_client = client is None
        scraper = client or AQMSScraperClient()

        all_parsed_rows: list[tuple[datetime, dict[str, Any]]] = []
        hours_succeeded = 0
        last_failure = None

        try:
            for target_hour in hours:
                try:
                    raw_rows, _dur, _path = scraper.fetch_hour_rows(target_hour, gran_int)
                    hours_succeeded += 1
                    for raw in raw_rows:
                        if isinstance(raw, dict):
                            all_parsed_rows.append((target_hour, raw))
                except requests.exceptions.HTTPError as exc:
                    if exc.response is not None:
                        last_failure = AQMSFailureClassifier.classify_http_response(
                            exc.response, stage_context="scrape"
                        )
                    else:
                        last_failure = AQMSFailureClassifier.classify_requests_exception(
                            exc, stage_context="scrape"
                        )
                except requests.exceptions.RequestException as exc:
                    last_failure = AQMSFailureClassifier.classify_requests_exception(
                        exc, stage_context="scrape"
                    )
                    # Abort remaining hours on connection/DNS/TLS outage
                    break
                except Exception as exc:
                    last_failure = AQMSFailureClassifier.classify_exception(
                        exc, stage_context="scrape"
                    )
        finally:
            if owns_client:
                scraper.close()

        records_upserted = 0
        new_stations_created = 0
        stations_fetched = 0

        if all_parsed_rows:
            with transaction.atomic():
                station_map, new_stations_created = cls._upsert_stations(
                    [raw for _, raw in all_parsed_rows],
                    scraped_at=scraped_at,
                )

                rows_by_pk: dict[tuple[datetime, int], tuple] = {}
                latest_by_station: dict[int, tuple] = {}

                for fallback_hour, raw in all_parsed_rows:
                    st_name = normalize_persian_text(raw.get("StationName_Fa"))
                    state_name = normalize_persian_text(raw.get("StateName_Fa"))
                    if not st_name or not state_name:
                        continue
                    station_id = station_map.get(f"{state_name}|{st_name}")
                    if station_id is None:
                        continue

                    measured_at = parse_shamsi_datetime_aware(
                        raw.get("Date_Shamsi"), fallback=fallback_hour
                    )
                    pm10 = parse_optional_aqi(raw.get("PM10"))
                    pm25 = parse_optional_aqi(raw.get("PM2_5"))
                    so2 = parse_optional_aqi(raw.get("SO2"))
                    no2 = parse_optional_aqi(raw.get("NO2"))
                    o3 = parse_optional_aqi(raw.get("O3"))
                    co = parse_optional_aqi(raw.get("CO"))

                    aqi = parse_optional_aqi(raw.get("AQI"))
                    pollutant = str(raw.get("Pollutant") or "").strip()[:100]
                    if aqi is None or not pollutant:
                        derived_aqi, derived_poll = compute_overall_aqi_and_pollutant(
                            {
                                "pm10_aqi": pm10,
                                "pm25_aqi": pm25,
                                "so2_aqi": so2,
                                "no2_aqi": no2,
                                "o3_aqi": o3,
                                "co_aqi": co,
                            }
                        )
                        if aqi is None:
                            aqi = derived_aqi
                        if not pollutant:
                            pollutant = derived_poll

                    row_tuple = (
                        measured_at,
                        station_id,
                        pm10,
                        pm25,
                        so2,
                        no2,
                        o3,
                        co,
                        aqi,
                        pollutant or None,
                    )
                    rows_by_pk[(measured_at, station_id)] = row_tuple

                    prev_latest = latest_by_station.get(station_id)
                    if prev_latest is None or measured_at >= prev_latest[0]:
                        latest_by_station[station_id] = row_tuple

                stations_fetched = len(latest_by_station)
                records_upserted = cls._bulk_upsert_hypertable(table_name, rows_by_pk)
                cls._bulk_upsert_latest(
                    gran_int, latest_by_station, scraped_at=scraped_at
                )

        duration_ms = int((time.monotonic() - started) * 1000)

        if hours_succeeded == len(hours):
            outcome = ScrapeOutcome.SUCCESS
        elif hours_succeeded > 0:
            outcome = ScrapeOutcome.PARTIAL_SUCCESS
        else:
            outcome = ScrapeOutcome.FAILED

        AQMSScrapeLog.objects.create(
            granularity=gran_int,
            window_start=window_start,
            window_end=window_end,
            outcome=outcome,
            hours_requested=len(hours),
            hours_succeeded=hours_succeeded,
            stations_fetched=stations_fetched,
            records_upserted=records_upserted,
            new_stations_created=new_stations_created,
            failure_stage=last_failure.failure_stage if last_failure else FailureStage.NONE,
            error_category=last_failure.error_category if last_failure else ErrorCategory.NONE,
            error_code=last_failure.error_code if last_failure else "",
            exception_class=last_failure.exception_class if last_failure else "",
            http_status=last_failure.http_status if last_failure else None,
            duration_ms=duration_ms,
            sanitized_response=last_failure.sanitized_response if last_failure else "",
            error_message=last_failure.error_message if last_failure else "",
        )

        log_event(
            logger,
            logging.INFO if outcome == ScrapeOutcome.SUCCESS else logging.WARNING,
            "aqms_scrape_finished",
            granularity=gran_int,
            outcome=outcome,
            hours_ok=f"{hours_succeeded}/{len(hours)}",
            records=records_upserted,
            stations=stations_fetched,
            new_stations=new_stations_created,
            duration_ms=duration_ms,
        )

        return {
            "granularity": gran_int,
            "outcome": outcome,
            "hours_requested": len(hours),
            "hours_succeeded": hours_succeeded,
            "stations_fetched": stations_fetched,
            "records_upserted": records_upserted,
            "new_stations_created": new_stations_created,
            "duration_ms": duration_ms,
        }

    @classmethod
    def scrape_all(
        cls,
        *,
        start_hour: datetime | None = None,
        end_hour: datetime | None = None,
        lookback_hours: int | None = None,
        force: bool = False,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """
        Scrape BOTH 24h (``device_aqms24``) and 12h (``device_aqms12``)
        datasets sequentially under a shared scrape lock, reusing one HTTP
        session cookie.
        """
        cfg = AQMSConfig.get_effective()
        if not force and not cfg["inbound_scraping_enabled"]:
            return {"status": "disabled", "results": {}}

        lock_token = cls._acquire_scrape_lock()
        if lock_token is None:
            return {"status": "locked", "results": {}}

        try:
            with AQMSScraperClient() as client:
                res_24 = cls.scrape_granularity(
                    AQMSMeasurementGranularity.TWENTY_FOUR_HOURS,
                    start_hour=start_hour,
                    end_hour=end_hour,
                    lookback_hours=lookback_hours,
                    now=now,
                    client=client,
                )
                res_12 = cls.scrape_granularity(
                    AQMSMeasurementGranularity.TWELVE_HOURS,
                    start_hour=start_hour,
                    end_hour=end_hour,
                    lookback_hours=lookback_hours,
                    now=now,
                    client=client,
                )
            return {
                "status": "completed",
                "results": {
                    "24h": res_24,
                    "12h": res_12,
                },
            }
        finally:
            cls._release_scrape_lock(lock_token)
