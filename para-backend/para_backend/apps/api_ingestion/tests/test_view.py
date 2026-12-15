from datetime import timedelta

from django.core.cache import cache
from django.db import OperationalError, connection
from django.utils import timezone
import pytest
from rest_framework.test import APIClient

from para_backend.apps.device.models import (
    DataStatus,
    Device,
    DeviceStatus,
    DeviceType,
    ESPS,
    Granularity,
    Kit,
    LatestData,
    MultiGas,
    OPSGA,
    OSPL,
    OSPLC1,
    OSPM,
    OSPMDaily,
    OSPMHourly,
    PHmeter,
    SAPA,
    SAPADaily,
    SAPAHourly,
    SATA,
    SATA2,
    SubDevice,
    SubDeviceType,
)
from para_backend.apps.device.services import ContinuousAggregateService
from para_backend.apps.device.tasks import history_data_store


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


def _create_device(
    device_type,
    device_id,
    *,
    status=DeviceStatus.PRODUCTION,
    forwards=False,
    interpolate=True,
):
    return Device.objects.create(
        device_type=device_type,
        device_id=device_id,
        status=status,
        station_name=f"Station-{device_type}-{device_id}",
        city="Tehran",
        province="Tehran",
        forwards_to_municipality=forwards,
        interpolate=interpolate,
    )


def _run_history_sync(mocker):
    """Run queued history_data_store tasks synchronously against the real test DB."""
    return mocker.patch(
        "para_backend.apps.api_ingestion.views.base.history_data_store.delay",
        side_effect=lambda *args, **kwargs: history_data_store.run(*args, **kwargs),
    )


# ---------------------------------------------------------------------------
# 1. Online ingestion for all 9 main devices + both sub-devices
# ---------------------------------------------------------------------------


MAIN_DEVICE_ONLINE_CASES = [
    (
        DeviceType.SAPA,
        "/aqs/SAPA/",
        SAPA,
        "GET",
        {
            "name": "101",
            "pm10": "45.5",
            "pm25": "18.2",
            "so2": "12.0",
            "no2": "25.0",
            "o3": "30.0",
            "co": "4.5",
            "temperature": "23.5",
            "humidity": "42.0",
            "flow": "1.25",
            "error_code": "0",
        },
        {"pm10": 45.5, "temperature": 23.5, "humidity": 42.0, "flow": 1.25, "error_code": 0},
    ),
    (
        DeviceType.OSPM,
        "/aqs/OSPM",
        OSPM,
        "POST",
        {
            "device_id": 102,
            "pm10": 32.0,
            "pm25": 14.5,
            "temperature": 21.0,
            "humidity": 38.0,
            "flow": 1.1,
            "error_code": 0,
        },
        {"pm10": 32.0, "pm25": 14.5, "flow": 1.1, "error_code": 0},
    ),
    (
        DeviceType.ESPS,
        "/aqs/ESPS/",
        ESPS,
        "GET",
        {
            "name": "103",
            "pm10": "28.0",
            "pm25": "11.0",
            "temperature": "19.5",
            "humidity": "50.0",
            "flow": "0.95",
        },
        {"pm10": 28.0, "pm25": 11.0, "flow": 0.95},
    ),
    (
        DeviceType.SATA,
        "/aqs/SATA/",
        SATA,
        "GET",
        {
            "name": "104",
            "pm10": "30.0",
            "pm25": "12.0",
            "so2": "5.0",
            "no2": "10.0",
            "o3": "15.0",
            "co": "2.0",
            "T": "22.0",
            "H": "45.0",
            "P": "1013.0",
            "V": "3.4",
            "D": "180.0",
            "spl": "55.0",
            "B": "0.3",
            "flow": "1.5",
        },
        {"pm10": 30.0, "temperature": 22.0, "pressure": 1013.0, "wind_speed": 3.4, "tvoc": 0.3, "flow": 1.5},
    ),
    (
        DeviceType.SATA2,
        "/aqs/SATA2/",
        SATA2,
        "GET",
        {
            "name": "105",
            "temperature": "26.0",
            "humidity": "33.0",
            "rain": "1.2",
            "snow": "0.0",
            "wind_direction": "120.0",
            "wind_speed": "4.8",
            "solar_radiation": "620.0",
            "evaporation": "2.1",
            "soil_temperature": "18.5",
            "soil_moisture": "25.0",
        },
        {"temperature": 26.0, "humidity": 33.0, "rain": 1.2, "wind_speed": 4.8},
    ),
    (
        DeviceType.OSPL,
        "/aqs/OSPL/",
        OSPL,
        "GET",
        {
            "name": "106",
            "pm10": "68.5",
            "no2": "101.1",
            "temp": "24.0",
            "hum": "40.0",
            "spl": "62.0",
            "spl_min": "50.0",
            "spl_max": "79.0",
        },
        {"leq": 68.5, "pressure": 101.1, "temperature": 24.0, "humidity": 40.0},
    ),
    (
        DeviceType.OSPLC1,
        "/aqs/OSPLC1/",
        OSPLC1,
        "POST",
        {
            "device_id": 107,
            "rh": 44.0,
            "laf": 61.2,
            "las": 59.8,
            "laeq_t": 60.5,
            "temp_inside": 30.0,
            "temp_outside": 22.0,
            "pressure": 1012.0,
        },
        {"rh": 44.0, "laf": 61.2, "laeq_t": 60.5, "pressure": 1012.0},
    ),
    (
        DeviceType.OPSGA,
        "/aqs/OPSGA/",
        OPSGA,
        "GET",
        {
            "name": "108",
            "co": "120.0",
            "no": "45.0",
            "no2": "18.0",
            "so2": "30.0",
            "flow": "12.4",
            "o2": "16.5",
            "h2s": "0.5",
            "dust": "22.0",
            "temperature": "180.0",
            "amb": "1008.0",
        },
        {"co": 120.0, "flow": 12.4, "temperature": 180.0, "pressure": 1008.0},
    ),
    (
        DeviceType.PHMETER,
        "/aqs/PHmeter/",
        PHmeter,
        "POST",
        {
            "device_id": 109,
            "ph": 7.2,
            "ph_min": 7.0,
            "ph_max": 7.4,
            "ph_avg": 7.2,
            "temperature": 19.5,
            "temperature_avg": 19.4,
            "temperature_min": 19.0,
            "temperature_max": 20.0,
        },
        {"ph": 7.2, "temperature": 19.5},
    ),
]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "device_type, url, model_cls, method, payload, expected_fields",
    MAIN_DEVICE_ONLINE_CASES,
)
def test_online_ingestion_all_main_device_types(
    api_client, mocker, device_type, url, model_cls, method, payload, expected_fields
):
    device_id = int(payload.get("device_id") or payload["name"])
    dev = _create_device(device_type, device_id)
    _run_history_sync(mocker)
    mocker.patch(
        "para_backend.apps.api_ingestion.views.base.forward_reading_to_municipality.delay"
    )

    if method == "GET":
        resp = api_client.get(url, payload)
    else:
        resp = api_client.post(url, payload, format="json")

    assert resp.status_code == 200, resp.data
    assert resp.data == "Done"

    latest = LatestData.objects.get(
        device=dev,
        sub_device__isnull=True,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.THREE_MINUTE,
    )
    row = model_cls.objects.get(device_id=device_id)
    assert row.status == DataStatus.PRODUCTION
    assert row.is_interpolated is False
    for field_name, expected_val in expected_fields.items():
        assert getattr(row, field_name) == pytest.approx(expected_val)
        assert latest.data[field_name] == pytest.approx(expected_val)


@pytest.mark.django_db
def test_online_ingestion_sub_devices_legacy_and_canonical(api_client, mocker):
    sapa = _create_device(DeviceType.SAPA, 201)
    ospm = _create_device(DeviceType.OSPM, 202)
    kit_sapa = SubDevice.objects.create(
        parent=sapa, device_type=SubDeviceType.KIT, status=DeviceStatus.PRODUCTION
    )
    kit_ospm = SubDevice.objects.create(
        parent=ospm, device_type=SubDeviceType.KIT, status=DeviceStatus.PRODUCTION
    )
    mg_sapa = SubDevice.objects.create(
        parent=sapa, device_type=SubDeviceType.MULTI_GAS, status=DeviceStatus.PRODUCTION
    )
    _run_history_sync(mocker)

    # Legacy Kit GET with integer dvc=0 (SAPA) and press alias (kPa)
    resp_legacy = api_client.get(
        "/aqs/Kit/",
        {"name": "201", "dvc": "0", "spl": "57.5", "voc": "0.9", "press": "101.2"},
    )
    assert resp_legacy.status_code == 200
    kit_row_1 = Kit.objects.get(parent_device_id=201, parent_device_type="SAPA")
    assert kit_row_1.spl == pytest.approx(57.5)
    assert kit_row_1.pressure == pytest.approx(101.2)

    latest_kit_1 = LatestData.objects.get(
        sub_device=kit_sapa,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.THREE_MINUTE,
    )
    assert latest_kit_1.device == sapa
    assert latest_kit_1.sub_device == kit_sapa

    # Canonical Kit POST with device="OSPM" and pressure (kPa)
    resp_canon = api_client.post(
        "/aqs/Kit",
        {
            "device_id": 202,
            "device": "OSPM",
            "spl": 61.0,
            "voc": 1.3,
            "pressure": 100.9,
            "error_code": 0,
        },
        format="json",
    )
    assert resp_canon.status_code == 200
    kit_row_2 = Kit.objects.get(parent_device_id=202, parent_device_type="OSPM")
    assert kit_row_2.pressure == pytest.approx(100.9)
    assert LatestData.objects.get(sub_device=kit_ospm).device == ospm

    # MultiGas POST
    resp_mg = api_client.post(
        "/aqs/MultiGas/",
        {
            "device_id": 201,
            "device": "SAPA",
            "nh3": 2.4,
            "voc": 0.7,
            "error_code": 2,
        },
        format="json",
    )
    assert resp_mg.status_code == 200
    mg_row = MultiGas.objects.get(parent_device_id=201, parent_device_type="SAPA")
    assert mg_row.nh3 == pytest.approx(2.4)
    assert mg_row.error_code == 2
    assert mg_row.status == DataStatus.SUSPICIOUS
    latest_mg = LatestData.objects.get(sub_device=mg_sapa, status=DataStatus.SUSPICIOUS)
    assert latest_mg.device == sapa


# ---------------------------------------------------------------------------
# 2. Batch ingestion for main devices and sub-devices
# ---------------------------------------------------------------------------


MAIN_DEVICE_BATCH_CASES = [
    (
        DeviceType.SAPA,
        "/aqs/SAPA/batch/",
        SAPA,
        {
            "pm10": 40.0,
            "pm25": 15.0,
            "so2": 10.0,
            "no2": 20.0,
            "o3": 25.0,
            "co": 3.0,
            "temperature": 22.0,
            "humidity": 40.0,
            "flow": 1.3,
        },
        "flow",
        1.3,
    ),
    (
        DeviceType.OSPM,
        "/aqs/OSPM/batch",
        OSPM,
        {"pm10": 35.0, "pm25": 12.0, "temperature": 21.0, "humidity": 41.0, "flow": 1.2},
        "flow",
        1.2,
    ),
    (
        DeviceType.ESPS,
        "/aqs/ESPS/batch/",
        ESPS,
        {"pm10": 29.0, "pm25": 11.0, "temperature": 20.0, "humidity": 45.0, "flow": 1.0},
        "flow",
        1.0,
    ),
    (
        DeviceType.SATA,
        "/aqs/SATA/batch/",
        SATA,
        {
            "pm10": 25.0,
            "pm25": 10.0,
            "so2": 5.0,
            "no2": 10.0,
            "o3": 15.0,
            "co": 2.0,
            "temperature": 22.0,
            "humidity": 40.0,
            "tvoc": 0.4,
            "wind_speed": 2.5,
            "flow": 1.4,
        },
        "flow",
        1.4,
    ),
    (
        DeviceType.SATA2,
        "/aqs/SATA2/batch/",
        SATA2,
        {"temperature": 24.0, "humidity": 35.0, "rain": 0.5, "solar_radiation": 500.0},
        "solar_radiation",
        500.0,
    ),
    (
        DeviceType.OSPL,
        "/aqs/OSPL/batch/",
        OSPL,
        {"leq": 64.0, "spl": 60.0, "pressure": 1010.0, "temperature": 22.0, "humidity": 40.0},
        "leq",
        64.0,
    ),
    (
        DeviceType.OSPLC1,
        "/aqs/OSPLC1/batch/",
        OSPLC1,
        {"rh": 42.0, "laf": 58.0, "laeq_t": 59.5, "pressure": 1011.0},
        "laeq_t",
        59.5,
    ),
    (
        DeviceType.OPSGA,
        "/aqs/OPSGA/batch/",
        OPSGA,
        {"co": 110.0, "no": 30.0, "flow": 15.5, "dust": 19.0, "temperature": 175.0},
        "flow",
        15.5,
    ),
    (
        DeviceType.PHMETER,
        "/aqs/PHmeter/batch/",
        PHmeter,
        {"ph": 7.1, "ph_avg": 7.15, "temperature": 18.0},
        "ph",
        7.1,
    ),
]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "device_type, url, model_cls, measurement, check_field, check_value",
    MAIN_DEVICE_BATCH_CASES,
)
def test_batch_ingestion_all_main_devices_including_single_record(
    api_client, mocker, device_type, url, model_cls, measurement, check_field, check_value
):
    mocker.patch(
        "para_backend.apps.device.tasks.refresh_continuous_aggregates.delay"
    )
    dev = _create_device(device_type, 301)
    t1 = (timezone.localtime(timezone.now()) - timedelta(minutes=30)).replace(
        second=0, microsecond=0
    )

    # Single-record batch verifies JSON 1-item list is preserved cleanly
    resp = api_client.post(
        url,
        {
            "device_id": 301,
            "total_batch": 1,
            "batch_id": 1,
            "data_h": [{"created_datetime": t1.isoformat(), "error_code": 0, **measurement}],
            "data_s": [],
        },
        format="json",
    )
    assert resp.status_code == 200, resp.data
    assert resp.data["inserted"] == 1
    assert resp.data["duplicate_batch"] is False

    rows = list(model_cls.objects.filter(device_id=301))
    assert len(rows) == 1
    assert getattr(rows[0], check_field) == pytest.approx(check_value)
    assert rows[0].status == DataStatus.PRODUCTION
    assert rows[0].error_code == 0
    assert rows[0].is_interpolated is False

    latest = LatestData.objects.get(
        device=dev,
        sub_device__isnull=True,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.THREE_MINUTE,
    )
    assert latest.data[check_field] == pytest.approx(check_value)


@pytest.mark.django_db
def test_batch_ingestion_for_sub_devices_kit_and_multigas(api_client):
    parent = _create_device(DeviceType.SAPA, 310)
    kit = SubDevice.objects.create(
        parent=parent, device_type=SubDeviceType.KIT, status=DeviceStatus.PRODUCTION
    )
    mg = SubDevice.objects.create(
        parent=parent, device_type=SubDeviceType.MULTI_GAS, status=DeviceStatus.PRODUCTION
    )

    base = (timezone.localtime(timezone.now()) - timedelta(hours=1)).replace(
        minute=0, second=0, microsecond=0
    )
    resp_kit = api_client.post(
        "/aqs/Kit/batch/",
        {
            "device_id": 310,
            "dvc": "0",
            "total_batch": 1,
            "batch_id": 1,
            "data_h": [
                {
                    "created_datetime": base.isoformat(),
                    "spl": 54.0,
                    "voc": 0.5,
                    "press": 1012.0,
                    "error_code": 0,
                },
                {
                    "created_datetime": (base + timedelta(minutes=3)).isoformat(),
                    "spl": 55.0,
                    "voc": 0.6,
                    "pressure": 1011.5,
                    "error_code": 7,  # error_code != 0 -> SUSPICIOUS
                },
            ],
            "data_s": [
                {
                    "created_datetime": (base + timedelta(minutes=6)).isoformat(),
                    "spl": 999.0,
                    "voc": 0.2,
                    "pressure": 1011.0,
                }
            ],
        },
        format="json",
    )
    assert resp_kit.status_code == 200, resp_kit.data
    assert resp_kit.data["inserted"] == 3
    assert resp_kit.data["parent_device_id"] == 310
    assert resp_kit.data["parent_device_type"] == "SAPA"

    kit_rows = list(
        Kit.objects.filter(parent_device_id=310, parent_device_type="SAPA").order_by(
            "created_datetime"
        )
    )
    assert [r.status for r in kit_rows] == [
        DataStatus.PRODUCTION,
        DataStatus.SUSPICIOUS,
        DataStatus.SUSPICIOUS,
    ]
    assert kit_rows[0].pressure == pytest.approx(1012.0)
    assert kit_rows[1].error_code == 7

    # LatestData rows for sub-device always reference parent Device
    latest_prod = LatestData.objects.get(sub_device=kit, status=DataStatus.PRODUCTION)
    latest_susp = LatestData.objects.get(sub_device=kit, status=DataStatus.SUSPICIOUS)
    assert latest_prod.device == parent
    assert latest_susp.device == parent
    assert latest_susp.created_datetime == base + timedelta(minutes=6)

    # MultiGas batch
    resp_mg = api_client.post(
        "/aqs/MultiGas/batch/",
        {
            "device_id": 310,
            "device": "SAPA",
            "total_batch": 1,
            "batch_id": 1,
            "data_h": [
                {"created_datetime": base.isoformat(), "nh3": 1.8, "voc": 0.4, "error_code": 0}
            ],
        },
        format="json",
    )
    assert resp_mg.status_code == 200, resp_mg.data
    mg_row = MultiGas.objects.get(parent_device_id=310, parent_device_type="SAPA")
    assert mg_row.nh3 == pytest.approx(1.8)
    assert LatestData.objects.get(sub_device=mg, status=DataStatus.PRODUCTION).device == parent


@pytest.mark.django_db
def test_batch_test_device_forces_test_status(api_client):
    _create_device(DeviceType.OSPM, 315, status=DeviceStatus.TEST)
    t1 = (timezone.localtime(timezone.now()) - timedelta(minutes=15)).replace(
        minute=0, second=0, microsecond=0
    )

    resp = api_client.post(
        "/aqs/OSPM/batch/",
        {
            "device_id": 315,
            "total_batch": 1,
            "batch_id": 1,
            "data_h": [
                {
                    "created_datetime": t1.isoformat(),
                    "pm10": 12.0,
                    "pm25": 6.0,
                    "temperature": 20.0,
                    "humidity": 40.0,
                    "error_code": 0,
                }
            ],
            "data_s": [
                {
                    "created_datetime": (t1 + timedelta(minutes=3)).isoformat(),
                    "pm10": 999.0,
                    "pm25": 500.0,
                    "temperature": 20.0,
                    "humidity": 40.0,
                    "error_code": 5,
                }
            ],
        },
        format="json",
    )
    assert resp.status_code == 200, resp.data
    statuses = list(
        OSPM.objects.filter(device_id=315).values_list("status", flat=True)
    )
    assert statuses == [DataStatus.TEST, DataStatus.TEST]


# ---------------------------------------------------------------------------
# 3. Duplicate batches, 3-minute bucket overlap dedup & LatestData monotonicity
# ---------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_batch_duplicate_retries_and_online_3min_bucket_overlap(api_client, mocker):
    mocker.patch(
        "para_backend.apps.device.tasks.refresh_continuous_aggregates.delay"
    )
    dev = _create_device(DeviceType.OSPM, 401)
    base = (timezone.localtime(timezone.now()) - timedelta(minutes=30)).replace(
        minute=0, second=0, microsecond=0
    )

    # Simulate an unfloored online reading at base + 1m23s (belongs to [base, base+3m))
    online_ts = base + timedelta(minutes=1, seconds=23)
    OSPM.objects.create(
        created_datetime=online_ts,
        device_id=401,
        pm10=22.0,
        pm25=11.0,
        temperature=20.0,
        humidity=40.0,
        status=DataStatus.PRODUCTION,
    )
    # Also simulate a NEWER LatestData at base + 20m (must NOT be overwritten by older batch)
    newer_ts = base + timedelta(minutes=20)
    LatestData.objects.create(
        device=dev,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.THREE_MINUTE,
        created_datetime=newer_ts,
        data={"device_id": 401, "pm10": 77.0},
    )

    batch_payload = {
        "device_id": 401,
        "total_batch": 1,
        "batch_id": 1,
        "data_h": [
            # Overlaps online_ts's 3-minute bucket [base, base+3m) -> MUST be skipped
            {
                "created_datetime": (base + timedelta(minutes=2, seconds=10)).isoformat(),
                "pm10": 99.0,
                "pm25": 44.0,
                "temperature": 21.0,
                "humidity": 42.0,
            },
            # Distinct bucket base + 3m -> MUST be inserted
            {
                "created_datetime": (base + timedelta(minutes=3, seconds=45)).isoformat(),
                "pm10": 31.0,
                "pm25": 14.0,
                "temperature": 21.5,
                "humidity": 43.0,
            },
        ],
    }

    resp1 = api_client.post("/aqs/OSPM/batch/", batch_payload, format="json")
    assert resp1.status_code == 200, resp1.data
    assert resp1.data["inserted"] == 1
    assert resp1.data["overlap_skipped"] == 1
    assert resp1.data["duplicate_batch"] is False

    rows = list(OSPM.objects.filter(device_id=401).order_by("created_datetime"))
    assert len(rows) == 2
    # Online row untouched
    assert rows[0].created_datetime == online_ts
    assert rows[0].pm10 == pytest.approx(22.0)
    # Non-overlapping batch row floored to base + 3m
    assert rows[1].created_datetime == base + timedelta(minutes=3)
    assert rows[1].pm10 == pytest.approx(31.0)

    # Older batch must NOT overwrite newer LatestData
    latest = LatestData.objects.get(device=dev, sub_device__isnull=True, status=DataStatus.PRODUCTION)
    assert latest.created_datetime == newer_ts
    assert latest.data["pm10"] == 77.0

    # Immediate duplicate retry -> cache fast-path
    resp2 = api_client.post("/aqs/OSPM/batch/", batch_payload, format="json")
    assert resp2.status_code == 200
    assert resp2.data["duplicate_batch"] is True
    assert resp2.data["inserted"] == 0

    # Duplicate retry after cache expiry -> DB overlap dedup skips all
    cache.clear()
    resp3 = api_client.post("/aqs/OSPM/batch/", batch_payload, format="json")
    assert resp3.status_code == 200
    assert resp3.data["duplicate_batch"] is False
    assert resp3.data["inserted"] == 0
    assert resp3.data["overlap_skipped"] == 2
    assert OSPM.objects.filter(device_id=401).count() == 2


# ---------------------------------------------------------------------------
# 4. Invalid payloads, atomic whole-batch rejection & transient DB 503
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_invalid_payloads_and_atomic_batch_rejection(api_client):
    _create_device(DeviceType.OSPM, 501)
    base = (timezone.localtime(timezone.now()) - timedelta(minutes=30)).replace(
        minute=0, second=0, microsecond=0
    )

    # Online NaN / Inf / bool / invalid error_code
    for bad in (
        {"device_id": 501, "pm10": "nan", "pm25": "10", "temperature": "20", "humidity": "40"},
        {"device_id": 501, "pm10": "inf", "pm25": "10", "temperature": "20", "humidity": "40"},
        {"device_id": 501, "pm10": True, "pm25": 10, "temperature": 20, "humidity": 40},
        {"device_id": 501, "pm10": 10, "pm25": 5, "temperature": 20, "humidity": 40, "error_code": -1},
        {"device_id": 501, "pm10": 10, "pm25": 5, "temperature": 20, "humidity": 40, "error_code": 40000},
        {"device_id": 501, "pm10": 10, "pm25": 5, "temperature": 20, "humidity": 40, "error_code": "ERR"},
    ):
        resp = api_client.post("/aqs/OSPM/", bad, format="json")
        assert resp.status_code == 400, f"Expected 400 for {bad}, got {resp.status_code}"

    # Batch: batch_id > total_batch
    resp_id = api_client.post(
        "/aqs/OSPM/batch/",
        {
            "device_id": 501,
            "total_batch": 1,
            "batch_id": 2,
            "data_h": [{"created_datetime": base.isoformat(), "pm10": 10, "pm25": 5}],
        },
        format="json",
    )
    assert resp_id.status_code == 400

    # Batch: future timestamp
    future_ts = timezone.localtime(timezone.now()) + timedelta(hours=2)
    resp_future = api_client.post(
        "/aqs/OSPM/batch/",
        {
            "device_id": 501,
            "total_batch": 1,
            "batch_id": 1,
            "data_h": [{"created_datetime": future_ts.isoformat(), "pm10": 10, "pm25": 5}],
        },
        format="json",
    )
    assert resp_future.status_code == 400

    # Batch: same timestamp in both data_h and data_s
    resp_conflict = api_client.post(
        "/aqs/OSPM/batch/",
        {
            "device_id": 501,
            "total_batch": 1,
            "batch_id": 1,
            "data_h": [{"created_datetime": base.isoformat(), "pm10": 10, "pm25": 5}],
            "data_s": [{"created_datetime": base.isoformat(), "pm10": 999, "pm25": 5}],
        },
        format="json",
    )
    assert resp_conflict.status_code == 400

    # Batch: one bad record among valid records -> entire batch rejected, zero rows written
    resp_atomic = api_client.post(
        "/aqs/OSPM/batch/",
        {
            "device_id": 501,
            "total_batch": 1,
            "batch_id": 1,
            "data_h": [
                {"created_datetime": base.isoformat(), "pm10": 10, "pm25": 5},
                {
                    "created_datetime": (base + timedelta(minutes=3)).isoformat(),
                    "pm10": "not-a-float",
                    "pm25": 5,
                },
            ],
        },
        format="json",
    )
    assert resp_atomic.status_code == 400
    assert OSPM.objects.filter(device_id=501).count() == 0


@pytest.mark.django_db
def test_batch_returns_503_on_transient_db_error(api_client, mocker):
    _create_device(DeviceType.OSPM, 502)
    base = (timezone.localtime(timezone.now()) - timedelta(minutes=15)).replace(
        minute=0, second=0, microsecond=0
    )
    mocker.patch(
        "para_backend.apps.api_ingestion.views.base.HistoryDataService.process_batch",
        side_effect=OperationalError("connection lost"),
    )

    resp = api_client.post(
        "/aqs/OSPM/batch/",
        {
            "device_id": 502,
            "total_batch": 1,
            "batch_id": 1,
            "data_h": [
                {
                    "created_datetime": base.isoformat(),
                    "pm10": 10,
                    "pm25": 5,
                    "temperature": 20,
                    "humidity": 40,
                }
            ],
        },
        format="json",
    )
    assert resp.status_code == 503


# ---------------------------------------------------------------------------
# 5. Large batch processing (500 max records & 501 rejection)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_large_batch_500_records_and_limit_enforcement(api_client, mocker):
    mocker.patch(
        "para_backend.apps.device.tasks.refresh_continuous_aggregates.delay"
    )
    dev = _create_device(DeviceType.SAPA, 601)
    start = (timezone.localtime(timezone.now()) - timedelta(days=2)).replace(
        minute=0, second=0, microsecond=0
    )

    records_500 = [
        {
            "created_datetime": (start + timedelta(minutes=3 * i)).isoformat(),
            "pm10": 20.0 + (i % 30),
            "pm25": 10.0 + (i % 15),
            "so2": 5.0,
            "no2": 10.0,
            "o3": 15.0,
            "co": 2.0,
            "temperature": 22.0,
            "humidity": 40.0,
            "flow": 1.2,
            "error_code": 0,
        }
        for i in range(500)
    ]

    resp = api_client.post(
        "/aqs/SAPA/batch/",
        {
            "device_id": 601,
            "total_batch": 1,
            "batch_id": 1,
            "data_h": records_500,
        },
        format="json",
    )
    assert resp.status_code == 200, resp.data
    assert resp.data["inserted"] == 500
    assert SAPA.objects.filter(device_id=601).count() == 500

    latest = LatestData.objects.get(device=dev, sub_device__isnull=True, status=DataStatus.PRODUCTION)
    assert latest.created_datetime == start + timedelta(minutes=3 * 499)

    # 501 records exceeds MAX_BATCH_RECORDS -> 400
    records_501 = records_500 + [
        {
            "created_datetime": (start + timedelta(minutes=3 * 500)).isoformat(),
            "pm10": 20.0,
            "pm25": 10.0,
        }
    ]
    resp_too_big = api_client.post(
        "/aqs/SAPA/batch/",
        {
            "device_id": 601,
            "total_batch": 1,
            "batch_id": 1,
            "data_h": records_501,
        },
        format="json",
    )
    assert resp_too_big.status_code == 400


# ---------------------------------------------------------------------------
# 6. Real TimescaleDB hypertables & Continuous Aggregate refresh verification
# ---------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_all_device_tables_are_timescaledb_hypertables_and_caggs_refresh():
    expected_hypertables = {
        "device_ospm",
        "device_sapa",
        "device_esps",
        "device_sata",
        "device_sata2",
        "device_ospl",
        "device_osplc1",
        "device_opsga",
        "device_phmeter",
        "device_kit",
        "device_multigas",
    }
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT hypertable_name FROM timescaledb_information.hypertables WHERE hypertable_schema = 'public'"
        )
        actual = {row[0] for row in cursor.fetchall()}

    assert expected_hypertables.issubset(actual)

    # Insert historical OSPM + SAPA readings (including a SUSPICIOUS row that must be excluded)
    ts_base = (timezone.localtime(timezone.now()) - timedelta(days=2)).replace(
        hour=11, minute=0, second=0, microsecond=0
    )
    OSPM.objects.bulk_create(
        [
            OSPM(
                created_datetime=ts_base,
                device_id=950,
                pm10=20.0,
                pm25=10.0,
                temperature=20.0,
                humidity=40.0,
                status=DataStatus.PRODUCTION,
            ),
            OSPM(
                created_datetime=ts_base + timedelta(minutes=3),
                device_id=950,
                pm10=40.0,
                pm25=20.0,
                temperature=24.0,
                humidity=50.0,
                status=DataStatus.PRODUCTION,
            ),
            OSPM(
                created_datetime=ts_base + timedelta(minutes=6),
                device_id=950,
                pm10=9999.0,
                pm25=9999.0,
                temperature=99.0,
                humidity=99.0,
                status=DataStatus.SUSPICIOUS,
            ),
        ]
    )
    # Single-record SAPA batch tests start == end padding in refresh_for_device
    SAPA.objects.create(
        created_datetime=ts_base,
        device_id=951,
        pm10=50.0,
        pm25=25.0,
        so2=10.0,
        no2=20.0,
        o3=30.0,
        co=4.0,
        temperature=21.0,
        humidity=42.0,
        status=DataStatus.PRODUCTION,
    )

    ContinuousAggregateService.refresh_for_device(
        "OSPM", ts_base, ts_base + timedelta(minutes=3)
    )
    ContinuousAggregateService.refresh_for_device("SAPA", ts_base, ts_base)

    hourly_ospm = OSPMHourly.objects.filter(device_id=950).first()
    assert hourly_ospm is not None
    assert hourly_ospm.pm10 == pytest.approx(30.0)
    assert hourly_ospm.pm10_min == pytest.approx(20.0)
    assert hourly_ospm.pm10_max == pytest.approx(40.0)
    assert hourly_ospm.temperature_min == pytest.approx(20.0)
    assert hourly_ospm.temperature_max == pytest.approx(24.0)

    daily_ospm = OSPMDaily.objects.filter(device_id=950).first()
    assert daily_ospm is not None
    assert daily_ospm.pm10 == pytest.approx(30.0)

    hourly_sapa = SAPAHourly.objects.filter(device_id=951).first()
    assert hourly_sapa is not None
    assert hourly_sapa.so2 == pytest.approx(10.0)
    assert hourly_sapa.co == pytest.approx(4.0)

    daily_sapa = SAPADaily.objects.filter(device_id=951).first()
    assert daily_sapa is not None
    assert daily_sapa.pm10 == pytest.approx(50.0)
    assert daily_sapa.no2 == pytest.approx(20.0)
