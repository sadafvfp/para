from datetime import timedelta
import logging
import random

from celery import shared_task
from django.core.cache import cache
from django.db import InterfaceError, OperationalError, close_old_connections, connection
from django.utils import timezone
from django.utils.dateparse import parse_datetime
import requests

from .constants import CAGG_MIN_AGE
from .exceptions import (
    ContinuousAggregateRefreshBusy,
    MunicipalityAPIError,
    MunicipalityConfigError,
    UnsupportedMunicipalityDevice,
)
from .latest_sync import (
    AIR_AGGREGATE_DEVICE_TYPES,
    SOUND_AGGREGATE_DEVICE_TYPES,
    LatestAggregateSyncService,
)
from .municipality_monitoring import (
    MunicipalityAlertManager,
    MunicipalityForwardResult,
    MunicipalityLogger,
    build_failure_info,
    extract_device_id,
    extract_reading_datetime,
)
from .offline_monitoring import OfflineDeviceService
from .registry import get_device_spec
from .services import (
    ContinuousAggregateService,
    HistoryDataService,
    MunicipalityForwardingService,
)
from .utils import ensure_aware_datetime

logger = logging.getLogger(__name__)


def _backoff_countdown(retries: int, base: int, cap: int) -> int:
    delay = min(base * (2 ** max(retries, 0)), cap)
    return int(random.uniform(delay * 0.5, delay))


def _refresh_db_connections():
    """Clean stale DB connections in long-lived workers without breaking open transactions."""
    if not connection.in_atomic_block:
        close_old_connections()


def _record_municipality_failure(
    exc: Exception,
    *,
    device_type: str,
    device_id: int | None,
    reading_dt: str,
    fallback_url: str,
    attempt: int,
    max_attempts: int,
    task_id: str | None,
    kind: str = "final",
    countdown: int | None = None,
    exc_info: bool = False,
):
    failure = build_failure_info(
        exc, device_type=device_type, fallback_url=fallback_url
    )
    MunicipalityLogger.log_access_failure(
        device_type=device_type,
        device_id=device_id,
        reading_dt=reading_dt,
        failure=failure,
        attempt=attempt,
        max_attempts=max_attempts,
        task_id=task_id,
    )
    if kind == "unsupported":
        MunicipalityLogger.log_skipped_unsupported(
            device_type=device_type,
            device_id=device_id,
            reading_dt=reading_dt,
            failure=failure,
            task_id=task_id,
        )
        MunicipalityAlertManager.record_failure(
            failure,
            device_type=device_type,
            device_id=device_id,
            reading_dt=reading_dt,
        )
    elif kind == "retry":
        MunicipalityLogger.log_retry_scheduled(
            device_type=device_type,
            device_id=device_id,
            reading_dt=reading_dt,
            failure=failure,
            attempt=attempt,
            max_attempts=max_attempts,
            countdown=countdown or 0,
            task_id=task_id,
        )
        if failure.alert_immediately:
            MunicipalityAlertManager.record_failure(
                failure,
                device_type=device_type,
                device_id=device_id,
                reading_dt=reading_dt,
            )
    else:
        MunicipalityLogger.log_final_failure(
            device_type=device_type,
            device_id=device_id,
            reading_dt=reading_dt,
            failure=failure,
            attempt=attempt,
            max_attempts=max_attempts,
            task_id=task_id,
            exc_info=exc_info,
        )
        MunicipalityAlertManager.record_failure(
            failure,
            device_type=device_type,
            device_id=device_id,
            reading_dt=reading_dt,
        )
    return failure


@shared_task(
    bind=True,
    queue="ingestion_ext_api",
    max_retries=5,
    acks_late=True,
    reject_on_worker_lost=True,
)
def forward_reading_to_municipality(self, device_type, payload):
    device_id = extract_device_id(payload)
    reading_dt = extract_reading_datetime(payload)
    attempt = self.request.retries + 1
    max_attempts = (self.max_retries or 0) + 1
    task_id = getattr(self.request, "id", None)
    fallback_url = MunicipalityForwardingService._build_url(device_type) or ""
    common = dict(
        device_type=device_type,
        device_id=device_id,
        reading_dt=reading_dt,
        fallback_url=fallback_url,
        attempt=attempt,
        max_attempts=max_attempts,
        task_id=task_id,
    )

    try:
        result = MunicipalityForwardingService.forward(device_type, payload)
    except UnsupportedMunicipalityDevice as exc:
        _record_municipality_failure(exc, kind="unsupported", **common)
        return
    except (MunicipalityConfigError, requests.exceptions.HTTPError) as exc:
        _record_municipality_failure(exc, kind="final", **common)
        raise
    except MunicipalityAPIError as exc:
        has_retries_left = self.request.retries < (self.max_retries or 0)
        if has_retries_left:
            countdown = _backoff_countdown(self.request.retries, base=10, cap=300)
            _record_municipality_failure(
                exc, kind="retry", countdown=countdown, **common
            )
            raise self.retry(exc=exc, countdown=countdown)
        _record_municipality_failure(exc, kind="final", **common)
        raise
    except Exception as exc:
        _record_municipality_failure(exc, kind="final", exc_info=True, **common)
        raise

    MunicipalityLogger.log_access_success(
        device_type=device_type,
        device_id=device_id,
        reading_dt=reading_dt,
        result=result if isinstance(result, MunicipalityForwardResult) else None,
        attempt=attempt,
        max_attempts=max_attempts,
        task_id=task_id,
    )
    MunicipalityAlertManager.record_success(
        device_type=device_type,
        device_id=device_id,
    )


@shared_task(
    bind=True,
    queue="ingestion_db",
    max_retries=5,
    acks_late=True,
    reject_on_worker_lost=True,
)
def history_data_store(
    self,
    device_code,
    interpolate,
    data_status,
    payload,
    prev_datetime=None,
    prev_data=None,
    interval_seconds=180,
    max_gap_seconds=14400,
):
    _refresh_db_connections()
    parsed_dt = ensure_aware_datetime(parse_datetime(payload["created_datetime"]))
    if parsed_dt is None:
        raise ValueError(
            f"Invalid created_datetime in history_data_store payload: {payload.get('created_datetime')!r}"
        )
    parsed_prev_dt = (
        ensure_aware_datetime(parse_datetime(prev_datetime)) if prev_datetime else None
    )
    parsed_payload = {
        **payload,
        "created_datetime": parsed_dt,
    }
    try:
        HistoryDataService.store_reading(
            device_code=device_code,
            interpolate=interpolate,
            data_status=data_status,
            validated_data=parsed_payload,
            prev_dt=parsed_prev_dt,
            prev_data=prev_data,
            interval=timedelta(seconds=interval_seconds),
            max_gap=timedelta(seconds=max_gap_seconds),
        )
    except (OperationalError, InterfaceError) as exc:
        countdown = _backoff_countdown(self.request.retries, base=5, cap=120)
        logger.warning(
            "Transient DB error storing %s reading (attempt %s/%s, retry in %ss): %s",
            device_code,
            self.request.retries + 1,
            self.max_retries,
            countdown,
            exc,
        )
        raise self.retry(exc=exc, countdown=countdown)
    except Exception:
        logger.exception("Permanent failure storing %s reading", device_code)
        raise


def _enqueue_aqms_late_batch_hours(device_code: str, start, end) -> None:
    """
    Re-enqueue closed hourly buckets in [start, end] for active AQMS-connected
    air stations when a late historical batch refreshes the hourly CAGG, so
    AQMS automatically receives updated averages (overwriting stale/missing data).
    """
    try:
        from para_backend.apps.aqms.models import (
            AQMSDeviceConnection,
            ConnectionDataSource,
            EnqueueReason,
        )
        from para_backend.apps.aqms.services import AQMSRecoveryService
        from para_backend.apps.aqms.services.outbound.aggregation_service import (
            normalize_hour_bucket,
        )

        latest_closed = AQMSRecoveryService.latest_closed_hour()
        h_start = normalize_hour_bucket(start)
        h_end = min(normalize_hour_bucket(end), latest_closed)
        if h_start > h_end:
            return

        conns = list(
            AQMSDeviceConnection.objects.select_related("credential").filter(
                is_active=True,
                data_source=ConnectionDataSource.INTERNAL_DB,
                device__device_type=device_code,
            )
        )
        if not conns:
            return

        hours = []
        cur = h_start
        while cur <= h_end:
            hours.append(cur)
            cur += timedelta(hours=1)

        for conn in conns:
            AQMSRecoveryService.enqueue_hours(
                conn,
                hours,
                reason=EnqueueReason.LATE_BATCH,
                reset_existing=True,
            )
    except Exception:
        logger.exception(
            "Failed to enqueue late-batch AQMS hours for %s (%s -> %s)",
            device_code,
            start,
            end,
        )


@shared_task(
    bind=True,
    queue="ingestion_cagg",
    max_retries=5,
    acks_late=True,
    reject_on_worker_lost=True,
)
def refresh_continuous_aggregates(self, device_code, start_iso, end_iso):
    _refresh_db_connections()
    start = ensure_aware_datetime(parse_datetime(start_iso))
    end = ensure_aware_datetime(parse_datetime(end_iso))
    if start is None or end is None:
        logger.error(
            "Invalid CAGG refresh timestamps for %s: start=%r end=%r",
            device_code,
            start_iso,
            end_iso,
        )
        return

    try:
        ContinuousAggregateService.refresh_for_device(device_code, start, end)
        spec = get_device_spec(device_code)
        did_air_backfill = False
        if spec.code in AIR_AGGREGATE_DEVICE_TYPES:
            LatestAggregateSyncService.backfill_air_rolling_range(
                spec.code, start, end
            )
            did_air_backfill = True
        if end >= timezone.localtime(timezone.now()) - timedelta(days=7):
            LatestAggregateSyncService.sync_for_device_type(
                spec.code,
                include_air_rolling=not did_air_backfill,
            )
        if spec.code in AIR_AGGREGATE_DEVICE_TYPES:
            _enqueue_aqms_late_batch_hours(spec.code, start, end)
    except ContinuousAggregateRefreshBusy as exc:
        countdown = _backoff_countdown(self.request.retries, base=30, cap=600)
        logger.warning(
            "CAGG refresh busy for %s, retrying in %ss: %s", device_code, countdown, exc
        )
        raise self.retry(exc=exc, countdown=countdown)
    except (OperationalError, InterfaceError) as exc:
        countdown = _backoff_countdown(self.request.retries, base=30, cap=600)
        logger.exception(
            "Transient DB error refreshing CAGGs for %s, retrying in %ss",
            device_code,
            countdown,
        )
        raise self.retry(exc=exc, countdown=countdown)


@shared_task(
    bind=True,
    queue="ingestion_cagg",
    max_retries=3,
    default_retry_delay=30,
    acks_late=True,
    reject_on_worker_lost=True,
)
def flush_pending_cagg_refresh(self, device_code, owner_key, expected_version):
    """
    Fallback task: if a multi-batch upload is interrupted before batch_id == total_batch
    arrives, flushes the accumulated [min_ts, max_ts] window after inactivity.
    """
    win_key = HistoryDataService._cagg_window_key(device_code, owner_key)
    state = cache.get(win_key)
    if not state or state.get("version") != expected_version:
        return

    min_ts = state.get("min_ts")
    max_ts = state.get("max_ts")
    if not min_ts or not max_ts:
        cache.delete(win_key)
        return

    min_dt = ensure_aware_datetime(parse_datetime(min_ts))
    now = timezone.localtime(timezone.now())
    if min_dt is not None and (now - min_dt) >= CAGG_MIN_AGE:
        logger.info(
            "Fallback CAGG refresh triggered for %s (%s): %s -> %s",
            device_code,
            owner_key,
            min_ts,
            max_ts,
        )
        refresh_continuous_aggregates.delay(device_code, min_ts, max_ts)
    cache.delete(win_key)


@shared_task(
    bind=True,
    queue="ingestion_cagg",
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
)
def sync_latest_thirty_min_sound(self):
    """
    Sync LatestData for Granularity.THIRTY_MINUTE (30) for sound devices (OSPL
    30-minute online index). Scheduled every 30 minutes at :02 and :32 (just after
    the :00:01 / :30:01 thirty_min_ospl CAGG refresh policy completes).
    """
    _refresh_db_connections()
    try:
        count = LatestAggregateSyncService.sync_thirty_min_latest()
        logger.info("Synced LatestData thirty_min_sound=%s", count)
        return {"thirty_min_sound": count}
    except (OperationalError, InterfaceError) as exc:
        countdown = _backoff_countdown(self.request.retries, base=15, cap=180)
        logger.warning(
            "Transient DB error syncing 30-min sound LatestData (retry in %ss): %s",
            countdown,
            exc,
        )
        raise self.retry(exc=exc, countdown=countdown)


@shared_task(
    bind=True,
    queue="ingestion_cagg",
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
)
def sync_latest_hourly_and_nowcast(self, anchor_hour_iso=None):
    """
    Sync LatestData for:
    - Granularity.HOURLY (1) across all air & sound devices
    - Granularity.TWELVE_HOURS (12, EPA NowCast) across all air devices
    - Granularity.TWENTY_FOUR_HOURS (24, EPA Rolling 24h) across all air devices
    Scheduled every hour at :03 (just after hourly CAGG refresh policies complete).
    """
    _refresh_db_connections()
    anchor_hour = (
        ensure_aware_datetime(parse_datetime(anchor_hour_iso))
        if anchor_hour_iso
        else None
    )
    try:
        hourly_count = LatestAggregateSyncService.sync_hourly_latest()
        nowcast_count = LatestAggregateSyncService.sync_air_nowcast(
            anchor_hour=anchor_hour
        )
        rolling_24h_count = LatestAggregateSyncService.sync_air_rolling_24h(
            anchor_hour=anchor_hour
        )
        logger.info(
            "Synced LatestData hourly=%s nowcast=%s rolling_24h=%s",
            hourly_count,
            nowcast_count,
            rolling_24h_count,
        )
        return {
            "hourly": hourly_count,
            "nowcast": nowcast_count,
            "rolling_24h": rolling_24h_count,
        }
    except (OperationalError, InterfaceError) as exc:
        countdown = _backoff_countdown(self.request.retries, base=15, cap=180)
        logger.warning(
            "Transient DB error syncing hourly/NowCast/rolling24h LatestData (retry in %ss): %s",
            countdown,
            exc,
        )
        raise self.retry(exc=exc, countdown=countdown)


@shared_task(
    bind=True,
    queue="ingestion_cagg",
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
)
def sync_latest_daily_air(self):
    """
    Sync LatestData for Granularity.DAILY (2) across all air devices
    (SAPA, SATA, OSPM, ESPS). Scheduled daily at 10:06+03:30 (just after
    the 10:04 daily air CAGG refresh policy completes).
    """
    _refresh_db_connections()
    try:
        count = LatestAggregateSyncService.sync_daily_latest(
            device_types=AIR_AGGREGATE_DEVICE_TYPES
        )
        logger.info("Synced LatestData daily_air=%s", count)
        return {"daily_air": count}
    except (OperationalError, InterfaceError) as exc:
        countdown = _backoff_countdown(self.request.retries, base=30, cap=300)
        logger.warning(
            "Transient DB error syncing daily air LatestData (retry in %ss): %s",
            countdown,
            exc,
        )
        raise self.retry(exc=exc, countdown=countdown)


@shared_task(
    bind=True,
    queue="ingestion_cagg",
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
)
def sync_latest_daily_sound(self):
    """
    Sync LatestData for sound period and daily granularities:
    - Granularity.DAYTIME (7): OSPL daytime LEQ (07:00->22:00, publishes at 22:06)
    - Granularity.NIGHTTIME (22): OSPL nighttime LEQ (22:00->07:00, publishes at 07:06)
    - Granularity.DAILY (2): OSPL Daily Ldn (publishes at 22:06)

    Scheduled hourly at :06 (just after :04 nighttime_leq_cagg / daytime_leq_cagg
    refresh policies complete, so 07:06 publishes nighttime, 22:06 publishes daytime
    and Daily Ldn, and late batches update within 1h).
    """
    _refresh_db_connections()
    try:
        daytime_count = LatestAggregateSyncService.sync_sound_daytime_latest()
        nighttime_count = LatestAggregateSyncService.sync_sound_nighttime_latest()
        daily_count = LatestAggregateSyncService.sync_daily_latest(
            device_types=SOUND_AGGREGATE_DEVICE_TYPES
        )
        logger.info(
            "Synced LatestData sound daytime=%s nighttime=%s daily=%s",
            daytime_count,
            nighttime_count,
            daily_count,
        )
        return {
            "daytime_sound": daytime_count,
            "nighttime_sound": nighttime_count,
            "daily_sound": daily_count,
        }
    except (OperationalError, InterfaceError) as exc:
        countdown = _backoff_countdown(self.request.retries, base=30, cap=300)
        logger.warning(
            "Transient DB error syncing daily/period sound LatestData (retry in %ss): %s",
            countdown,
            exc,
        )
        raise self.retry(exc=exc, countdown=countdown)


@shared_task(
    bind=True,
    queue="ingestion_cagg",
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
)
def sync_latest_daily_temperature(self):
    """
    Sync LatestData for Granularity.DAILY_TEMPERATURE (20) across all air devices.
    Scheduled daily at 00:06+03:30 (just after 00:04 daily_*_temp CAGG refresh).
    """
    _refresh_db_connections()
    try:
        count = LatestAggregateSyncService.sync_daily_temperature_latest()
        logger.info("Synced LatestData daily_temperature=%s", count)
        return {"daily_temperature": count}
    except (OperationalError, InterfaceError) as exc:
        countdown = _backoff_countdown(self.request.retries, base=30, cap=300)
        logger.warning(
            "Transient DB error syncing daily temperature LatestData (retry in %ss): %s",
            countdown,
            exc,
        )
        raise self.retry(exc=exc, countdown=countdown)


@shared_task(
    bind=True,
    queue="ingestion_cagg",
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
)
def detect_offline_devices(self):
    """
    Periodic task (every 5 minutes) scanning LatestData (Granularity.THREE_MINUTE,
    strictly pre-interpolation) to detect devices and sub-devices offline for more
    than the configured threshold (default 60 minutes), close recovered outages, and
    deliver deduplicated notifications.
    """
    _refresh_db_connections()
    try:
        summary = OfflineDeviceService.scan_latest_data(send_notifications=True)
        logger.info("Offline device scan completed: %s", summary)
        return summary
    except (OperationalError, InterfaceError) as exc:
        countdown = _backoff_countdown(self.request.retries, base=15, cap=180)
        logger.warning(
            "Transient DB error scanning offline devices (retry in %ss): %s",
            countdown,
            exc,
        )
        raise self.retry(exc=exc, countdown=countdown)
