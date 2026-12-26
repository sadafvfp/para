"""
Complete Offline Device Management for main ``Device`` and ``SubDevice`` owners.

Core guarantees:
- **Pre-interpolation truth**: Uses ``LatestData(granularity=THREE_MINUTE)`` (which
  only ever stores real device readings) and real ingestion timestamps BEFORE
  ``HistoryDataService._interpolate`` fills gaps, plus ``is_interpolated=False``
  for raw historical reconciliation.
- **> 1 hour offline rule**: Configurable via ``OfflineAlertConfig`` in Django Admin
  or ``PARA_BACKEND_OFFLINE_DEVICE_THRESHOLD_MINUTES`` (default: 60 minutes).
  A device is considered offline strictly when ``gap > threshold``.
- **Exactly one owner (XOR)**: Every ``OfflineDevice`` row links to either a main
  ``Device`` or a ``SubDevice`` (never both, never neither) with DB-enforced
  partial uniqueness so at most one open outage exists per owner at any time.
- **Deduplicated notifications**: Sends one offline email per outage (optional
  reminder interval, default 0 = no repeats), one recovery email when back online,
  and exposes live + persisted panel notification queries with acknowledgement.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
from typing import Any, Iterable

from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import IntegrityError, connection, transaction
from django.db.models import Max, Q, QuerySet
from django.utils import timezone

from para_backend.logging_config import log_event

from .models import (
    DataStatus,
    Device,
    DeviceStatus,
    Granularity,
    LatestData,
    OfflineAlertConfig,
    OfflineDevice,
    SubDevice,
)
from .models.info import OFFLINE_ALERT_CONFIG_CACHE_KEY
from .registry import DEVICE_REGISTRY, get_device_spec
from .utils import (
    format_duration as _format_duration,
    parse_email_list,
    refresh_db_connections as _refresh_db_connections,
)

logger = logging.getLogger(__name__)

_CONFIG_CACHE_TTL_SECONDS = 30
_OPEN_OWNER_CACHE_TTL_SECONDS = 6 * 60 * 60
_RECOVERY_NOTIFICATION_LOOKBACK = timedelta(hours=24)
MONITORING_GROUP_NAME = "monitoring"


@dataclass(frozen=True)
class EffectiveOfflineConfig:
    threshold_minutes: int
    email_enabled: bool
    notify_on_recovery: bool
    reminder_interval_hours: int
    monitor_test_devices: bool
    recipients: tuple[str, ...]
    disabled_reason: str = ""

    @property
    def threshold(self) -> timedelta:
        return timedelta(minutes=self.threshold_minutes)


def _split_owner_ids(device_info: Device | SubDevice) -> tuple[int | None, int | None]:
    if isinstance(device_info, SubDevice):
        return None, device_info.pk
    return device_info.pk, None


def _owner_cache_key(device_id: int | None, sub_device_id: int | None) -> str:
    if sub_device_id is not None:
        return f"offline_device:open:sub:{sub_device_id}"
    return f"offline_device:open:dev:{device_id}"


def _owner_filter_kwargs(
    device_id: int | None, sub_device_id: int | None
) -> dict[str, Any]:
    if sub_device_id is not None:
        return {"device_id__isnull": True, "sub_device_id": sub_device_id}
    return {"device_id": device_id, "sub_device_id__isnull": True}


def _owner_create_kwargs(
    device_id: int | None, sub_device_id: int | None
) -> dict[str, Any]:
    if sub_device_id is not None:
        return {"device_id": None, "sub_device_id": sub_device_id}
    return {"device_id": device_id, "sub_device_id": None}


def _is_owner_monitored(
    device_info: Device | SubDevice, *, monitor_test_devices: bool
) -> bool:
    allowed = (
        (DeviceStatus.PRODUCTION, DeviceStatus.TEST)
        if monitor_test_devices
        else (DeviceStatus.PRODUCTION,)
    )
    if isinstance(device_info, SubDevice):
        if device_info.status not in allowed:
            return False
        return device_info.parent.status != DeviceStatus.DEACTIVATED
    return device_info.status in allowed


def _is_event_owner_deactivated(event: OfflineDevice) -> bool:
    if event.sub_device_id and event.sub_device is not None:
        return (
            event.sub_device.status == DeviceStatus.DEACTIVATED
            or event.sub_device.parent.status == DeviceStatus.DEACTIVATED
        )
    if event.device_id and event.device is not None:
        return event.device.status == DeviceStatus.DEACTIVATED
    return True


def _is_event_owner_monitored(
    event: OfflineDevice, *, monitor_test_devices: bool
) -> bool:
    owner = event.owner
    if owner is None:
        return False
    return _is_owner_monitored(owner, monitor_test_devices=monitor_test_devices)


class OfflineDeviceService:
    """Central service for offline detection, notification, history, and panel queries."""

    # ------------------------------------------------------------------
    # Configuration & fast Redis open-owner cache
    # ------------------------------------------------------------------

    @staticmethod
    def _default_recipients_from_settings() -> tuple[str, ...]:
        configured = getattr(settings, "OFFLINE_DEVICE_ALERT_RECIPIENTS", None)
        items = parse_email_list(configured)
        if items:
            return tuple(items)

        admins = getattr(settings, "ADMINS", ()) or ()
        admin_emails = parse_email_list(
            email for _, email in admins if isinstance(email, str)
        )
        return tuple(admin_emails)

    @classmethod
    def get_effective_config(cls) -> EffectiveOfflineConfig:
        env_threshold = max(
            int(getattr(settings, "OFFLINE_DEVICE_THRESHOLD_MINUTES", 60) or 60), 1
        )
        env_email_enabled = bool(
            getattr(settings, "OFFLINE_DEVICE_EMAIL_ALERTS_ENABLED", True)
        )
        env_recovery = bool(
            getattr(settings, "OFFLINE_DEVICE_ALERT_ON_RECOVERY", True)
        )
        env_reminder = max(
            int(getattr(settings, "OFFLINE_DEVICE_ALERT_REMINDER_HOURS", 0) or 0), 0
        )
        env_monitor_test = bool(
            getattr(settings, "OFFLINE_DEVICE_MONITOR_TEST_DEVICES", False)
        )
        default_recipients = cls._default_recipients_from_settings()

        cached = None
        try:
            cached = cache.get(OFFLINE_ALERT_CONFIG_CACHE_KEY)
        except Exception:
            cached = None

        if isinstance(cached, dict):
            if cached.get("exists", True) is False:
                threshold_minutes = env_threshold
                db_email_enabled = True
                db_recovery = True
                db_reminder = env_reminder
                db_monitor_test = env_monitor_test
                db_recipients = ()
            else:
                threshold_minutes = max(
                    int(cached.get("offline_threshold_minutes", env_threshold)), 1
                )
                db_email_enabled = bool(cached.get("email_notifications_enabled", True))
                db_recovery = bool(cached.get("notify_on_recovery", True))
                db_reminder = max(
                    int(cached.get("reminder_interval_hours", env_reminder)), 0
                )
                db_monitor_test = bool(
                    cached.get("monitor_test_devices", env_monitor_test)
                )
                db_recipients = tuple(cached.get("recipients") or ())
        else:
            threshold_minutes = env_threshold
            db_email_enabled = True
            db_recovery = True
            db_reminder = env_reminder
            db_monitor_test = env_monitor_test
            db_recipients = ()
            try:
                _refresh_db_connections()
                if connection.in_atomic_block:
                    with transaction.atomic():
                        cfg = OfflineAlertConfig.objects.filter(
                            singleton_key=1
                        ).first()
                else:
                    cfg = OfflineAlertConfig.objects.filter(singleton_key=1).first()
                if cfg is not None:
                    threshold_minutes = max(int(cfg.offline_threshold_minutes), 1)
                    db_email_enabled = cfg.email_notifications_enabled
                    db_recovery = cfg.notify_on_recovery
                    db_reminder = max(int(cfg.reminder_interval_hours), 0)
                    db_monitor_test = cfg.monitor_test_devices
                    db_recipients = tuple(cfg.get_recipient_list())
                    cache_payload = {
                        "exists": True,
                        "offline_threshold_minutes": threshold_minutes,
                        "email_notifications_enabled": db_email_enabled,
                        "notify_on_recovery": db_recovery,
                        "reminder_interval_hours": db_reminder,
                        "monitor_test_devices": db_monitor_test,
                        "recipients": list(db_recipients),
                    }
                else:
                    # Cache negative result so healthy online ingestion performs 0 DB
                    # queries even before an operator creates OfflineAlertConfig in Admin.
                    cache_payload = {"exists": False}
                try:
                    cache.set(
                        OFFLINE_ALERT_CONFIG_CACHE_KEY,
                        cache_payload,
                        timeout=_CONFIG_CACHE_TTL_SECONDS,
                    )
                except Exception:
                    pass
            except Exception:
                pass

        recipients = db_recipients or default_recipients
        disabled_reason = ""
        if not env_email_enabled:
            disabled_reason = "disabled_by_env"
        elif not db_email_enabled:
            disabled_reason = "disabled_in_admin_config"
        elif not recipients:
            disabled_reason = "no_recipients_configured"

        return EffectiveOfflineConfig(
            threshold_minutes=threshold_minutes,
            email_enabled=env_email_enabled and db_email_enabled,
            notify_on_recovery=env_recovery and db_recovery,
            reminder_interval_hours=db_reminder,
            monitor_test_devices=db_monitor_test,
            recipients=recipients,
            disabled_reason=disabled_reason,
        )

    @staticmethod
    def mark_owner_offline(device_id: int | None, sub_device_id: int | None) -> None:
        key = _owner_cache_key(device_id, sub_device_id)

        def _do():
            try:
                cache.set(key, "1", timeout=_OPEN_OWNER_CACHE_TTL_SECONDS)
            except Exception:
                pass

        if connection.in_atomic_block:
            transaction.on_commit(_do)
        else:
            _do()

    @staticmethod
    def clear_owner_offline(device_id: int | None, sub_device_id: int | None) -> None:
        key = _owner_cache_key(device_id, sub_device_id)

        def _do():
            try:
                cache.delete(key)
            except Exception:
                pass

        if connection.in_atomic_block:
            transaction.on_commit(_do)
        else:
            _do()

    @staticmethod
    def is_owner_marked_offline(device_info: Device | SubDevice) -> bool:
        device_id, sub_device_id = _split_owner_ids(device_info)
        try:
            return bool(cache.get(_owner_cache_key(device_id, sub_device_id)))
        except Exception:
            return False

    # ------------------------------------------------------------------
    # Pre-interpolation timestamp helpers
    # ------------------------------------------------------------------

    @staticmethod
    def get_last_real_seen(
        device_info: Device | SubDevice,
        *,
        exclude_status: int | None = None,
        monitor_test_devices: bool = False,
    ) -> datetime | None:
        """
        Return the latest real (``Granularity.THREE_MINUTE``) timestamp in
        ``LatestData`` for ``device_info``. ``LatestData`` is never updated by
        interpolated rows, so this always reflects pre-interpolation ground truth.
        """
        statuses = [DataStatus.PRODUCTION, DataStatus.SUSPICIOUS]
        if monitor_test_devices:
            statuses.append(DataStatus.TEST)

        qs = LatestData.objects.filter(
            granularity=Granularity.THREE_MINUTE,
            status__in=statuses,
            created_datetime__isnull=False,
        )
        if isinstance(device_info, SubDevice):
            qs = qs.filter(sub_device=device_info)
        else:
            qs = qs.filter(device=device_info, sub_device__isnull=True)

        if exclude_status is not None:
            qs = qs.exclude(status=exclude_status)

        return qs.aggregate(latest=Max("created_datetime"))["latest"]

    @classmethod
    def should_check_during_online_insert(
        cls,
        device_info: Device | SubDevice,
        *,
        prev_status_dt: datetime | None,
        new_dt: datetime,
    ) -> tuple[bool, EffectiveOfflineConfig]:
        """
        Zero-DB-query fast-path gate (uses cached config + Redis open-owner marker).
        Returns ``(needs_check, config)``.
        """
        config = cls.get_effective_config()
        if not _is_owner_monitored(
            device_info, monitor_test_devices=config.monitor_test_devices
        ):
            return False, config

        gap_exceeds_threshold = (
            prev_status_dt is not None and (new_dt - prev_status_dt) > config.threshold
        )
        marked_open = cls.is_owner_marked_offline(device_info)

        if prev_status_dt is not None and not gap_exceeds_threshold and not marked_open:
            return False, config
        return True, config

    @classmethod
    def compute_prev_real_seen_during_online_insert(
        cls,
        device_info: Device | SubDevice,
        *,
        current_status: int,
        prev_status_dt: datetime | None,
        new_dt: datetime,
        config: EffectiveOfflineConfig | None = None,
    ) -> tuple[bool, datetime | None]:
        """
        Fast-path check executed inside ``BaseInsertDataAPIView._insert`` BEFORE
        interpolation runs.

        Returns ``(needs_offline_check, prev_real_seen_at)``.
        During normal 3-minute healthy streaming this performs ZERO extra DB queries.
        """
        if config is None:
            needs_check, config = cls.should_check_during_online_insert(
                device_info,
                prev_status_dt=prev_status_dt,
                new_dt=new_dt,
            )
            if not needs_check:
                return False, None

        other_max = cls.get_last_real_seen(
            device_info,
            exclude_status=current_status,
            monitor_test_devices=config.monitor_test_devices,
        )
        candidates = [dt for dt in (prev_status_dt, other_max) if dt is not None]
        prev_real_seen = max(candidates) if candidates else None
        return True, prev_real_seen

    # ------------------------------------------------------------------
    # Idempotent OfflineDevice persistence helpers
    # ------------------------------------------------------------------

    @classmethod
    def _has_overlapping_event(
        cls,
        *,
        device_id: int | None,
        sub_device_id: int | None,
        start_date: datetime,
        end_date: datetime,
    ) -> bool:
        return (
            OfflineDevice.objects.filter(
                **_owner_filter_kwargs(device_id, sub_device_id),
                start_date__isnull=False,
            )
            .filter(
                Q(start_date=start_date)
                | (
                    Q(start_date__lt=end_date)
                    & (Q(end_date__isnull=True) | Q(end_date__gt=start_date))
                )
            )
            .exists()
        )

    @classmethod
    def _record_closed_gap_if_missing(
        cls,
        *,
        device_id: int | None,
        sub_device_id: int | None,
        start_date: datetime,
        end_date: datetime,
        detected_via: str,
        notes: str = "",
    ) -> OfflineDevice | None:
        if end_date <= start_date:
            return None
        if cls._has_overlapping_event(
            device_id=device_id,
            sub_device_id=sub_device_id,
            start_date=start_date,
            end_date=end_date,
        ):
            return None

        event = OfflineDevice.objects.create(
            **_owner_create_kwargs(device_id, sub_device_id),
            start_date=start_date,
            end_date=end_date,
            detected_via=detected_via,
            notified_admin=False,
            recovery_notified=True,
            notes=notes,
        )
        log_event(
            logger,
            logging.INFO,
            "offline_gap_recorded",
            event_id=event.pk,
            owner_type=event.owner_type,
            device_pk=device_id,
            sub_device_pk=sub_device_id,
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
            duration=_format_duration(end_date - start_date),
            detected_via=detected_via,
        )
        return event

    @classmethod
    def _open_event_for_owner(
        cls,
        *,
        device_id: int | None,
        sub_device_id: int | None,
        start_date: datetime,
        detected_via: str,
    ) -> tuple[OfflineDevice, bool]:
        """Atomically get or create the single open ``OfflineDevice`` for an owner."""
        owner_filter = _owner_filter_kwargs(device_id, sub_device_id)
        existing = (
            OfflineDevice.objects.select_related("device", "sub_device__parent")
            .filter(**owner_filter, end_date__isnull=True)
            .first()
        )
        if existing is not None:
            cls.mark_owner_offline(device_id, sub_device_id)
            return existing, False

        try:
            with transaction.atomic():
                event = OfflineDevice.objects.create(
                    **_owner_create_kwargs(device_id, sub_device_id),
                    start_date=start_date,
                    end_date=None,
                    detected_via=detected_via,
                )
        except IntegrityError:
            event = OfflineDevice.objects.select_related(
                "device", "sub_device__parent"
            ).get(**owner_filter, end_date__isnull=True)
            cls.mark_owner_offline(device_id, sub_device_id)
            return event, False

        event = OfflineDevice.objects.select_related(
            "device", "sub_device__parent"
        ).get(pk=event.pk)
        cls.mark_owner_offline(device_id, sub_device_id)
        log_event(
            logger,
            logging.WARNING,
            "device_marked_offline",
            event_id=event.pk,
            owner=event.display_label,
            owner_type=event.owner_type,
            start_date=start_date.isoformat(),
            detected_via=detected_via,
        )
        return event, True

    # ------------------------------------------------------------------
    # Ingestion hooks (online + batch, strictly pre-interpolation)
    # ------------------------------------------------------------------

    @classmethod
    def handle_online_reading(
        cls,
        device_info: Device | SubDevice,
        *,
        seen_at: datetime,
        prev_real_seen_at: datetime | None,
        send_notifications: bool = False,
    ) -> OfflineDevice | None:
        """
        Called after a real online reading is accepted (BEFORE interpolation runs).

        - Closes any open ``OfflineDevice`` with ``end_date = seen_at``.
        - Otherwise, if ``seen_at - prev_real_seen_at > threshold``, creates a
          closed ``OfflineDevice(start_date=prev_real_seen_at, end_date=seen_at)``
          so gaps later filled by interpolation are still recorded accurately.
        """
        config = cls.get_effective_config()
        if not _is_owner_monitored(
            device_info, monitor_test_devices=config.monitor_test_devices
        ):
            return None

        device_id, sub_device_id = _split_owner_ids(device_info)
        owner_filter = _owner_filter_kwargs(device_id, sub_device_id)

        open_event = (
            OfflineDevice.objects.select_related("device", "sub_device__parent")
            .filter(**owner_filter, end_date__isnull=True)
            .first()
        )
        if open_event is not None:
            resolved_end = (
                max(seen_at, open_event.start_date)
                if open_event.start_date is not None
                else seen_at
            )
            open_event.end_date = resolved_end
            open_event.save(update_fields=["end_date", "updated_at"])
            cls.clear_owner_offline(device_id, sub_device_id)
            log_event(
                logger,
                logging.INFO,
                "device_recovered_online",
                event_id=open_event.pk,
                owner=open_event.display_label,
                start_date=open_event.start_date.isoformat()
                if open_event.start_date
                else "-",
                end_date=resolved_end.isoformat(),
                duration=_format_duration(open_event.duration),
            )
            if (
                send_notifications
                and open_event.notified_admin
                and not open_event.recovery_notified
            ):
                cls._send_recovery_notification(open_event, config=config)
            return open_event

        cls.clear_owner_offline(device_id, sub_device_id)

        if (
            prev_real_seen_at is not None
            and (seen_at - prev_real_seen_at) > config.threshold
        ):
            return cls._record_closed_gap_if_missing(
                device_id=device_id,
                sub_device_id=sub_device_id,
                start_date=prev_real_seen_at,
                end_date=seen_at,
                detected_via=OfflineDevice.DetectionSource.ONLINE_INGESTION,
            )
        return None

    @classmethod
    def handle_batch_readings(
        cls,
        device_info: Device | SubDevice,
        *,
        timestamps: Iterable[datetime],
        prev_real_seen_at: datetime | None,
        received_at: datetime | None = None,
        send_notifications: bool = False,
    ) -> dict[str, Any]:
        """
        Reconcile offline state when a batch of real (``is_interpolated=False``)
        readings arrives:
        1. Close an open ``OfflineDevice`` if the batch brings the device back online.
        2. Record any internal ``> threshold`` real gaps in the batch timestamps.
        """
        config = cls.get_effective_config()
        if not _is_owner_monitored(
            device_info, monitor_test_devices=config.monitor_test_devices
        ):
            return {"closed_event": None, "recorded_gaps": 0}

        sorted_ts = sorted(set(timestamps))
        if not sorted_ts:
            return {"closed_event": None, "recorded_gaps": 0}

        now = received_at or timezone.now()
        device_id, sub_device_id = _split_owner_ids(device_info)
        owner_filter = _owner_filter_kwargs(device_id, sub_device_id)

        closed_event = None
        open_event = (
            OfflineDevice.objects.select_related("device", "sub_device__parent")
            .filter(**owner_filter, end_date__isnull=True)
            .first()
        )
        if open_event is not None:
            latest_ts = sorted_ts[-1]
            # Close the open outage if the batch has fresh readings (within threshold of now)
            if (now - latest_ts) <= config.threshold:
                after_start = [
                    ts
                    for ts in sorted_ts
                    if open_event.start_date is None or ts > open_event.start_date
                ]
                # If earlier batches already advanced LatestData past open_event.start_date,
                # this final batch completes a multi-batch buffered recovery rather than
                # marking a real gap starting at open_event.start_date.
                has_earlier_backfill = (
                    prev_real_seen_at is not None
                    and open_event.start_date is not None
                    and prev_real_seen_at > open_event.start_date
                )
                if (
                    not has_earlier_backfill
                    and after_start
                    and open_event.start_date is not None
                    and (after_start[0] - open_event.start_date) > config.threshold
                ):
                    open_event.end_date = after_start[0]
                else:
                    open_event.end_date = (
                        max(now, open_event.start_date)
                        if open_event.start_date is not None
                        else now
                    )
                    note = "Connectivity restored; buffered batch backfilled gap."
                    open_event.notes = (
                        f"{open_event.notes}\n{note}".strip()
                        if open_event.notes
                        else note
                    )
                open_event.save(update_fields=["end_date", "notes", "updated_at"])
                cls.clear_owner_offline(device_id, sub_device_id)
                closed_event = open_event
                log_event(
                    logger,
                    logging.INFO,
                    "device_recovered_batch",
                    event_id=open_event.pk,
                    owner=open_event.display_label,
                    end_date=open_event.end_date.isoformat(),
                    duration=_format_duration(open_event.duration),
                )
                if (
                    send_notifications
                    and open_event.notified_admin
                    and not open_event.recovery_notified
                ):
                    cls._send_recovery_notification(open_event, config=config)

        # Inspect real gaps between consecutive timestamps in this batch
        chain = list(sorted_ts)
        if prev_real_seen_at is not None and prev_real_seen_at < chain[0]:
            chain.insert(0, prev_real_seen_at)

        recorded_gaps = 0
        for prev_ts, curr_ts in zip(chain, chain[1:]):
            if (curr_ts - prev_ts) > config.threshold:
                created = cls._record_closed_gap_if_missing(
                    device_id=device_id,
                    sub_device_id=sub_device_id,
                    start_date=prev_ts,
                    end_date=curr_ts,
                    detected_via=OfflineDevice.DetectionSource.BATCH_INGESTION,
                )
                if created is not None:
                    recorded_gaps += 1

        return {"closed_event": closed_event, "recorded_gaps": recorded_gaps}

    # ------------------------------------------------------------------
    # Periodic LatestData sweep (the core > 1 hour detector)
    # ------------------------------------------------------------------

    @classmethod
    def _query_latest_seen_map(
        cls, *, monitor_test_devices: bool
    ) -> dict[tuple[int | None, int | None], datetime]:
        """
        Return ``{(device_id, sub_device_id): max_created_datetime}`` for every
        monitored ``Device`` (``sub_device_id=None``) and ``SubDevice``
        (``device_id=None``) using strictly ``Granularity.THREE_MINUTE`` rows in
        ``LatestData``.
        """
        allowed_owner_statuses = (
            [DeviceStatus.PRODUCTION, DeviceStatus.TEST]
            if monitor_test_devices
            else [DeviceStatus.PRODUCTION]
        )
        allowed_data_statuses = [DataStatus.PRODUCTION, DataStatus.SUSPICIOUS]
        if monitor_test_devices:
            allowed_data_statuses.append(DataStatus.TEST)

        base_qs = LatestData.objects.filter(
            granularity=Granularity.THREE_MINUTE,
            status__in=allowed_data_statuses,
            created_datetime__isnull=False,
        )

        latest_map: dict[tuple[int | None, int | None], datetime] = {}

        # Main devices
        main_rows = (
            base_qs.filter(
                sub_device__isnull=True,
                device__status__in=allowed_owner_statuses,
            )
            .values("device_id")
            .annotate(last_seen=Max("created_datetime"))
        )
        for row in main_rows:
            latest_map[(row["device_id"], None)] = row["last_seen"]

        # Sub-devices (skip any whose parent device is deactivated)
        sub_rows = (
            base_qs.filter(
                sub_device__isnull=False,
                sub_device__status__in=allowed_owner_statuses,
            )
            .exclude(device__status=DeviceStatus.DEACTIVATED)
            .values("sub_device_id")
            .annotate(last_seen=Max("created_datetime"))
        )
        for row in sub_rows:
            latest_map[(None, row["sub_device_id"])] = row["last_seen"]

        return latest_map

    @classmethod
    def scan_latest_data(
        cls,
        *,
        now: datetime | None = None,
        send_notifications: bool = True,
    ) -> dict[str, int]:
        """
        Scan ``LatestData`` (``Granularity.THREE_MINUTE``) to:
        1. Open ``OfflineDevice`` records for monitored devices/sub-devices silent
           for strictly more than ``offline_threshold_minutes`` (default 60 min).
        2. Send deduplicated offline / reminder notifications.
        3. Auto-close open outages whose owner resumed sending or was deactivated.
        4. Deliver pending recovery emails for events closed by online/batch hooks.
        """
        _refresh_db_connections()
        now = now or timezone.now()
        config = cls.get_effective_config()
        cutoff = now - config.threshold

        latest_map = cls._query_latest_seen_map(
            monitor_test_devices=config.monitor_test_devices
        )

        # Preload all open events in a single query to avoid N+1 lookups during scan.
        open_events = list(
            OfflineDevice.objects.select_related(
                "device", "sub_device__parent"
            ).filter(end_date__isnull=True)
        )
        open_events_by_owner: dict[tuple[int | None, int | None], OfflineDevice] = {
            (
                (None, ev.sub_device_id)
                if ev.sub_device_id
                else (ev.device_id, None)
            ): ev
            for ev in open_events
        }

        opened = 0
        still_offline = 0
        closed = 0
        deactivated_closed = 0
        notified = 0
        recovery_notified = 0

        # 1. Detect & open / remind offline owners
        for owner_key, last_seen in latest_map.items():
            if last_seen < cutoff:
                device_id, sub_device_id = owner_key
                existing = open_events_by_owner.get(owner_key)
                if existing is not None:
                    cls.mark_owner_offline(device_id, sub_device_id)
                    event, created = existing, False
                else:
                    event, created = cls._open_event_for_owner(
                        device_id=device_id,
                        sub_device_id=sub_device_id,
                        start_date=last_seen,
                        detected_via=OfflineDevice.DetectionSource.PERIODIC_SCAN,
                    )
                    open_events_by_owner[owner_key] = event
                if created:
                    opened += 1
                else:
                    still_offline += 1

                if send_notifications and cls._should_send_offline_notification(
                    event, config=config, now=now
                ):
                    is_reminder = event.notified_admin and event.notified_at is not None
                    if cls._send_offline_notification(
                        event,
                        config=config,
                        now=now,
                        is_reminder=is_reminder,
                    ):
                        notified += 1

        # 2. Check previously open OfflineDevice records for recovery / unmonitored status
        for event in open_events:
            owner_key = (
                (None, event.sub_device_id)
                if event.sub_device_id
                else (event.device_id, None)
            )
            if not _is_event_owner_monitored(
                event, monitor_test_devices=config.monitor_test_devices
            ):
                event.end_date = (
                    max(now, event.start_date) if event.start_date else now
                )
                event.recovery_notified = True
                note = (
                    "Auto-closed: device deactivated."
                    if _is_event_owner_deactivated(event)
                    else "Auto-closed: device switched to unmonitored status."
                )
                event.notes = f"{event.notes}\n{note}".strip() if event.notes else note
                event.save(
                    update_fields=[
                        "end_date",
                        "recovery_notified",
                        "notes",
                        "updated_at",
                    ]
                )
                cls.clear_owner_offline(*owner_key)
                deactivated_closed += 1
                continue

            last_seen = latest_map.get(owner_key)
            if last_seen is not None and last_seen >= cutoff:
                event.end_date = (
                    max(last_seen, event.start_date) if event.start_date else last_seen
                )
                event.save(update_fields=["end_date", "updated_at"])
                cls.clear_owner_offline(*owner_key)
                closed += 1
                log_event(
                    logger,
                    logging.INFO,
                    "device_recovered_scan",
                    event_id=event.pk,
                    owner=event.display_label,
                    end_date=event.end_date.isoformat(),
                    duration=_format_duration(event.duration),
                )
                if (
                    send_notifications
                    and event.notified_admin
                    and not event.recovery_notified
                ):
                    if cls._send_recovery_notification(event, config=config):
                        recovery_notified += 1

        # 3. Flush pending recovery emails for events recently closed by ingestion hooks
        if send_notifications:
            pending_recoveries = list(
                OfflineDevice.objects.select_related(
                    "device", "sub_device__parent"
                ).filter(
                    end_date__isnull=False,
                    end_date__gte=now - _RECOVERY_NOTIFICATION_LOOKBACK,
                    notified_admin=True,
                    recovery_notified=False,
                )
            )
            for event in pending_recoveries:
                if cls._send_recovery_notification(event, config=config):
                    recovery_notified += 1

        summary = {
            "opened": opened,
            "still_offline": still_offline,
            "closed": closed,
            "deactivated_closed": deactivated_closed,
            "notified": notified,
            "recovery_notified": recovery_notified,
        }
        log_event(logger, logging.INFO, "offline_scan_completed", **summary)
        return summary

    # ------------------------------------------------------------------
    # Raw pre-interpolation history audit (is_interpolated=False)
    # ------------------------------------------------------------------

    @classmethod
    def reconcile_from_raw_history(
        cls,
        *,
        start: datetime,
        end: datetime | None = None,
        device_codes: Iterable[str] | None = None,
    ) -> dict[str, int]:
        """
        Audit raw hypertables strictly with ``is_interpolated = FALSE`` between
        ``[start, end]`` and record any real ``> threshold`` offline gaps in
        ``OfflineDevice`` (idempotent; skips already recorded intervals).
        """
        _refresh_db_connections()
        config = cls.get_effective_config()
        end = end or timezone.now()
        threshold_seconds = config.threshold.total_seconds()
        codes = list(device_codes) if device_codes else list(DEVICE_REGISTRY.keys())

        allowed_statuses = (
            (DeviceStatus.PRODUCTION, DeviceStatus.TEST)
            if config.monitor_test_devices
            else (DeviceStatus.PRODUCTION,)
        )
        allowed_data_statuses = [DataStatus.PRODUCTION, DataStatus.SUSPICIOUS]
        if config.monitor_test_devices:
            allowed_data_statuses.append(DataStatus.TEST)

        main_lookup = {
            (d.device_type, d.device_id): d.pk
            for d in Device.objects.filter(status__in=allowed_statuses).only(
                "id", "device_type", "device_id"
            )
        }
        sub_lookup = {
            (s.device_type, s.parent.device_type, s.parent.device_id): s.pk
            for s in SubDevice.objects.select_related("parent")
            .filter(status__in=allowed_statuses)
            .exclude(parent__status=DeviceStatus.DEACTIVATED)
            .only("id", "device_type", "parent__device_type", "parent__device_id")
        }

        scanned_tables = 0
        gaps_found = 0
        gaps_created = 0

        for code in codes:
            spec = get_device_spec(code)
            table = connection.ops.quote_name(spec.model._meta.db_table)
            scanned_tables += 1

            if spec.is_sub_device:
                sql = f"""
                    WITH ordered AS (
                        SELECT
                            parent_device_type,
                            parent_device_id,
                            created_datetime,
                            LAG(created_datetime) OVER (
                                PARTITION BY parent_device_type, parent_device_id
                                ORDER BY created_datetime
                            ) AS prev_dt
                        FROM {table}
                        WHERE is_interpolated = FALSE
                          AND status = ANY(%s)
                          AND created_datetime >= %s
                          AND created_datetime <= %s
                    )
                    SELECT parent_device_type, parent_device_id, prev_dt, created_datetime
                    FROM ordered
                    WHERE prev_dt IS NOT NULL
                      AND EXTRACT(EPOCH FROM (created_datetime - prev_dt)) > %s
                    ORDER BY prev_dt ASC;
                """
            else:
                sql = f"""
                    WITH ordered AS (
                        SELECT
                            device_id,
                            created_datetime,
                            LAG(created_datetime) OVER (
                                PARTITION BY device_id
                                ORDER BY created_datetime
                            ) AS prev_dt
                        FROM {table}
                        WHERE is_interpolated = FALSE
                          AND status = ANY(%s)
                          AND created_datetime >= %s
                          AND created_datetime <= %s
                    )
                    SELECT device_id, prev_dt, created_datetime
                    FROM ordered
                    WHERE prev_dt IS NOT NULL
                      AND EXTRACT(EPOCH FROM (created_datetime - prev_dt)) > %s
                    ORDER BY prev_dt ASC;
                """

            with connection.cursor() as cursor:
                cursor.execute(sql, [allowed_data_statuses, start, end, threshold_seconds])
                rows = cursor.fetchall()

            for row in rows:
                if spec.is_sub_device:
                    parent_type, parent_id, prev_dt, curr_dt = row
                    sub_pk = sub_lookup.get((spec.code, parent_type, parent_id))
                    if sub_pk is None:
                        continue
                    device_pk, sub_device_pk = None, sub_pk
                else:
                    dev_id, prev_dt, curr_dt = row
                    dev_pk = main_lookup.get((spec.code, dev_id))
                    if dev_pk is None:
                        continue
                    device_pk, sub_device_pk = dev_pk, None

                gaps_found += 1
                created = cls._record_closed_gap_if_missing(
                    device_id=device_pk,
                    sub_device_id=sub_device_pk,
                    start_date=prev_dt,
                    end_date=curr_dt,
                    detected_via=OfflineDevice.DetectionSource.HISTORY_RECONCILE,
                )
                if created is not None:
                    gaps_created += 1

        return {
            "scanned_tables": scanned_tables,
            "gaps_found": gaps_found,
            "gaps_created": gaps_created,
        }

    # ------------------------------------------------------------------
    # Deduplicated email notification helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _should_send_offline_notification(
        event: OfflineDevice,
        *,
        config: EffectiveOfflineConfig,
        now: datetime,
    ) -> bool:
        if not config.email_enabled:
            return False
        if not event.notified_admin:
            return True
        if config.reminder_interval_hours > 0 and event.notified_at is not None:
            return (now - event.notified_at) >= timedelta(
                hours=config.reminder_interval_hours
            )
        return False

    @classmethod
    def _resolve_recipients_for_event(
        cls,
        event: OfflineDevice,
        *,
        config: EffectiveOfflineConfig,
    ) -> list[str]:
        """
        Resolve outage alert recipients strictly for internal monitoring staff
        (configured ops recipients + active members of the ``monitoring`` group),
        never historical-data station customers.
        """
        from django.contrib.auth import get_user_model

        emails: list[str] = list(config.recipients)
        UserModel = get_user_model()
        monitoring_emails = (
            UserModel.objects.filter(
                is_active=True,
                groups__name__iexact=MONITORING_GROUP_NAME,
            )
            .exclude(email="")
            .values_list("email", flat=True)
            .distinct()
        )
        for addr in monitoring_emails:
            cleaned = addr.strip()
            if cleaned and cleaned not in emails:
                emails.append(cleaned)
        return emails

    @classmethod
    def _send_offline_notification(
        cls,
        event: OfflineDevice,
        *,
        config: EffectiveOfflineConfig,
        now: datetime,
        is_reminder: bool = False,
    ) -> bool:
        recipients = cls._resolve_recipients_for_event(event, config=config)
        if not recipients:
            return False

        elapsed = _format_duration(
            (now - event.start_date) if event.start_date else timedelta(0)
        )
        tag = "STILL OFFLINE" if is_reminder else "OFFLINE"
        subject = f"[Device Alert][{tag}] {event.display_label} (offline for {elapsed})"
        start_local = (
            timezone.localtime(event.start_date).strftime("%Y-%m-%d %H:%M:%S %Z")
            if event.start_date
            else "-"
        )
        parent_or_dev = (
            event.sub_device.parent
            if event.sub_device_id and event.sub_device
            else event.device
        )
        location = ", ".join(
            part
            for part in (
                getattr(parent_or_dev, "station_name", None),
                getattr(parent_or_dev, "city", None),
                getattr(parent_or_dev, "province", None),
            )
            if part
        ) or "-"

        body = "\n".join(
            [
                (
                    "Device is STILL offline."
                    if is_reminder
                    else "A monitored device has gone offline."
                ),
                "",
                f"Device          : {event.display_label}",
                f"Owner Type      : {event.owner_type}",
                f"Location        : {location}",
                f"Last Real Data  : {start_local}",
                f"Offline Duration: {elapsed}",
                f"Threshold       : {config.threshold_minutes} minutes",
                f"Detected Via    : {event.get_detected_via_display()}",
            ]
        )

        from_email = getattr(settings, "SERVER_EMAIL", None) or getattr(
            settings, "DEFAULT_FROM_EMAIL", "noreply@localhost"
        )
        try:
            send_mail(
                subject=subject,
                message=body,
                from_email=from_email,
                recipient_list=recipients,
                fail_silently=False,
            )
            event.notified_admin = True
            event.notified_at = now
            event.save(update_fields=["notified_admin", "notified_at", "updated_at"])
            log_event(
                logger,
                logging.WARNING,
                "offline_email_sent",
                event_id=event.pk,
                owner=event.display_label,
                is_reminder=is_reminder,
                recipients=",".join(recipients),
            )
            return True
        except Exception as exc:
            log_event(
                logger,
                logging.ERROR,
                "offline_email_failed",
                event_id=event.pk,
                owner=event.display_label,
                detail=str(exc),
            )
            return False

    @classmethod
    def _send_recovery_notification(
        cls,
        event: OfflineDevice,
        *,
        config: EffectiveOfflineConfig,
    ) -> bool:
        if not config.email_enabled or not config.notify_on_recovery:
            event.recovery_notified = True
            event.save(update_fields=["recovery_notified", "updated_at"])
            return False

        recipients = cls._resolve_recipients_for_event(event, config=config)
        if not recipients:
            return False

        duration_str = _format_duration(event.duration)
        subject = (
            f"[Device Alert][RECOVERED] {event.display_label} "
            f"(was offline for {duration_str})"
        )
        start_local = (
            timezone.localtime(event.start_date).strftime("%Y-%m-%d %H:%M:%S %Z")
            if event.start_date
            else "-"
        )
        end_local = (
            timezone.localtime(event.end_date).strftime("%Y-%m-%d %H:%M:%S %Z")
            if event.end_date
            else "-"
        )
        body = "\n".join(
            [
                "A previously offline device is back online.",
                "",
                f"Device          : {event.display_label}",
                f"Owner Type      : {event.owner_type}",
                f"Offline Since   : {start_local}",
                f"Back Online At  : {end_local}",
                f"Total Downtime  : {duration_str}",
            ]
        )

        from_email = getattr(settings, "SERVER_EMAIL", None) or getattr(
            settings, "DEFAULT_FROM_EMAIL", "noreply@localhost"
        )
        try:
            send_mail(
                subject=subject,
                message=body,
                from_email=from_email,
                recipient_list=recipients,
                fail_silently=False,
            )
            event.recovery_notified = True
            event.save(update_fields=["recovery_notified", "updated_at"])
            log_event(
                logger,
                logging.INFO,
                "offline_recovery_email_sent",
                event_id=event.pk,
                owner=event.display_label,
                recipients=",".join(recipients),
            )
            return True
        except Exception as exc:
            log_event(
                logger,
                logging.ERROR,
                "offline_recovery_email_failed",
                event_id=event.pk,
                owner=event.display_label,
                detail=str(exc),
            )
            return False

    # ------------------------------------------------------------------
    # Panel-ready query, notification & acknowledgement facade
    # ------------------------------------------------------------------

    @staticmethod
    def _is_monitoring_member(user: Any) -> bool:
        if user is None:
            return True
        if not getattr(user, "is_authenticated", False) or not getattr(
            user, "is_active", False
        ):
            return False
        if getattr(user, "is_superuser", False) or getattr(user, "is_staff", False):
            return True
        return user.groups.filter(name__iexact=MONITORING_GROUP_NAME).exists()

    @classmethod
    def _filter_queryset_for_user(
        cls, qs: QuerySet[OfflineDevice], user: Any
    ) -> QuerySet[OfflineDevice]:
        """
        Offline alerts/banners are visible only to internal monitoring team
        members (superuser, staff, or ``monitoring`` group), never to external
        historical-data users.
        """
        if cls._is_monitoring_member(user):
            return qs
        return qs.none()

    @classmethod
    def list_offline_events(
        cls,
        *,
        user: Any = None,
        status: str = "all",
        owner_type: str | None = None,
        device_type: str | None = None,
        device_id: int | None = None,
        acknowledged: bool | None = None,
        start_from: datetime | None = None,
        start_to: datetime | None = None,
        sync_live: bool = False,
    ) -> QuerySet[OfflineDevice]:
        """
        Return a filtered ``OfflineDevice`` queryset ready for panel tables/APIs.
        Pass ``sync_live=True`` when opening the Offline Devices page to reflect
        any device that crossed the 1-hour threshold since the last Celery sweep.
        """
        if sync_live:
            cls.scan_latest_data(send_notifications=False)

        qs = OfflineDevice.objects.select_related(
            "device",
            "sub_device__parent",
            "acknowledged_by",
        )
        qs = cls._filter_queryset_for_user(qs, user)

        if status == "ongoing":
            qs = qs.filter(end_date__isnull=True)
        elif status == "resolved":
            qs = qs.filter(end_date__isnull=False)

        if owner_type == "device":
            qs = qs.filter(device__isnull=False, sub_device__isnull=True)
        elif owner_type == "sub_device":
            qs = qs.filter(sub_device__isnull=False, device__isnull=True)

        if device_type:
            qs = qs.filter(
                Q(device__device_type=device_type)
                | Q(sub_device__device_type=device_type)
                | Q(sub_device__parent__device_type=device_type)
            )

        if device_id is not None:
            qs = qs.filter(
                Q(device__device_id=device_id)
                | Q(sub_device__parent__device_id=device_id)
            )

        if acknowledged is True:
            qs = qs.filter(acknowledged_at__isnull=False)
        elif acknowledged is False:
            qs = qs.filter(acknowledged_at__isnull=True)

        if start_from is not None:
            qs = qs.filter(start_date__gte=start_from)
        if start_to is not None:
            qs = qs.filter(start_date__lte=start_to)

        return qs.order_by("-start_date", "-id")

    @staticmethod
    def serialize_event(
        event: OfflineDevice, *, now: datetime | None = None
    ) -> dict[str, Any]:
        now = now or timezone.now()
        duration = (
            max((event.end_date or now) - event.start_date, timedelta(0))
            if event.start_date
            else None
        )
        if event.sub_device_id and event.sub_device is not None:
            parent = event.sub_device.parent
            device_type = event.sub_device.device_type
            parent_device_type = parent.device_type
            logical_device_id = parent.device_id
            station_name = parent.station_name
            city = parent.city
            province = parent.province
        else:
            dev = event.device
            device_type = dev.device_type if dev else None
            parent_device_type = None
            logical_device_id = dev.device_id if dev else None
            station_name = dev.station_name if dev else None
            city = dev.city if dev else None
            province = dev.province if dev else None

        return {
            "id": event.pk,
            "owner_type": event.owner_type,
            "label": event.display_label,
            "device_pk": event.device_id,
            "sub_device_pk": event.sub_device_id,
            "device_type": device_type,
            "parent_device_type": parent_device_type,
            "device_id": logical_device_id,
            "station_name": station_name,
            "city": city,
            "province": province,
            "start_date": event.start_date.isoformat() if event.start_date else None,
            "end_date": event.end_date.isoformat() if event.end_date else None,
            "is_ongoing": event.is_ongoing,
            "duration_seconds": int(duration.total_seconds())
            if duration is not None
            else None,
            "duration_display": _format_duration(duration),
            "detected_via": event.detected_via,
            "notified_admin": event.notified_admin,
            "notified_at": event.notified_at.isoformat() if event.notified_at else None,
            "recovery_notified": event.recovery_notified,
            "num_sms": event.num_sms,
            "acknowledged": event.is_acknowledged,
            "acknowledged_at": event.acknowledged_at.isoformat()
            if event.acknowledged_at
            else None,
            "notes": event.notes,
        }

    @classmethod
    def get_panel_notifications(
        cls,
        *,
        user: Any = None,
        sync_live: bool = True,
        limit: int = 50,
    ) -> dict[str, Any]:
        """
        Return the live notification payload for a panel bell/badge or offline page.
        """
        now = timezone.now()
        config = cls.get_effective_config()
        ongoing_qs = cls.list_offline_events(
            user=user,
            status="ongoing",
            sync_live=sync_live,
        )
        active_count = ongoing_qs.count()
        unack_count = ongoing_qs.filter(acknowledged_at__isnull=True).count()
        items = [cls.serialize_event(ev, now=now) for ev in ongoing_qs[:limit]]
        return {
            "active_offline_count": active_count,
            "unacknowledged_count": unack_count,
            "threshold_minutes": config.threshold_minutes,
            "checked_at": now.isoformat(),
            "items": items,
        }

    @classmethod
    def acknowledge(
        cls,
        event_id: int,
        *,
        user: Any = None,
        notes: str | None = None,
    ) -> OfflineDevice:
        event = OfflineDevice.objects.select_related(
            "device", "sub_device__parent"
        ).get(pk=event_id)
        event.acknowledged_at = timezone.now()
        if user is not None and getattr(user, "is_authenticated", False):
            event.acknowledged_by = user
        if notes is not None:
            event.notes = notes
        event.save(
            update_fields=["acknowledged_at", "acknowledged_by", "notes", "updated_at"]
        )
        return event
