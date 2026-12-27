"""
Celery tasks for AQMS outbound submission, historical recovery, credential
recheck, inbound scraping, and log retention.

All business logic lives inside ``para_backend.apps.aqms.services``; tasks act
strictly as thin orchestration, retry, and DB-connection wrappers.
"""

from __future__ import annotations

import logging
import random

from celery import shared_task
from django.db import InterfaceError, OperationalError
from django.utils.dateparse import parse_datetime

from para_backend.apps.device.utils import (
    ensure_aware_datetime,
    refresh_db_connections,
)
from .services import (
    AQMSAuthService,
    AQMSImporterService,
    AQMSLogRetentionService,
    AQMSRecoveryService,
    AQMSSubmissionService,
)

logger = logging.getLogger("para_backend.aqms")


def _db_retry_countdown(retries: int, *, base: int = 15, cap: int = 300) -> int:
    delay = min(base * (2 ** max(retries, 0)), cap)
    return max(int(random.uniform(delay * 0.5, delay)), 1)


@shared_task(
    bind=True,
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
)
def discover_and_dispatch_aqms_submissions(self):
    """
    Scheduled hourly at :05 (after TimescaleDB hourly CAGGs refresh at :00:01
    and LatestData syncs at :03). Discovers newly closed hours and any Beat
    gaps, persists device-centric ``AQMSPendingHour`` rows atomically, and
    dispatches one isolated worker task per connection with due work.
    """
    refresh_db_connections()
    try:
        summary = AQMSRecoveryService.discover_hourly_work()
    except (OperationalError, InterfaceError) as exc:
        countdown = _db_retry_countdown(self.request.retries)
        logger.warning(
            "Transient DB error during AQMS hourly discovery (retry in %ss): %s",
            countdown,
            exc,
        )
        raise self.retry(exc=exc, countdown=countdown)

    for conn_id in summary["connection_ids_to_dispatch"]:
        process_device_aqms_queue.delay(conn_id)

    logger.info("AQMS hourly discovery summary: %s", summary)
    return summary


@shared_task(
    bind=True,
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
)
def process_device_aqms_queue(self, connection_id: int):
    """
    Drain pending hourly batches for a single ``AQMSDeviceConnection``.
    Single-flight locked per device; never blocks unrelated devices or
    credentials. Schedules a short continuation task if a large historical
    backlog remains after ``max_batches_per_run``.
    """
    refresh_db_connections()
    try:
        result = AQMSSubmissionService.process_connection_queue(connection_id)
    except (OperationalError, InterfaceError) as exc:
        countdown = _db_retry_countdown(self.request.retries)
        logger.warning(
            "Transient DB error draining AQMS queue for connection=%s (retry in %ss): %s",
            connection_id,
            countdown,
            exc,
        )
        raise self.retry(exc=exc, countdown=countdown)

    if result.get("has_more_pending") and result.get("status") not in (
        "auth_blocked",
        "auth_failed",
        "remote_unavailable",
        "locked",
        "disabled",
        "inactive",
    ):
        process_device_aqms_queue.apply_async(args=[connection_id], countdown=5)

    return result


@shared_task(
    bind=True,
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
)
def sweep_aqms_recovery_queue(self):
    """
    Periodic recovery sweep (every 10 minutes):
    1. Reclaims stale ``IN_FLIGHT`` rows left by restarted/killed workers into
       ``UNKNOWN_OUTCOME`` for safe overwrite recovery.
    2. Dispatches ``process_device_aqms_queue`` for every active connection
       that has due pending/retrying/waiting hours and a healthy credential.
    """
    refresh_db_connections()
    try:
        reclaimed = AQMSRecoveryService.reclaim_stale_in_flight()
        due_conn_ids = AQMSRecoveryService.get_connections_with_due_work()
    except (OperationalError, InterfaceError) as exc:
        countdown = _db_retry_countdown(self.request.retries)
        logger.warning(
            "Transient DB error during AQMS recovery sweep (retry in %ss): %s",
            countdown,
            exc,
        )
        raise self.retry(exc=exc, countdown=countdown)

    for conn_id in due_conn_ids:
        process_device_aqms_queue.delay(conn_id)

    summary = {
        "reclaimed_in_flight": reclaimed,
        "dispatched_connections": len(due_conn_ids),
    }
    if reclaimed or due_conn_ids:
        logger.info("AQMS recovery sweep completed: %s", summary)
    return summary


@shared_task(
    bind=True,
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
)
def recheck_aqms_credentials(self):
    """
    Periodic authentication recheck (every 15 minutes) for credentials paused
    in ``AUTH_FAILED`` / ``EXPIRED`` state whose ``next_auth_recheck_at <= now``.
    Automatically unpauses and dispatches affected devices upon recovery.
    """
    refresh_db_connections()
    try:
        summary = AQMSAuthService.recheck_due_credentials()
    except (OperationalError, InterfaceError) as exc:
        countdown = _db_retry_countdown(self.request.retries)
        logger.warning(
            "Transient DB error during AQMS credential recheck (retry in %ss): %s",
            countdown,
            exc,
        )
        raise self.retry(exc=exc, countdown=countdown)

    for conn_id in summary["connection_ids_to_dispatch"]:
        process_device_aqms_queue.delay(conn_id)

    if summary["checked"]:
        logger.info("AQMS credential recheck summary: %s", summary)
    return summary


@shared_task(
    bind=True,
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
)
def scrape_aqms_measurements(
    self,
    *,
    start_hour_iso: str | None = None,
    end_hour_iso: str | None = None,
    lookback_hours: int | None = None,
    force: bool = False,
):
    """
    Inbound AQMS scraping task (scheduled hourly at :15).
    Populates both ``device_aqms24`` (24h) and ``device_aqms12`` (12h NowCast),
    updates ``AQMSStation`` metadata, refreshes ``AQMSLatestMeasurement``, and
    records ``AQMSScrapeLog``.
    """
    refresh_db_connections()
    start_hour = (
        ensure_aware_datetime(parse_datetime(start_hour_iso))
        if start_hour_iso
        else None
    )
    end_hour = (
        ensure_aware_datetime(parse_datetime(end_hour_iso)) if end_hour_iso else None
    )
    try:
        return AQMSImporterService.scrape_all(
            start_hour=start_hour,
            end_hour=end_hour,
            lookback_hours=lookback_hours,
            force=force,
        )
    except (OperationalError, InterfaceError) as exc:
        countdown = _db_retry_countdown(self.request.retries)
        logger.warning(
            "Transient DB error during AQMS inbound scrape (retry in %ss): %s",
            countdown,
            exc,
        )
        raise self.retry(exc=exc, countdown=countdown)


@shared_task(
    bind=True,
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
)
def prune_aqms_logs(self):
    """Daily chunked retention cleanup for AQMS auth, submission, and scrape logs."""
    refresh_db_connections()
    try:
        return AQMSLogRetentionService.prune_all()
    except (OperationalError, InterfaceError) as exc:
        countdown = _db_retry_countdown(self.request.retries, base=30, cap=600)
        logger.warning(
            "Transient DB error pruning AQMS logs (retry in %ss): %s",
            countdown,
            exc,
        )
        raise self.retry(exc=exc, countdown=countdown)
