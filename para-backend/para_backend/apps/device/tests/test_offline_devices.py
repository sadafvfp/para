from datetime import timedelta

from django.conf import settings as django_settings
from django.contrib.auth.models import Group
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.utils import timezone
import pytest
from rest_framework.test import APIClient

from para_backend.apps.accounts.models import User
from para_backend.apps.device.models import (
    DataStatus,
    Device,
    DeviceStatus,
    DeviceType,
    Granularity,
    Kit,
    LatestData,
    OfflineAlertConfig,
    OfflineDevice,
    OSPM,
    SAPA,
    SubDevice,
    SubDeviceType,
)
from para_backend.apps.device.access_control import StationAccessService
from para_backend.apps.device.offline_monitoring import (
    MONITORING_GROUP_NAME,
    OfflineDeviceService,
)
from para_backend.apps.device.tasks import detect_offline_devices, history_data_store


@pytest.fixture(autouse=True)
def _reset_cache_and_mail():
    cache.clear()
    mail.outbox.clear()
    yield
    cache.clear()
    mail.outbox.clear()


def _configure_offline_settings(settings):
    settings.OFFLINE_DEVICE_THRESHOLD_MINUTES = 60
    settings.OFFLINE_DEVICE_EMAIL_ALERTS_ENABLED = True
    settings.OFFLINE_DEVICE_ALERT_RECIPIENTS = ["ops@example.com"]
    settings.OFFLINE_DEVICE_ALERT_ON_RECOVERY = True
    settings.OFFLINE_DEVICE_ALERT_REMINDER_HOURS = 0
    settings.OFFLINE_DEVICE_MONITOR_TEST_DEVICES = False


def _make_device(
    device_id,
    *,
    device_type=DeviceType.SAPA,
    status=DeviceStatus.PRODUCTION,
    interpolate=True,
):
    return Device.objects.create(
        device_id=device_id,
        device_type=device_type,
        status=status,
        station_name=f"Station-{device_type}-{device_id}",
        city="Shiraz",
        province="Fars",
        interpolate=interpolate,
    )


def _make_sub_device(parent, *, sub_type=SubDeviceType.KIT, status=DeviceStatus.PRODUCTION):
    return SubDevice.objects.create(
        parent=parent,
        device_type=sub_type,
        status=status,
    )


# ---------------------------------------------------------------------------
# 1. Model constraints: XOR owner, end >= start, single open outage per owner
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_offline_device_enforces_exactly_one_owner_and_valid_window():
    dev = _make_device(1001)
    sub = _make_sub_device(dev)
    now = timezone.now()

    # Neither owner -> ValidationError & DB CheckConstraint
    with pytest.raises(ValidationError):
        OfflineDevice(start_date=now).full_clean()
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            OfflineDevice.objects.create(start_date=now)

    # Both owners -> ValidationError & DB CheckConstraint
    with pytest.raises(ValidationError):
        OfflineDevice(device=dev, sub_device=sub, start_date=now).full_clean()
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            OfflineDevice.objects.create(device=dev, sub_device=sub, start_date=now)

    # end_date < start_date -> ValidationError & DB CheckConstraint
    with pytest.raises(ValidationError):
        OfflineDevice(
            device=dev, start_date=now, end_date=now - timedelta(minutes=10)
        ).full_clean()
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            OfflineDevice.objects.create(
                device=dev, start_date=now, end_date=now - timedelta(minutes=10)
            )

    # Duplicate open outage for same Device or SubDevice blocked by partial UniqueConstraint
    OfflineDevice.objects.create(device=dev, start_date=now - timedelta(hours=2))
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            OfflineDevice.objects.create(device=dev, start_date=now - timedelta(hours=1))

    OfflineDevice.objects.create(sub_device=sub, start_date=now - timedelta(hours=2))
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            OfflineDevice.objects.create(sub_device=sub, start_date=now - timedelta(hours=1))

    # Closed historical outages can coexist with an open outage
    OfflineDevice.objects.create(
        device=dev,
        start_date=now - timedelta(days=2),
        end_date=now - timedelta(days=2) + timedelta(hours=3),
    )
    assert OfflineDevice.objects.filter(device=dev).count() == 2


# ---------------------------------------------------------------------------
# 2. LatestData periodic scan (> 1 hour threshold, main + sub, statuses)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_scan_latest_data_strict_one_hour_threshold_and_owner_filtering(settings):
    _configure_offline_settings(settings)
    now = timezone.now().replace(microsecond=0)

    dev_fresh = _make_device(2001)  # 59m ago -> online
    dev_exact = _make_device(2002)  # exactly 60m ago -> NOT > 1h -> online
    dev_offline = _make_device(2003)  # 61m ago -> OFFLINE
    dev_suspicious_alive = _make_device(2004)  # PROD 2h ago, SUSPICIOUS 5m ago -> online
    dev_test = _make_device(2005, status=DeviceStatus.TEST)  # TEST ignored by default
    dev_deactivated = _make_device(2006, status=DeviceStatus.DEACTIVATED)

    sub_offline = _make_sub_device(dev_fresh, sub_type=SubDeviceType.KIT)  # 90m ago -> OFFLINE
    sub_deact_parent = _make_sub_device(dev_deactivated, sub_type=SubDeviceType.KIT)

    LatestData.objects.bulk_create(
        [
            LatestData(
                device=dev_fresh,
                status=DataStatus.PRODUCTION,
                granularity=Granularity.THREE_MINUTE,
                created_datetime=now - timedelta(minutes=59),
                data={"pm10": 10},
            ),
            LatestData(
                device=dev_exact,
                status=DataStatus.PRODUCTION,
                granularity=Granularity.THREE_MINUTE,
                created_datetime=now - timedelta(minutes=60),
                data={"pm10": 10},
            ),
            LatestData(
                device=dev_offline,
                status=DataStatus.PRODUCTION,
                granularity=Granularity.THREE_MINUTE,
                created_datetime=now - timedelta(minutes=61),
                data={"pm10": 10},
            ),
            LatestData(
                device=dev_suspicious_alive,
                status=DataStatus.PRODUCTION,
                granularity=Granularity.THREE_MINUTE,
                created_datetime=now - timedelta(hours=2),
                data={"pm10": 10},
            ),
            LatestData(
                device=dev_suspicious_alive,
                status=DataStatus.SUSPICIOUS,
                granularity=Granularity.THREE_MINUTE,
                created_datetime=now - timedelta(minutes=5),
                data={"pm10": 5000, "error_code": 3},
            ),
            LatestData(
                device=dev_test,
                status=DataStatus.TEST,
                granularity=Granularity.THREE_MINUTE,
                created_datetime=now - timedelta(hours=3),
                data={"pm10": 10},
            ),
            LatestData(
                device=dev_deactivated,
                status=DataStatus.PRODUCTION,
                granularity=Granularity.THREE_MINUTE,
                created_datetime=now - timedelta(hours=3),
                data={"pm10": 10},
            ),
            LatestData(
                device=dev_fresh,
                sub_device=sub_offline,
                status=DataStatus.PRODUCTION,
                granularity=Granularity.THREE_MINUTE,
                created_datetime=now - timedelta(minutes=90),
                data={"spl": 55},
            ),
            LatestData(
                device=dev_deactivated,
                sub_device=sub_deact_parent,
                status=DataStatus.PRODUCTION,
                granularity=Granularity.THREE_MINUTE,
                created_datetime=now - timedelta(hours=3),
                data={"spl": 55},
            ),
            # Aggregate granularities must NOT affect online/offline detection
            LatestData(
                device=dev_offline,
                status=DataStatus.PRODUCTION,
                granularity=Granularity.HOURLY,
                created_datetime=now - timedelta(minutes=5),
                data={"pm10": 10},
            ),
        ]
    )

    summary = OfflineDeviceService.scan_latest_data(now=now, send_notifications=True)
    assert summary["opened"] == 2
    assert summary["notified"] == 2
    assert len(mail.outbox) == 2

    open_events = list(OfflineDevice.objects.filter(end_date__isnull=True))
    assert len(open_events) == 2

    dev_event = OfflineDevice.objects.get(device=dev_offline, sub_device__isnull=True)
    assert dev_event.start_date == now - timedelta(minutes=61)
    assert dev_event.end_date is None
    assert dev_event.notified_admin is True

    sub_event = OfflineDevice.objects.get(sub_device=sub_offline, device__isnull=True)
    assert sub_event.start_date == now - timedelta(minutes=90)
    assert sub_event.end_date is None
    assert sub_event.notified_admin is True

    # Keep fresh devices alive and re-run scan 10 minutes later -> ZERO duplicate emails
    LatestData.objects.filter(
        device__in=[dev_fresh, dev_exact],
        sub_device__isnull=True,
        granularity=Granularity.THREE_MINUTE,
    ).update(created_datetime=now + timedelta(minutes=8))
    summary2 = OfflineDeviceService.scan_latest_data(
        now=now + timedelta(minutes=10), send_notifications=True
    )
    assert summary2["opened"] == 0
    assert summary2["still_offline"] == 2
    assert summary2["notified"] == 0
    assert len(mail.outbox) == 2

    # Deactivating dev_offline auto-closes its open event without recovery spam
    dev_offline.status = DeviceStatus.DEACTIVATED
    dev_offline.save(update_fields=["status"])
    summary3 = OfflineDeviceService.scan_latest_data(
        now=now + timedelta(minutes=15), send_notifications=True
    )
    assert summary3["deactivated_closed"] == 1
    assert len(mail.outbox) == 2
    dev_event.refresh_from_db()
    assert dev_event.end_date is not None
    assert "deactivated" in dev_event.notes.lower()


# ---------------------------------------------------------------------------
# 3. Pre-interpolation detection on online ingestion, batch & raw history
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_online_ingestion_records_real_offline_gap_before_interpolation(mocker, settings):
    _configure_offline_settings(settings)
    client = APIClient()
    dev = _make_device(3001, device_type=DeviceType.SAPA, interpolate=True)

    # Previous real reading was 2 hours ago (> 1h offline AND < 4h interpolation max_gap!)
    prev_dt = (timezone.localtime(timezone.now()) - timedelta(hours=2)).replace(
        second=0, microsecond=0
    )
    LatestData.objects.create(
        device=dev,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.THREE_MINUTE,
        created_datetime=prev_dt,
        data={
            "device_id": 3001,
            "pm10": 20.0,
            "pm25": 10.0,
            "so2": 5.0,
            "no2": 10.0,
            "o3": 15.0,
            "co": 2.0,
            "temperature": 22.0,
            "humidity": 40.0,
        },
    )

    # Run history_data_store synchronously so interpolation actually writes synthetic rows
    mocker.patch(
        "para_backend.apps.api_ingestion.views.base.history_data_store.delay",
        side_effect=lambda *args, **kwargs: history_data_store.run(*args, **kwargs),
    )
    mocker.patch(
        "para_backend.apps.api_ingestion.views.base.forward_reading_to_municipality.delay"
    )

    resp = client.post(
        "/aqs/SAPA/",
        {
            "device_id": 3001,
            "pm10": 40.0,
            "pm25": 20.0,
            "so2": 8.0,
            "no2": 12.0,
            "o3": 18.0,
            "co": 3.0,
            "temperature": 24.0,
            "humidity": 42.0,
            "error_code": 0,
        },
        format="json",
    )
    assert resp.status_code == 200

    # Verify interpolation DID fill synthetic rows in SAPA
    interpolated_count = SAPA.objects.filter(device_id=3001, is_interpolated=True).count()
    assert interpolated_count > 30

    # Yet OfflineDevice STILL captured the real 2-hour outage BEFORE interpolation!
    events = list(OfflineDevice.objects.filter(device=dev))
    assert len(events) == 1
    assert events[0].start_date == prev_dt
    assert events[0].end_date is not None
    assert (events[0].end_date - events[0].start_date) >= timedelta(hours=1, minutes=59)
    assert events[0].detected_via == OfflineDevice.DetectionSource.ONLINE_INGESTION


@pytest.mark.django_db
def test_online_reading_closes_open_offline_event_and_scan_sends_recovery_email(
    mocker, settings
):
    _configure_offline_settings(settings)
    client = APIClient()
    dev = _make_device(3002, device_type=DeviceType.SAPA)
    prev_dt = timezone.now() - timedelta(hours=3)

    LatestData.objects.create(
        device=dev,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.THREE_MINUTE,
        created_datetime=prev_dt,
        data={"device_id": 3002, "pm10": 15.0},
    )

    # Periodic scan opens the outage and sends 1 offline email
    OfflineDeviceService.scan_latest_data(send_notifications=True)
    assert len(mail.outbox) == 1
    assert "[OFFLINE]" in mail.outbox[0].subject
    open_ev = OfflineDevice.objects.get(device=dev, end_date__isnull=True)
    assert open_ev.notified_admin is True
    assert open_ev.recovery_notified is False

    # Device comes back online via HTTP ingestion
    mocker.patch(
        "para_backend.apps.api_ingestion.views.base.history_data_store.delay"
    )
    resp = client.post(
        "/aqs/SAPA/",
        {
            "device_id": 3002,
            "pm10": 25.0,
            "pm25": 11.0,
            "so2": 5.0,
            "no2": 10.0,
            "o3": 15.0,
            "co": 2.0,
            "temperature": 21.0,
            "humidity": 40.0,
            "error_code": 0,
        },
        format="json",
    )
    assert resp.status_code == 200

    # Open event is closed IMMEDIATELY without sending SMTP inline on the HTTP path
    open_ev.refresh_from_db()
    assert open_ev.end_date is not None
    assert OfflineDevice.objects.filter(device=dev).count() == 1
    assert len(mail.outbox) == 1

    # Next periodic scan delivers exactly 1 recovery email
    summary = OfflineDeviceService.scan_latest_data(send_notifications=True)
    assert summary["recovery_notified"] == 1
    assert len(mail.outbox) == 2
    assert "[RECOVERED]" in mail.outbox[1].subject

    # Further scans do not duplicate the recovery email
    OfflineDeviceService.scan_latest_data(send_notifications=True)
    assert len(mail.outbox) == 2


@pytest.mark.django_db
def test_batch_ingestion_records_internal_real_gap_and_closes_open_outage(mocker, settings):
    _configure_offline_settings(settings)
    mocker.patch("para_backend.apps.device.tasks.refresh_continuous_aggregates.delay")
    client = APIClient()
    dev = _make_device(3003, device_type=DeviceType.OSPM)

    now = timezone.localtime(timezone.now()).replace(second=0, microsecond=0)
    floored_now = now.replace(minute=(now.minute // 3) * 3)
    t_old = floored_now - timedelta(hours=5)
    t_gap_end = floored_now - timedelta(hours=2)  # 3-hour real gap from t_old
    t_recent = floored_now - timedelta(minutes=6)  # 1h54m real gap from t_gap_end

    # Simulate an open outage opened earlier at t_old
    OfflineDevice.objects.create(
        device=dev,
        start_date=t_old,
        end_date=None,
        notified_admin=True,
        notified_at=t_old + timedelta(hours=1, minutes=5),
    )

    resp = client.post(
        "/aqs/OSPM/batch/",
        {
            "device_id": 3003,
            "total_batch": 1,
            "batch_id": 1,
            "data_h": [
                {
                    "created_datetime": t_gap_end.isoformat(),
                    "pm10": 20.0,
                    "pm25": 10.0,
                    "temperature": 21.0,
                    "humidity": 40.0,
                },
                {
                    "created_datetime": t_recent.isoformat(),
                    "pm10": 22.0,
                    "pm25": 11.0,
                    "temperature": 21.5,
                    "humidity": 41.0,
                },
            ],
        },
        format="json",
    )
    assert resp.status_code == 200, resp.data

    events = list(OfflineDevice.objects.filter(device=dev).order_by("start_date"))
    # Open outage closed at t_gap_end (3h gap), AND internal 1h54m gap [t_gap_end, t_recent] recorded!
    assert len(events) == 2
    assert events[0].start_date == t_old
    assert events[0].end_date is not None
    assert events[1].start_date == t_gap_end
    assert events[1].end_date is not None
    assert events[1].detected_via == OfflineDevice.DetectionSource.BATCH_INGESTION


@pytest.mark.django_db
def test_reconcile_from_raw_history_ignores_interpolated_rows(settings):
    _configure_offline_settings(settings)
    dev = _make_device(3004, device_type=DeviceType.SAPA)
    sub = _make_sub_device(dev, sub_type=SubDeviceType.KIT)
    base = (timezone.now() - timedelta(hours=6)).replace(minute=0, second=0, microsecond=0)

    # Real rows at base and base+2h30m, with synthetic interpolated rows every 3 min in between
    sapa_rows = [
        SAPA(device_id=3004, created_datetime=base, pm10=10.0, is_interpolated=False),
        SAPA(
            device_id=3004,
            created_datetime=base + timedelta(hours=2, minutes=30),
            pm10=30.0,
            is_interpolated=False,
        ),
    ]
    for step in range(1, 50):
        sapa_rows.append(
            SAPA(
                device_id=3004,
                created_datetime=base + timedelta(minutes=3 * step),
                pm10=20.0,
                is_interpolated=True,
            )
        )
    SAPA.objects.bulk_create(sapa_rows)

    # Sub-device real gap of 2h with interpolated rows in between
    Kit.objects.bulk_create(
        [
            Kit(
                parent_device_id=3004,
                parent_device_type="SAPA",
                created_datetime=base,
                spl=55.0,
                is_interpolated=False,
            ),
            Kit(
                parent_device_id=3004,
                parent_device_type="SAPA",
                created_datetime=base + timedelta(hours=1),
                spl=56.0,
                is_interpolated=True,
            ),
            Kit(
                parent_device_id=3004,
                parent_device_type="SAPA",
                created_datetime=base + timedelta(hours=2),
                spl=58.0,
                is_interpolated=False,
            ),
        ]
    )

    rec = OfflineDeviceService.reconcile_from_raw_history(
        start=base - timedelta(minutes=10),
        end=base + timedelta(hours=4),
        device_codes=["SAPA", "KIT"],
    )
    assert rec["gaps_found"] == 2
    assert rec["gaps_created"] == 2

    dev_ev = OfflineDevice.objects.get(device=dev)
    assert dev_ev.start_date == base
    assert dev_ev.end_date == base + timedelta(hours=2, minutes=30)

    sub_ev = OfflineDevice.objects.get(sub_device=sub)
    assert sub_ev.start_date == base
    assert sub_ev.end_date == base + timedelta(hours=2)

    # Re-running reconciliation is idempotent (0 duplicates)
    rec2 = OfflineDeviceService.reconcile_from_raw_history(
        start=base - timedelta(minutes=10),
        end=base + timedelta(hours=4),
        device_codes=["SAPA", "KIT"],
    )
    assert rec2["gaps_created"] == 0


# ---------------------------------------------------------------------------
# 4. Panel notifications, user scoping, acknowledgement & admin config toggle
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_panel_notifications_live_sync_monitoring_group_scope_and_acknowledge(settings):
    _configure_offline_settings(settings)
    now = timezone.now().replace(microsecond=0)

    admin_user = User.objects.create_user(
        username="admin_op", email="admin@example.com", password="pw", is_staff=True
    )
    monitoring_group = Group.objects.create(name=MONITORING_GROUP_NAME)
    monitoring_user = User.objects.create_user(
        username="monitoring_op", email="monitor@example.com", password="pw"
    )
    monitoring_user.groups.add(monitoring_group)

    customer_user = User.objects.create_user(
        username="station_customer", email="customer@example.com", password="pw"
    )

    dev_owned = _make_device(4001)
    StationAccessService.grant_device(dev_owned, user=customer_user)
    dev_other = _make_device(4002)

    LatestData.objects.create(
        device=dev_owned,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.THREE_MINUTE,
        created_datetime=now - timedelta(hours=2),
        data={"pm10": 10},
    )
    LatestData.objects.create(
        device=dev_other,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.THREE_MINUTE,
        created_datetime=now - timedelta(hours=3),
        data={"pm10": 10},
    )

    # Even before periodic Celery sweep runs, panel notification call syncs live from LatestData!
    admin_payload = OfflineDeviceService.get_panel_notifications(
        user=admin_user, sync_live=True
    )
    assert admin_payload["active_offline_count"] == 2
    assert admin_payload["unacknowledged_count"] == 2
    assert admin_payload["threshold_minutes"] == 60
    assert len(admin_payload["items"]) == 2
    assert len(mail.outbox) == 0  # sync_live in panel read does not trigger emails

    # Internal monitoring group member sees all active offline banner notifications
    monitor_payload = OfflineDeviceService.get_panel_notifications(
        user=monitoring_user, sync_live=False
    )
    assert monitor_payload["active_offline_count"] == 2

    # External historical-data customer sees NO offline notifications even for granted stations
    customer_payload = OfflineDeviceService.get_panel_notifications(
        user=customer_user, sync_live=False
    )
    assert customer_payload["active_offline_count"] == 0
    assert customer_payload["items"] == []

    # Acknowledge one notification -> unacknowledged drops while active stays 2
    ev_id = monitor_payload["items"][0]["id"]
    OfflineDeviceService.acknowledge(
        ev_id, user=admin_user, notes="Power maintenance scheduled"
    )
    after_ack = OfflineDeviceService.get_panel_notifications(
        user=admin_user, sync_live=False
    )
    assert after_ack["active_offline_count"] == 2
    assert after_ack["unacknowledged_count"] == 1
    acked_item = next(i for i in after_ack["items"] if i["id"] == ev_id)
    assert acked_item["acknowledged"] is True
    assert acked_item["notes"] == "Power maintenance scheduled"


@pytest.mark.django_db
def test_offline_alert_config_toggle_monitoring_group_and_reminders(settings):
    _configure_offline_settings(settings)
    now = timezone.now().replace(microsecond=0)

    customer_user = User.objects.create_user(
        username="dev_customer", email="customer@example.com", password="pw"
    )
    monitoring_group = Group.objects.create(name=MONITORING_GROUP_NAME)
    monitoring_user = User.objects.create_user(
        username="monitor_member", email="monitor@example.com", password="pw"
    )
    monitoring_user.groups.add(monitoring_group)

    dev = _make_device(5001)
    StationAccessService.grant_device(dev, user=customer_user)
    LatestData.objects.create(
        device=dev,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.THREE_MINUTE,
        created_datetime=now - timedelta(hours=2),
        data={"pm10": 10},
    )

    # Unchecked email_notifications_enabled -> tracks offline in DB, 0 emails sent
    cfg = OfflineAlertConfig.objects.create(
        offline_threshold_minutes=60,
        email_notifications_enabled=False,
        notify_on_recovery=True,
        reminder_interval_hours=24,
    )
    OfflineDeviceService.scan_latest_data(now=now, send_notifications=True)
    assert len(mail.outbox) == 0
    ev = OfflineDevice.objects.get(device=dev, end_date__isnull=True)
    assert ev.notified_admin is False

    # Re-enable in Admin -> next scan sends ONLY to ops + monitoring group (NEVER station customers)
    cfg.email_notifications_enabled = True
    cfg.save()
    OfflineDeviceService.scan_latest_data(
        now=now + timedelta(minutes=5), send_notifications=True
    )
    assert len(mail.outbox) == 1
    assert set(mail.outbox[0].to) == {"ops@example.com", "monitor@example.com"}
    assert "customer@example.com" not in mail.outbox[0].to

    # 10 hours later -> still no reminder
    OfflineDeviceService.scan_latest_data(
        now=now + timedelta(hours=10), send_notifications=True
    )
    assert len(mail.outbox) == 1

    # 25 hours later -> 1 reminder sent
    OfflineDeviceService.scan_latest_data(
        now=now + timedelta(hours=25), send_notifications=True
    )
    assert len(mail.outbox) == 2
    assert "[STILL OFFLINE]" in mail.outbox[1].subject


@pytest.mark.django_db
def test_celery_task_schedule_and_management_command(settings):
    _configure_offline_settings(settings)
    assert (
        django_settings.CELERY_TASK_ROUTES[
            "para_backend.apps.device.tasks.detect_offline_devices"
        ]["queue"]
        == "ingestion_cagg"
    )
    assert "detect-offline-devices" in django_settings.CELERY_BEAT_SCHEDULE
    assert detect_offline_devices.acks_late is True

    result = detect_offline_devices.run()
    assert isinstance(result, dict)
    assert "opened" in result

    call_command("check_offline_devices", "--no-notify", "--reconcile-days", "1")


@pytest.mark.django_db
def test_scan_auto_closes_open_event_when_device_switched_to_test(settings):
    _configure_offline_settings(settings)
    now = timezone.now().replace(microsecond=0)
    dev = _make_device(6001)
    LatestData.objects.create(
        device=dev,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.THREE_MINUTE,
        created_datetime=now - timedelta(hours=2),
        data={"pm10": 12.0},
    )
    OfflineDeviceService.scan_latest_data(now=now, send_notifications=True)
    ev = OfflineDevice.objects.get(device=dev, end_date__isnull=True)
    assert len(mail.outbox) == 1

    # Switch device to TEST while monitor_test_devices=False -> scan must auto-close it
    dev.status = DeviceStatus.TEST
    dev.save(update_fields=["status"])
    summary = OfflineDeviceService.scan_latest_data(
        now=now + timedelta(minutes=10), send_notifications=True
    )
    assert summary["deactivated_closed"] == 1
    ev.refresh_from_db()
    assert ev.end_date is not None
    assert "unmonitored" in ev.notes.lower()
    assert len(mail.outbox) == 1  # no recovery spam


@pytest.mark.django_db
def test_multi_batch_buffered_recovery_closes_open_outage_at_now(mocker, settings):
    _configure_offline_settings(settings)
    mocker.patch("para_backend.apps.device.tasks.refresh_continuous_aggregates.delay")
    client = APIClient()
    dev = _make_device(6002, device_type=DeviceType.OSPM)

    now = timezone.localtime(timezone.now()).replace(second=0, microsecond=0)
    floored_now = now.replace(minute=(now.minute // 3) * 3)
    outage_start = floored_now - timedelta(hours=4)

    # Open outage at outage_start
    LatestData.objects.create(
        device=dev,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.THREE_MINUTE,
        created_datetime=outage_start,
        data={"device_id": 6002, "pm10": 15.0},
    )
    open_ev = OfflineDevice.objects.create(
        device=dev,
        start_date=outage_start,
        end_date=None,
    )

    # Batch 1 backfills [outage_start + 3m .. outage_start + 2h] (still older than 1h from now)
    batch1_ts = [outage_start + timedelta(minutes=3 * i) for i in range(1, 41)]
    resp1 = client.post(
        "/aqs/OSPM/batch/",
        {
            "device_id": 6002,
            "total_batch": 2,
            "batch_id": 1,
            "data_h": [
                {
                    "created_datetime": ts.isoformat(),
                    "pm10": 18.0,
                    "pm25": 9.0,
                    "temperature": 20.0,
                    "humidity": 40.0,
                }
                for ts in batch1_ts
            ],
        },
        format="json",
    )
    assert resp1.status_code == 200, resp1.data
    open_ev.refresh_from_db()
    assert open_ev.end_date is None  # not fresh yet

    # Batch 2 backfills [outage_start + 2h3m .. floored_now] (fresh!)
    batch2_ts = [outage_start + timedelta(minutes=3 * i) for i in range(41, 81)]
    resp2 = client.post(
        "/aqs/OSPM/batch/",
        {
            "device_id": 6002,
            "total_batch": 2,
            "batch_id": 2,
            "data_h": [
                {
                    "created_datetime": ts.isoformat(),
                    "pm10": 19.0,
                    "pm25": 9.5,
                    "temperature": 20.0,
                    "humidity": 40.0,
                }
                for ts in batch2_ts
            ],
        },
        format="json",
    )
    assert resp2.status_code == 200, resp2.data
    open_ev.refresh_from_db()
    assert open_ev.end_date is not None
    # Must close at connectivity recovery (~now) with backfill note, NOT at start of batch 2!
    assert open_ev.end_date >= batch2_ts[-1]
    assert "buffered batch backfilled" in open_ev.notes.lower()
