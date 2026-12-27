"""
Device-centric pending-hour discovery, backfill queuing, stale-lock recovery,
and atomic batch claiming for outbound AQMS submissions.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import Iterable

from django.conf import settings
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from para_backend.apps.device.models import Device, DeviceStatus
from ...models import (
    AQMSConfig,
    AQMSDeviceConnection,
    AQMSPendingHour,
    ConnectionDataSource,
    CredentialAuthStatus,
    EnqueueReason,
    PendingHourStatus,
)
from .aggregation_service import normalize_hour_bucket

logger = logging.getLogger("para_backend.aqms.outbound")

ELIGIBLE_DISPATCH_STATUSES = (
    PendingHourStatus.PENDING,
    PendingHourStatus.RETRY_SCHEDULED,
    PendingHourStatus.UNKNOWN_OUTCOME,
    PendingHourStatus.WAITING_DATA,
)


class AQMSRecoveryService:
    """
    Manages the lifecycle of ``AQMSPendingHour`` records independently of
    credentials so outages, Beat restarts, worker crashes, and credential
    reassignments never lose hourly measurements.
    """

    @staticmethod
    def latest_closed_hour(now: datetime | None = None) -> datetime:
        return normalize_hour_bucket(now or timezone.now()) - timedelta(hours=1)

    @classmethod
    def discover_hourly_work(cls, *, now: datetime | None = None) -> dict[str, object]:
        """
        Scan all active ``AQMSDeviceConnection`` records, create pending rows
        for the most recently closed hour (plus any missed gap hours if Celery
        Beat was offline), advance ``last_discovered_hour`` atomically, and
        return connection IDs that have eligible work ready to dispatch.
        """
        cfg = AQMSConfig.get_effective()
        if not cfg["outbound_enabled"]:
            return {
                "outbound_enabled": False,
                "connections_scanned": 0,
                "hours_enqueued": 0,
                "connection_ids_to_dispatch": [],
            }

        ref_now = now or timezone.now()
        latest_closed = cls.latest_closed_hour(ref_now)
        max_auto_days = int(getattr(settings, "AQMS_MAX_AUTO_DISCOVERY_DAYS", 30))
        earliest_auto = latest_closed - timedelta(days=max(max_auto_days, 1))

        active_connections = list(
            AQMSDeviceConnection.objects.filter(
                is_active=True,
                credential__isnull=False,
            )
            .select_related("device", "credential")
            .order_by("id")
        )

        scanned = 0
        total_enqueued = 0

        for conn_ref in active_connections:
            if (
                conn_ref.data_source == ConnectionDataSource.INTERNAL_DB
                and conn_ref.device is not None
                and conn_ref.device.status != DeviceStatus.PRODUCTION
            ):
                continue

            scanned += 1
            with transaction.atomic():
                conn = (
                    AQMSDeviceConnection.objects.select_for_update(of=("self",))
                    .select_related("credential")
                    .get(pk=conn_ref.pk)
                )
                if not conn.is_active:
                    continue

                if conn.last_discovered_hour is None:
                    start_hour = latest_closed
                    reason = EnqueueReason.SCHEDULED
                else:
                    next_hour = normalize_hour_bucket(conn.last_discovered_hour) + timedelta(
                        hours=1
                    )
                    if next_hour > latest_closed:
                        continue
                    start_hour = max(next_hour, earliest_auto)
                    reason = (
                        EnqueueReason.SCHEDULED
                        if start_hour == latest_closed
                        else EnqueueReason.GAP_RECOVERY
                    )

                initial_status = (
                    PendingHourStatus.PAUSED_AUTH
                    if (conn.credential is None or conn.credential.is_submission_blocked())
                    else PendingHourStatus.PENDING
                )

                rows_to_create: list[AQMSPendingHour] = []
                cur = start_hour
                while cur <= latest_closed:
                    rows_to_create.append(
                        AQMSPendingHour(
                            connection=conn,
                            measurement_hour=cur,
                            status=initial_status,
                            source_reason=reason,
                        )
                    )
                    cur += timedelta(hours=1)

                if rows_to_create:
                    AQMSPendingHour.objects.bulk_create(
                        rows_to_create,
                        batch_size=500,
                        ignore_conflicts=True,
                    )
                    total_enqueued += len(rows_to_create)

                conn.last_discovered_hour = latest_closed
                conn.save(update_fields=["last_discovered_hour", "updated_at"])

        dispatch_ids = cls.get_connections_with_due_work(now=ref_now)
        return {
            "outbound_enabled": True,
            "connections_scanned": scanned,
            "hours_enqueued": total_enqueued,
            "connection_ids_to_dispatch": dispatch_ids,
        }

    @classmethod
    def enqueue_range(
        cls,
        conn: AQMSDeviceConnection,
        start_hour: datetime,
        end_hour: datetime,
        *,
        reason: str = EnqueueReason.MANUAL_BACKFILL,
        reset_existing: bool = True,
    ) -> int:
        """
        Enqueue every hourly bucket in ``[start_hour, end_hour]`` for a device
        connection (used for manual backfill and re-sending corrected data).
        """
        start = normalize_hour_bucket(start_hour)
        end = normalize_hour_bucket(end_hour)
        if start > end:
            raise ValueError("start_hour must be less than or equal to end_hour.")

        hours: list[datetime] = []
        cur = start
        while cur <= end:
            hours.append(cur)
            cur += timedelta(hours=1)

        return cls.enqueue_hours(
            conn,
            hours,
            reason=reason,
            reset_existing=reset_existing,
        )

    @classmethod
    def enqueue_hours(
        cls,
        conn: AQMSDeviceConnection,
        hours: Iterable[datetime],
        *,
        reason: str = EnqueueReason.MANUAL_BACKFILL,
        reset_existing: bool = True,
    ) -> int:
        normalized = sorted({normalize_hour_bucket(h) for h in hours})
        if not normalized:
            return 0

        now = timezone.now()
        initial_status = (
            PendingHourStatus.PAUSED_AUTH
            if (conn.credential is None or conn.credential.is_submission_blocked())
            else PendingHourStatus.PENDING
        )

        with transaction.atomic():
            existing_map = {
                normalize_hour_bucket(ph.measurement_hour): ph
                for ph in AQMSPendingHour.objects.select_for_update().filter(
                    connection=conn,
                    measurement_hour__in=normalized,
                )
            }

            to_create: list[AQMSPendingHour] = []
            reset_ids: list[int] = []
            for h in normalized:
                existing = existing_map.get(h)
                if existing is None:
                    to_create.append(
                        AQMSPendingHour(
                            connection=conn,
                            measurement_hour=h,
                            status=initial_status,
                            source_reason=reason,
                        )
                    )
                elif reset_existing and existing.status != PendingHourStatus.IN_FLIGHT:
                    reset_ids.append(existing.pk)

            if to_create:
                AQMSPendingHour.objects.bulk_create(
                    to_create,
                    batch_size=500,
                    ignore_conflicts=True,
                )

            if reset_ids:
                update_kwargs = {
                    "status": initial_status,
                    "source_reason": reason,
                    "next_retry_at": None,
                    "locked_at": None,
                    "attempt_count": 0,
                    "last_failure_stage": "",
                    "last_error_category": "",
                    "last_http_status": None,
                    "last_error_message": "",
                    "updated_at": now,
                }
                if conn.data_source == ConnectionDataSource.INTERNAL_DB:
                    update_kwargs["cached_payload"] = None
                AQMSPendingHour.objects.filter(id__in=reset_ids).update(**update_kwargs)

        return len(to_create) + len(reset_ids)

    @classmethod
    def enqueue_hours_for_device(
        cls,
        device: Device,
        hours: Iterable[datetime],
        *,
        reason: str = EnqueueReason.LATE_BATCH,
    ) -> int:
        """
        Hook helper for late-arriving historical batches: if ``device`` has an
        active ``AQMSDeviceConnection``, enqueue the newly refreshed closed hours.
        """
        conn = (
            AQMSDeviceConnection.objects.select_related("credential")
            .filter(
                device=device,
                is_active=True,
                data_source=ConnectionDataSource.INTERNAL_DB,
            )
            .first()
        )
        if conn is None:
            return 0
        latest_closed = cls.latest_closed_hour()
        closed_hours = [
            h for h in (normalize_hour_bucket(x) for x in hours) if h <= latest_closed
        ]
        if not closed_hours:
            return 0
        return cls.enqueue_hours(
            conn,
            closed_hours,
            reason=reason,
            reset_existing=True,
        )

    @classmethod
    def reclaim_stale_in_flight(cls, *, now: datetime | None = None) -> int:
        """
        Recover ``AQMSPendingHour`` rows left in ``IN_FLIGHT`` by a crashed or
        restarted Celery worker by moving them to ``UNKNOWN_OUTCOME`` for safe
        idempotent overwrite retry.
        """
        ref_now = now or timezone.now()
        stale_minutes = int(getattr(settings, "AQMS_IN_FLIGHT_STALE_MINUTES", 10))
        cutoff = ref_now - timedelta(minutes=max(stale_minutes, 1))
        reclaimed = AQMSPendingHour.objects.filter(
            status=PendingHourStatus.IN_FLIGHT,
            locked_at__lte=cutoff,
        ).update(
            status=PendingHourStatus.UNKNOWN_OUTCOME,
            locked_at=None,
            next_retry_at=ref_now,
            last_error_message="Worker did not finalize in-flight batch; queued for safe overwrite retry.",
            updated_at=ref_now,
        )
        if reclaimed:
            logger.warning(
                "Reclaimed %s stale IN_FLIGHT AQMS pending hour(s) into UNKNOWN_OUTCOME.",
                reclaimed,
            )
        return reclaimed

    @classmethod
    def retry_hours_for_connection(
        cls,
        conn: AQMSDeviceConnection,
        *,
        statuses: Iterable[str] | None = None,
        pending_hour_ids: Iterable[int] | None = None,
    ) -> int:
        """
        Operator-triggered retry for failed/correction/scheduled pending hours
        belonging to ``conn``.
        """
        now = timezone.now()
        qs = AQMSPendingHour.objects.filter(connection=conn).exclude(
            status=PendingHourStatus.IN_FLIGHT
        )
        if pending_hour_ids is not None:
            qs = qs.filter(id__in=list(pending_hour_ids))
        elif statuses is not None:
            qs = qs.filter(status__in=list(statuses))
        else:
            qs = qs.filter(
                status__in=(
                    PendingHourStatus.RETRY_SCHEDULED,
                    PendingHourStatus.UNKNOWN_OUTCOME,
                    PendingHourStatus.FAILED_PERMANENT,
                    PendingHourStatus.NEEDS_CORRECTION,
                    PendingHourStatus.WAITING_DATA,
                )
            )
        target_status = (
            PendingHourStatus.PAUSED_AUTH
            if (conn.credential is None or conn.credential.is_submission_blocked())
            else PendingHourStatus.PENDING
        )
        return qs.update(
            status=target_status,
            next_retry_at=None,
            locked_at=None,
            updated_at=now,
        )

    @classmethod
    def get_connections_with_due_work(cls, *, now: datetime | None = None) -> list[int]:
        """
        Return distinct active connection IDs that have at least one eligible
        due pending hour AND whose currently assigned credential is not blocked.
        """
        ref_now = now or timezone.now()
        today = timezone.localdate(ref_now)
        return list(
            AQMSPendingHour.objects.filter(
                status__in=ELIGIBLE_DISPATCH_STATUSES,
                connection__is_active=True,
                connection__credential__isnull=False,
                connection__credential__is_active=True,
            )
            .exclude(
                connection__credential__auth_status__in=(
                    CredentialAuthStatus.EXPIRED,
                    CredentialAuthStatus.AUTH_FAILED,
                )
            )
            .filter(
                Q(connection__credential__expiration_date__isnull=True)
                | Q(connection__credential__expiration_date__gte=today)
            )
            .filter(Q(next_retry_at__isnull=True) | Q(next_retry_at__lte=ref_now))
            .values_list("connection_id", flat=True)
            .distinct()
            .order_by("connection_id")
        )

    @classmethod
    def has_more_due_work(
        cls, connection_id: int, *, now: datetime | None = None
    ) -> bool:
        ref_now = now or timezone.now()
        return (
            AQMSPendingHour.objects.filter(
                connection_id=connection_id,
                status__in=ELIGIBLE_DISPATCH_STATUSES,
            )
            .filter(Q(next_retry_at__isnull=True) | Q(next_retry_at__lte=ref_now))
            .exists()
        )

    @classmethod
    def claim_next_batch(
        cls,
        connection_id: int,
        *,
        batch_size: int,
        now: datetime | None = None,
    ) -> tuple[AQMSDeviceConnection | None, list[AQMSPendingHour]]:
        """
        Atomically lock and claim up to ``batch_size`` due ``AQMSPendingHour``
        rows for ``connection_id``, returning the freshly loaded connection
        (with its latest active credential) and claimed rows.
        """
        ref_now = now or timezone.now()
        with transaction.atomic():
            conn = (
                AQMSDeviceConnection.objects.select_for_update(of=("self",))
                .select_related("device", "credential")
                .filter(pk=connection_id)
                .first()
            )
            if conn is None or not conn.is_active:
                return conn, []

            if conn.credential is None or conn.credential.is_submission_blocked():
                return conn, []

            candidates = list(
                AQMSPendingHour.objects.select_for_update(skip_locked=True)
                .filter(
                    connection=conn,
                    status__in=ELIGIBLE_DISPATCH_STATUSES,
                )
                .filter(Q(next_retry_at__isnull=True) | Q(next_retry_at__lte=ref_now))
                .order_by("measurement_hour", "id")[: max(int(batch_size), 1)]
            )
            if not candidates:
                return conn, []

            claimed_ids = [ph.pk for ph in candidates]
            AQMSPendingHour.objects.filter(id__in=claimed_ids).update(
                status=PendingHourStatus.IN_FLIGHT,
                locked_at=ref_now,
                last_attempt_at=ref_now,
                attempt_count=F("attempt_count") + 1,
                updated_at=ref_now,
            )
            claimed_rows = list(
                AQMSPendingHour.objects.filter(id__in=claimed_ids).order_by(
                    "measurement_hour", "id"
                )
            )
            return conn, claimed_rows
