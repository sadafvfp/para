import base64
from datetime import timedelta
from unittest.mock import Mock

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.utils import timezone
import jdatetime
import pytest
from rest_framework.test import APIClient

from para_backend.apps.aqms.models import (
    AQMSCredential,
    AQMSDeviceConnection,
    AQMSLatestMeasurement,
    AQMSMeasurementGranularity,
    AQMSPendingHour,
    AQMSScrapeLog,
    AQMSStation,
    Measurement12h,
    Measurement24h,
    PendingHourStatus,
    ScrapeOutcome,
)
from para_backend.apps.aqms.services import (
    AQMSComparisonService,
    AQMSCredentialAssignmentService,
    AQMSImporterService,
)
from para_backend.apps.aqms.services.outbound.aggregation_service import (
    normalize_hour_bucket,
)
from para_backend.apps.device.models import (
    AirNowCast,
    DataStatus,
    Device,
    DeviceStatus,
    DeviceType,
    Granularity,
    LatestData,
)

User = get_user_model()


@pytest.fixture(autouse=True)
def _clean_cache(settings):
    cache.clear()
    settings.AQMS_ENCRYPTION_KEY = Fernet.generate_key().decode("ascii")
    settings.AQMS_ENCRYPTION_KEY_FALLBACKS = []
    yield
    cache.clear()


def _shamsi_str(aware_dt) -> str:
    local_dt = timezone.localtime(aware_dt).replace(minute=0, second=0, microsecond=0)
    jdt = jdatetime.datetime.fromgregorian(datetime=local_dt.replace(tzinfo=None))
    return jdt.strftime("%Y/%m/%d %H:%M:%S")


@pytest.mark.django_db
def test_inbound_scraper_populates_both_12h_and_24h_upserts_and_preserves_latest(mocker):
    target_hour = normalize_hour_bucket(timezone.now()) - timedelta(hours=1)
    older_hour = target_hour - timedelta(hours=2)

    get_resp = Mock(status_code=200)
    get_resp.raise_for_status = Mock()

    def fake_post(self_session, url, data=None, **kwargs):
        req_type = data["type"]
        date_q = data["Date"]
        is_older = date_q == _shamsi_str(older_hour)[:16]
        shamsi_ts = _shamsi_str(older_hour if is_older else target_hour)

        resp = Mock(status_code=200, headers={})
        # Use Arabic Yeh/Kaf variant to verify normalization avoids duplicate stations
        resp.json.return_value = {
            "Data": [
                {
                    "Date_Shamsi": shamsi_ts,
                    "StationName_Fa": "پرديسان",  # Arabic yeh
                    "StateName_Fa": "تهران",
                    "StationName_En": "Pardisan",
                    "StateName_En": "Tehran",
                    "Region_Fa": "منطقه 2",
                    "PM10": 80 if req_type == 2 else 70,
                    "PM2_5": 110 if not is_older else 50,
                    "SO2": 15,
                    "NO2": 42,
                    "O3": None,
                    "CO": 20,
                    "AQI": 110 if not is_older else 80,
                    "Pollutant": "PM2.5" if not is_older else "PM10",
                }
            ]
        }
        return resp

    mocker.patch("requests.Session.get", return_value=get_resp)
    mocker.patch("requests.Session.post", new=fake_post)

    # 1. Scrape current hour (both 24h and 12h)
    res_now = AQMSImporterService.scrape_all(
        start_hour=target_hour, end_hour=target_hour, force=True
    )
    assert res_now["status"] == "completed"
    assert res_now["results"]["24h"]["records_upserted"] == 1
    assert res_now["results"]["12h"]["records_upserted"] == 1

    station = AQMSStation.objects.get()
    assert station.station_name == "پردیسان"  # normalized Persian yeh
    assert station.region_name == "منطقه 2"

    m12 = Measurement12h.objects.get(station=station, created_datetime=target_hour)
    m24 = Measurement24h.objects.get(station=station, created_datetime=target_hour)
    assert m12.pm10_aqi == 80.0
    assert m24.pm10_aqi == 70.0
    assert m12.aqi == 110.0
    assert m12.pollutant == "PM2.5"

    latest_12 = AQMSLatestMeasurement.objects.get(
        station=station, granularity=AQMSMeasurementGranularity.TWELVE_HOURS
    )
    assert latest_12.measured_at == target_hour
    assert latest_12.pm25_aqi == 110.0

    # 2. Scraping an OLDER historical hour populates hypertable WITHOUT overwriting latest!
    AQMSImporterService.scrape_all(
        start_hour=older_hour, end_hour=older_hour, force=True
    )
    assert Measurement12h.objects.filter(station=station).count() == 2
    latest_12.refresh_from_db()
    assert latest_12.measured_at == target_hour
    assert latest_12.pm25_aqi == 110.0

    # Scrape logs recorded for both runs and granularities
    assert AQMSScrapeLog.objects.filter(outcome=ScrapeOutcome.SUCCESS).count() == 4


@pytest.mark.django_db
def test_comparison_service_latest_and_history():
    dev = Device.objects.create(
        device_type=DeviceType.SAPA,
        device_id=201,
        status=DeviceStatus.PRODUCTION,
        province="Tehran",
        city="Tehran",
        station_name="Pardisan Internal",
    )
    station = AQMSStation.objects.create(
        station_name="پردیسان",
        state_name="تهران",
        station_name_en="Pardisan",
        state_name_en="Tehran",
        linked_device=dev,
        is_company_owned=True,
    )

    bucket_start = normalize_hour_bucket(timezone.now()) - timedelta(hours=2)
    aqms_label_ts = bucket_start + timedelta(hours=1)

    # Internal LatestData (12h NowCast concentrations -> PM2.5 35.4 ug/m3 => AQI 100, PM10 54 => AQI 50)
    LatestData.objects.create(
        device=dev,
        sub_device=None,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.TWELVE_HOURS,
        created_datetime=bucket_start,
        data={"pm10": 54.0, "pm25": 35.4},
    )
    AQMSLatestMeasurement.objects.create(
        station=station,
        granularity=AQMSMeasurementGranularity.TWELVE_HOURS,
        measured_at=aqms_label_ts,
        pm10_aqi=45.0,
        pm25_aqi=90.0,
        aqi=90.0,
        pollutant="PM2.5",
        scraped_at=timezone.now(),
    )

    rows = AQMSComparisonService.compare_latest(
        granularity=AQMSMeasurementGranularity.TWELVE_HOURS
    )
    assert len(rows) == 1
    item = rows[0]
    assert item["internal_measurement"]["pm25_aqi"] == 100
    assert item["internal_measurement"]["pm10_aqi"] == 50
    assert item["aqms_measurement"]["pm25_aqi"] == 90.0
    assert item["differences"]["pm25_aqi_diff"] == 10.0
    assert item["differences"]["pm10_aqi_diff"] == 5.0
    assert item["differences"]["aqi_diff"] == 10.0
    assert item["timestamp_diff_minutes"] == 0.0

    # Historical comparison (AirNowCast vs Measurement12h)
    with connection.cursor() as cur:
        cur.execute(
            """
            INSERT INTO public.device_air12 (created_datetime, device_type, device_id, pm10, pm25)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (created_datetime, device_type, device_id) DO NOTHING;
            """,
            [bucket_start, dev.device_type, dev.device_id, 54.0, 35.4],
        )
        cur.execute(
            """
            INSERT INTO public.device_aqms12 (created_datetime, station_id, pm10_aqi, pm25_aqi, aqi, pollutant)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (created_datetime, station_id) DO NOTHING;
            """,
            [aqms_label_ts, station.pk, 45.0, 90.0, 90.0, "PM2.5"],
        )

    history = AQMSComparisonService.compare_history(
        station,
        granularity=AQMSMeasurementGranularity.TWELVE_HOURS,
        start_dt=aqms_label_ts - timedelta(hours=1),
        end_dt=aqms_label_ts + timedelta(hours=1),
    )
    assert len(history) == 1
    assert history[0]["differences"]["pm25_aqi_diff"] == 10.0


@pytest.mark.django_db
@pytest.mark.urls("para_backend.urls.panel")
def test_panel_api_security_credentials_connections_reassignment_and_inbound(mocker):
    superuser = User.objects.create_superuser(
        username="aqms_admin", email="admin@test.local", password="StrongPassword123!"
    )
    regular_user = User.objects.create_user(
        username="regular_user", email="user@test.local", password="StrongPassword123!"
    )

    client = APIClient()

    # Non-superuser is forbidden
    client.force_authenticate(user=regular_user)
    assert client.get("/aqms/summary/").status_code == 403

    client.force_authenticate(user=superuser)

    key_b64 = base64.b64encode(b"0123456789abcdef0123456789abcdef").decode("ascii")
    iv_b64 = base64.b64encode(b"abcdef0123456789").decode("ascii")

    # 1. Create Credential A & Credential B; verify secrets NEVER leak in response
    resp_a = client.post(
        "/aqms/credentials/",
        {
            "label": "Panel Cred A",
            "username": "panel_a",
            "password": "NeverLeakThisPassword",
            "aes_key": key_b64,
            "aes_iv": iv_b64,
            "expiration_date": str(timezone.localdate() + timedelta(days=5)),
        },
        format="json",
    )
    assert resp_a.status_code == 201
    body_a = resp_a.json()
    assert body_a["has_complete_secrets"] is True
    assert "NeverLeakThisPassword" not in str(body_a)
    assert key_b64 not in str(body_a)
    assert iv_b64 not in str(body_a)
    assert "password_encrypted" not in body_a
    assert body_a["expiry_status"] == "expiring_soon"

    # Configurable warning threshold override via query param
    resp_list_3d = client.get("/aqms/credentials/?warning_days=3")
    assert resp_list_3d.status_code == 200
    assert resp_list_3d.json()["results"][0]["expiry_status"] == "ok"

    resp_b = client.post(
        "/aqms/credentials/",
        {
            "label": "Panel Cred B",
            "username": "panel_b",
            "password": "OtherPassword999",
            "aes_key": key_b64,
            "aes_iv": iv_b64,
            "expiration_date": str(timezone.localdate() + timedelta(days=90)),
        },
        format="json",
    )
    assert resp_b.status_code == 201
    cred_a_id = body_a["id"]
    cred_b_id = resp_b.json()["id"]

    # 2. Create device connection; cannot delete Cred A while assigned (409)
    dev = Device.objects.create(
        device_type=DeviceType.SAPA,
        device_id=301,
        status=DeviceStatus.PRODUCTION,
        province="Fars",
        city="Shiraz",
        station_name="Shiraz Panel St",
    )
    resp_conn = client.post(
        "/aqms/connections/",
        {
            "device": dev.pk,
            "credential": cred_a_id,
            "aqms_id": 701,
            "aqms_name": "Shiraz AQMS 701",
            "enabled_pollutants": ["PM10", "PM2_5"],
        },
        format="json",
    )
    assert resp_conn.status_code == 201
    conn_id = resp_conn.json()["id"]

    assert client.delete(f"/aqms/credentials/{cred_a_id}/").status_code == 409

    # 3. Reassign credential via endpoint -> unpauses pending hours & logs history
    AQMSPendingHour.objects.create(
        connection_id=conn_id,
        measurement_hour=normalize_hour_bucket(timezone.now()) - timedelta(hours=3),
        status=PendingHourStatus.PAUSED_AUTH,
    )
    mocker.patch("para_backend.apps.aqms.views.outbound.process_device_aqms_queue.delay")
    resp_reassign = client.post(
        f"/aqms/connections/{conn_id}/reassign-credential/",
        {"credential_id": cred_b_id, "reason": "Rotating expired account"},
        format="json",
    )
    assert resp_reassign.status_code == 200
    assert resp_reassign.json()["unpaused_hours_count"] == 1
    assert resp_reassign.json()["new_credential_id"] == cred_b_id

    hist_resp = client.get(f"/aqms/connections/{conn_id}/assignment-history/")
    assert hist_resp.status_code == 200
    assert hist_resp.json()["count"] == 2

    # 4. Summary, config, pending-hours, backfill (end-of-bucket +1h convention), and inbound endpoints
    assert client.get("/aqms/summary/?warning_days=7").status_code == 200
    assert client.get("/aqms/config/").status_code == 200

    ph_resp = client.get("/aqms/pending-hours/")
    assert ph_resp.status_code == 200
    ph_item = ph_resp.json()["results"][0]
    expected_bucket = normalize_hour_bucket(timezone.now()) - timedelta(hours=3)
    expected_aqms_end = expected_bucket + timedelta(hours=1)
    assert ph_item["aqms_date_label"] == expected_aqms_end.strftime("%Y-%m-%d %H:%M:%S")

    # Backfill accepts AQMS end-of-hour timestamps by default (e.g. 08:00 -> 07:00 CAGG bucket)
    latest_closed_bucket = normalize_hour_bucket(timezone.now()) - timedelta(hours=1)
    bf_end_aqms = latest_closed_bucket + timedelta(hours=1)  # latest closed AQMS label
    bf_start_aqms = bf_end_aqms - timedelta(hours=2)
    bf_resp = client.post(
        f"/aqms/connections/{conn_id}/backfill/",
        {
            "start_hour": bf_start_aqms.isoformat(),
            "end_hour": bf_end_aqms.isoformat(),
            "dispatch_immediately": False,
        },
        format="json",
    )
    assert bf_resp.status_code == 200
    bf_body = bf_resp.json()
    assert bf_body["enqueued_hours"] == 3
    assert bf_body["enqueued_aqms_start_label"] == bf_start_aqms.strftime("%Y-%m-%d %H:%M:%S")
    assert bf_body["enqueued_aqms_end_label"] == bf_end_aqms.strftime("%Y-%m-%d %H:%M:%S")
    # Internal pending hours store CAGG bucket starts (shifted -1h from AQMS labels)
    assert AQMSPendingHour.objects.filter(
        connection_id=conn_id,
        measurement_hour=latest_closed_bucket,
    ).exists()

    # Unclosed / future AQMS hour is rejected with 400
    future_aqms = bf_end_aqms + timedelta(hours=1)
    bf_future = client.post(
        f"/aqms/connections/{conn_id}/backfill/",
        {
            "start_hour": bf_end_aqms.isoformat(),
            "end_hour": future_aqms.isoformat(),
            "dispatch_immediately": False,
        },
        format="json",
    )
    assert bf_future.status_code == 400

    assert client.get("/aqms/logs/auth/").status_code == 200
    assert client.get("/aqms/logs/submissions/").status_code == 200
    assert client.get("/aqms/stations/").status_code == 200
    assert client.get("/aqms/measurements/latest/?granularity=12").status_code == 200
    assert client.get("/aqms/measurements/comparison/?granularity=12").status_code == 200
    assert client.get("/aqms/logs/scrapes/").status_code == 200
