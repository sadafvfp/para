from django.utils.dateparse import parse_datetime
from django.db import OperationalError
from datetime import timedelta
from celery import shared_task
from .services import (
    MunicipalityForwardingService,
    HistoryDataService,
)
from .exceptions import MunicipalityAPIError

MAX_RETRIES = 3
HOURLY_RETRY_DELAY = 30 * 60  # 5 minutes (adjust to your CAGG refresh policy)
DAILY_RETRY_DELAY = 60 * 60  # 1 hour: daily CAGGs are built on the hourly CAGG


def send_sms():
    pass


def find_offline_devices():
    pass


@shared_task(bind=True, max_retries=5, default_retry_delay=10)
def forward_reading_to_municipality(self, device_type, payload):
    try:
        MunicipalityForwardingService.forward(device_type, payload)
    except MunicipalityAPIError as exc:
        raise self.retry(exc=exc)


@shared_task(
    bind=True,
    max_retries=3,
    default_retry_delay=5,
    acks_late=True,
    reject_on_worker_lost=True,
)
def history_data_store(
    self,
    device_type,
    interpolate,
    data_status,
    payload,
    prev_datetime=None,
    prev_data=None,
    interval_seconds=180,
    max_gap_seconds=14400,
):
    payload = {
        **payload,
        "created_datetime": parse_datetime(payload["created_datetime"]),
    }
    try:
        HistoryDataService.store_reading(
            device_type,
            interpolate,
            data_status,
            payload,
            parse_datetime(prev_datetime) if prev_datetime else None,
            prev_data,
            timedelta(seconds=interval_seconds),
            timedelta(seconds=max_gap_seconds),
        )
    except OperationalError as exc:
        raise self.retry(exc=exc)


@shared_task(
    bind=True,
    max_retries=5,
    default_retry_delay=60,
    acks_late=True,
    reject_on_worker_lost=True,
)
def refresh_ospm_continuous_aggregates(self, start_iso, end_iso):
    start = parse_datetime(start_iso)
    end = parse_datetime(end_iso)
    try:
        refresh_ospm_aggregates_for_deletion(start, end)
    except ContinuousAggregateRefreshBusy as exc:
        logger.warning("OSPM aggregate refresh busy, retrying: %s", exc)
        raise self.retry(exc=exc)
    except OperationalError as exc:
        logger.exception("OSPM aggregate refresh failed")
        raise self.retry(exc=exc)


@shared_task(
    bind=True,
    max_retries=3,
    default_retry_delay=30,
    acks_late=True,
    reject_on_worker_lost=True,
)
def flush_pending_ospm_cagg_refresh(self, device_id, expected_version):
    """
    Fallback task: If a multi-batch upload is interrupted before batch_id == total_batch
    arrives, this runs after 5 minutes of inactivity for `device_id`.
    If `version` matches `expected_version` (meaning no newer batch arrived in the meantime),
    it flushes the accumulated [min_ts, max_ts] window and triggers CAGG refresh.
    """
    win_key = HistoryDataService._cagg_window_key(device_id)
    state = cache.get(win_key)
    if not state:
        return

    if state.get("version") != expected_version:
        # A newer batch arrived after this timer was scheduled; the newer timer or final batch will handle it.
        return

    cache.delete(win_key)
    min_ts = state.get("min_ts")
    max_ts = state.get("max_ts")
    if not min_ts or not max_ts:
        return

    min_dt = parse_datetime(min_ts)
    now = timezone.localtime(timezone.now())
    if min_dt is not None and (now - min_dt) >= CAGG_MIN_AGE:
        logger.info(
            "Fallback CAGG refresh triggered for interrupted backfill on device %s (%s -> %s)",
            device_id,
            min_ts,
            max_ts,
        )
        refresh_ospm_continuous_aggregates.delay(min_ts, max_ts)
