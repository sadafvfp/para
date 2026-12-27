"""
Comprehensive tests for the custom superuser Panel API (devices, sub-devices,
offline alerts, municipality alerts, latest data, raw measurement moderation,
groups, group station access, audit logs, ops schedules) and core bug fixes.
"""

from datetime import timedelta

from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.utils import timezone
import pytest
from rest_framework.test import APIClient

from para_backend.apps.accounts.models import AuditLog
from para_backend.apps.aqms.models import (
    AQMSMeasurementGranularity,
    AQMSStation,
    Measurement12h,
)
from para_backend.apps.device.access_control import StationAccessService
from para_backend.apps.device.models import (
    DataStatus,
    Device,
    DeviceCategory,
    DeviceStatus,
    DeviceType,
    Granularity,
    LatestData,
    MunicipalityAlertState,
    OfflineDevice,
    SAPA,
    SubDevice,
    SubDeviceType,
)
from para_backend.apps.export.renderer import build_content_disposition

User = get_user_model()


def _superuser_client():
    su = User.objects.create_superuser(
        username="panel_root", email="root@test.local", password="StrongPassword123!"
    )
    client = APIClient()
    client.force_authenticate(user=su)
    return su, client


@pytest.mark.django_db
@pytest.mark.urls("para_backend.urls.panel")
def test_panel_devices_subdevices_export_and_metadata():
    _, client = _superuser_client()

    # Non-superuser forbidden
    reg = User.objects.create_user(username="non_su", password="StrongPassword123!")
    reg_client = APIClient()
    reg_client.force_authenticate(user=reg)
    assert reg_client.get("/devices/").status_code == 403
    assert reg_client.get("/offline/events/").status_code == 403

    # Metadata
    meta = client.get("/devices/metadata/")
    assert meta.status_code == 200
    assert "SAPA" in meta.json()["specs"]

    # Create Device with calibration_factors
    create_resp = client.post(
        "/devices/",
        {
            "device_type": DeviceType.SAPA,
            "device_id": 701,
            "province": "فارس",
            "city": "شیراز",
            "station_name": "ایستگاه مرکزی",
            "latitude": 29.6,
            "longitude": 52.5,
            "status": DeviceStatus.PRODUCTION,
            "interpolate": True,
            "forwards_to_municipality": True,
            "calibration_factors": {"pm10": {"operation": "*", "value": 1.2}},
        },
        format="json",
    )
    assert create_resp.status_code == 201, create_resp.content
    dev_pk = create_resp.json()["id"]
    assert create_resp.json()["category"] == DeviceCategory.AIR
    assert AuditLog.objects.filter(action="CREATE", object_id=str(dev_pk)).exists()

    # Invalid HTML rejected without needing nh3
    bad_html = client.post(
        "/devices/",
        {
            "device_type": DeviceType.OSPM,
            "device_id": 702,
            "province": "<b>Bad</b>",
            "city": "Tehran",
            "station_name": "Test",
            "status": DeviceStatus.PRODUCTION,
        },
        format="json",
    )
    assert bad_html.status_code == 400

    # Create SubDevice
    sub_resp = client.post(
        "/sub-devices/",
        {
            "device_type": SubDeviceType.KIT,
            "parent": dev_pk,
            "status": DeviceStatus.PRODUCTION,
        },
        format="json",
    )
    assert sub_resp.status_code == 201
    sub_pk = sub_resp.json()["id"]

    # Deleting Device referenced by SubDevice returns 409 Conflict
    assert client.delete(f"/devices/{dev_pk}/").status_code == 409

    # Export devices Excel with selected columns
    exp = client.get("/devices/export/?columns=device_type,device_id,station_name")
    assert exp.status_code == 200
    assert exp.content[:2] == b"PK"

    # Delete SubDevice then Device cleanly
    assert client.delete(f"/sub-devices/{sub_pk}/").status_code == 204
    assert client.delete(f"/devices/{dev_pk}/").status_code == 204


@pytest.mark.django_db
@pytest.mark.urls("para_backend.urls.panel")
def test_panel_offline_and_municipality_alerts_and_latest_data_and_measurements(mocker):
    _, client = _superuser_client()
    dev = Device.objects.create(
        device_type=DeviceType.SAPA,
        device_id=711,
        province="تهران",
        city="تهران",
        station_name="آزادی",
        status=DeviceStatus.PRODUCTION,
    )

    # Offline config GET/PUT
    cfg_resp = client.put(
        "/offline/config/",
        {
            "offline_threshold_minutes": 45,
            "email_notifications_enabled": False,
            "notify_on_recovery": True,
            "recipients": "ops@test.local",
            "reminder_interval_hours": 12,
            "monitor_test_devices": False,
        },
        format="json",
    )
    assert cfg_resp.status_code == 200
    assert cfg_resp.json()["offline_threshold_minutes"] == 45

    ev = OfflineDevice.objects.create(
        device=dev,
        start_date=timezone.now() - timedelta(hours=3),
    )
    notif = client.get("/offline/notifications/?sync_live=false")
    assert notif.status_code == 200
    assert notif.json()["active_offline_count"] == 1
    assert notif.json()["unacknowledged_count"] == 1

    ack = client.post(
        f"/offline/events/{ev.pk}/acknowledge/",
        {"notes": "Technician dispatched"},
        format="json",
    )
    assert ack.status_code == 200
    assert ack.json()["acknowledged"] is True
    assert ack.json()["notes"] == "Technician dispatched"

    off_exp = client.get("/offline/events/export/")
    assert off_exp.status_code == 200
    assert off_exp.content[:2] == b"PK"

    # Municipality alert config + incident resolve/mute
    m_cfg = client.put(
        "/municipality-alerts/config/",
        {
            "email_notifications_enabled": True,
            "notify_on_recovery": True,
            "recipients": "muni@test.local",
            "reminder_interval_hours": 6,
        },
        format="json",
    )
    assert m_cfg.status_code == 200

    inc = MunicipalityAlertState.objects.create(
        fingerprint="http:503:SAPA",
        status=MunicipalityAlertState.Status.OPEN,
        stage="http",
        category="server_error",
        status_code=503,
        device_type="SAPA",
        last_device_id=711,
        first_seen_at=timezone.now() - timedelta(minutes=20),
        last_seen_at=timezone.now(),
    )
    assert client.post(f"/municipality-alerts/incidents/{inc.pk}/mute/").json()["mute_email"] is True
    res_inc = client.post(f"/municipality-alerts/incidents/{inc.pk}/resolve/")
    assert res_inc.status_code == 200
    assert res_inc.json()["status"] == MunicipalityAlertState.Status.RESOLVED

    # LatestData inspection across TEST & PRODUCTION
    ld = LatestData.objects.create(
        device=dev,
        status=DataStatus.TEST,
        granularity=Granularity.THREE_MINUTE,
        created_datetime=timezone.now(),
        data={"pm10": 55.0, "pm25": 22.0},
    )
    ld_list = client.get("/latest-data/?status=1")
    assert ld_list.status_code == 200
    assert ld_list.json()["count"] == 1
    assert client.delete(f"/latest-data/{ld.pk}/").status_code == 204

    # Raw measurement create / list / PUT edit / delete (triggers CAGG refresh mock)
    refresh_mock = mocker.patch(
        "para_backend.apps.api_panel.views.device.refresh_continuous_aggregates.delay"
    )
    ts = timezone.now().replace(minute=0, second=0, microsecond=0) - timedelta(hours=2)
    m_create = client.post(
        f"/measurements/sapa/{dev.device_id}/",
        {"created_datetime": ts.isoformat(), "status": DataStatus.TEST, "pm10": 80.5, "pm25": 31.2},
        format="json",
    )
    assert m_create.status_code == 201
    assert refresh_mock.call_count == 1

    m_list = client.get(f"/measurements/sapa/{dev.device_id}/?status=1")
    assert m_list.status_code == 200
    assert m_list.json()["count"] == 1

    m_edit = client.put(
        f"/measurements/sapa/{dev.device_id}/{ts.isoformat()}/",
        {"pm10": 75.0, "status": DataStatus.PRODUCTION},
        format="json",
    )
    assert m_edit.status_code == 200
    assert m_edit.json()["pm10"] == 75.0
    assert m_edit.json()["status"] == DataStatus.PRODUCTION

    assert (
        client.delete(f"/measurements/sapa/{dev.device_id}/{ts.isoformat()}/").status_code
        == 204
    )
    assert SAPA.objects.filter(device_id=dev.device_id, created_datetime=ts).count() == 0

    # Ops schedules endpoint
    sched = client.get("/ops/schedules/")
    assert sched.status_code == 200
    assert sched.json()["count"] >= 1


@pytest.mark.django_db
@pytest.mark.urls("para_backend.urls.panel")
def test_accounts_groups_group_access_audit_logs_and_bug_fixes():
    _, client = _superuser_client()
    dev = Device.objects.create(
        device_type=DeviceType.SAPA,
        device_id=721,
        province="تهران",
        city="تهران",
        station_name="تست گروه",
        status=DeviceStatus.PRODUCTION,
    )
    member = User.objects.create_user(username="grp.member", password="StrongPassword123!")

    # Create Group with member + station access grant
    grp_resp = client.post(
        "/accounts/groups/",
        {
            "name": "monitoring",
            "member_uuids": [str(member.uuid)],
            "access": {"all_stations": False, "categories": [DeviceCategory.AIR]},
        },
        format="json",
    )
    assert grp_resp.status_code == 201
    grp_id = grp_resp.json()["id"]
    assert grp_resp.json()["members_count"] == 1
    assert grp_resp.json()["access_summary"]["categories"] == ["air"]
    assert StationAccessService.can_access_device(member, dev) is True

    # Add explicit grant to group & revoke it
    g_add = client.post(
        f"/accounts/groups/{grp_id}/access/grants/",
        {"scope": "device", "device_id": dev.pk},
        format="json",
    )
    assert g_add.status_code == 201
    grant_id = g_add.json()["grant_id"]
    g_del = client.delete(f"/accounts/groups/{grp_id}/access/grants/{grant_id}/")
    assert g_del.status_code == 200

    # Audit log viewer & permissions list
    audits = client.get("/accounts/audit-logs/")
    assert audits.status_code == 200
    assert audits.json()["count"] >= 1

    perms = client.get("/accounts/permissions/?app_label=device")
    assert perms.status_code == 200
    assert perms.json()["count"] >= 1

    # /robots.txt no longer 500s
    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    assert b"Disallow: /" in robots.content

    # Persian Excel filename Content-Disposition is strictly latin-1 safe
    cd = build_content_disposition("لردگان-تهران-خوزستان.xlsx")
    cd.encode("latin-1")
    assert "filename*=UTF-8''" in cd

    # AQMS scraped Excel export works with Persian station name
    st = AQMSStation.objects.create(
        station_name="پاکدشت",
        state_name="تهران",
        station_name_en="Pakdasht",
        state_name_en="Tehran",
    )
    ts = timezone.now().replace(minute=0, second=0, microsecond=0) - timedelta(hours=2)
    Measurement12h.objects.create(
        created_datetime=ts, station=st, pm10_aqi=88.0, pm25_aqi=102.0, aqi=102.0, pollutant="PM2.5"
    )
    aqms_exp = client.get(
        "/aqms/measurements/export/",
        {
            "station_id": st.pk,
            "granularity": int(AQMSMeasurementGranularity.TWELVE_HOURS),
            "start_date": (ts - timedelta(hours=1)).isoformat(),
            "end_date": (ts + timedelta(hours=1)).isoformat(),
        },
    )
    assert aqms_exp.status_code == 200
    assert aqms_exp.content[:2] == b"PK"
    aqms_exp["Content-Disposition"].encode("latin-1")

    # LatestData registered in Django Admin when admin app installed
    if apps.is_installed("django.contrib.admin"):
        from django.contrib import admin as django_admin

        assert LatestData in django_admin.site._registry
