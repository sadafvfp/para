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
    UnsupportedMunicipalityDevice,
)
from .services import (
    ContinuousAggregateService,
    HistoryDataService,
    MunicipalityForwardingService,
)

logger = logging.getLogger(__name__)


def _backoff_countdown(retries: int, base: int, cap: int) -> int:
    delay = min(base * (2 ** max(retries, 0)), cap)
    return int(random.uniform(delay * 0.5, delay))


def _refresh_db_connections():
    """Clean stale DB connections in long-lived workers without breaking open transactions."""
    if not connection.in_atomic_block:
        close_old_connections()


@shared_task(
    bind=True,
    queue="ingestion_ext_api",
    max_retries=5,
    acks_late=True,
    reject_on_worker_lost=True,
)
def forward_reading_to_municipality(self, device_type, payload):
    try:
        MunicipalityForwardingService.forward(device_type, payload)
    except UnsupportedMunicipalityDevice as exc:
        logger.warning("Skipping municipality forwarding: %s", exc)
    except MunicipalityAPIError as exc:
        countdown = _backoff_countdown(self.request.retries, base=10, cap=300)
        logger.warning(
            "Retryable municipality API error for %s (attempt %s/%s, retry in %ss): %s",
            device_type,
            self.request.retries + 1,
            self.max_retries,
            countdown,
            exc,
        )
        raise self.retry(exc=exc, countdown=countdown)
    except requests.exceptions.HTTPError as exc:
        status_code = exc.response.status_code if exc.response is not None else None
        logger.error(
            "Permanent municipality API rejection (%s) for %s: %s",
            status_code,
            device_type,
            exc,
        )
        raise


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
    parsed_payload = {
        **payload,
        "created_datetime": parse_datetime(payload["created_datetime"]),
    }
    try:
        HistoryDataService.store_reading(
            device_code=device_code,
            interpolate=interpolate,
            data_status=data_status,
            validated_data=parsed_payload,
            prev_dt=parse_datetime(prev_datetime) if prev_datetime else None,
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


@shared_task(
    bind=True,
    queue="ingestion_cagg",
    max_retries=5,
    acks_late=True,
    reject_on_worker_lost=True,
)
def refresh_continuous_aggregates(self, device_code, start_iso, end_iso):
    _refresh_db_connections()
    start = parse_datetime(start_iso)
    end = parse_datetime(end_iso)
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

    cache.delete(win_key)
    min_ts = state.get("min_ts")
    max_ts = state.get("max_ts")
    if not min_ts or not max_ts:
        return

    min_dt = parse_datetime(min_ts)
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
