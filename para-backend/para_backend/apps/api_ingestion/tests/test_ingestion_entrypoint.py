import os
from unittest.mock import patch

from django.conf import settings
from django.http import QueryDict
from django.test import SimpleTestCase, override_settings
from django.urls import resolve
import pytest
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIRequestFactory

from para_backend.apps.api_ingestion.serializers import normalize_wire_mapping
from para_backend.apps.api_ingestion.views import (
    ESPSAPIView,
    ESPSBatchAPIView,
    KitAPIView,
    KitBatchAPIView,
    MultiGasAPIView,
    MultiGasBatchAPIView,
    OPSGAAPIView,
    OPSGABatchAPIView,
    OSPLAPIView,
    OSPLBatchAPIView,
    OSPLC1APIView,
    OSPLC1BatchAPIView,
    OSPMAPIView,
    OSPMBatchAPIView,
    PHmeterAPIView,
    PHmeterBatchAPIView,
    SAPAAPIView,
    SAPABatchAPIView,
    SATA2APIView,
    SATA2BatchAPIView,
    SATAAPIView,
    SATABatchAPIView,
)
from para_backend.apps.api_ingestion.views.base import BaseInsertDataAPIView
from para_backend.apps.device.models import (
    DataStatus,
    Device,
    DeviceStatus,
    DeviceType,
    LatestData,
    SubDevice,
    SubDeviceType,
)
from para_backend.apps.device.registry import get_device_spec


@override_settings(ROOT_URLCONF="para_backend.urls.ingestion")
class IngestionEntrypointTests(SimpleTestCase):
    def test_ingestion_settings_module_is_loaded(self):
        self.assertEqual(
            os.environ["DJANGO_SETTINGS_MODULE"],
            "para_backend.settings.ingestion",
        )
        self.assertEqual(settings.ROOT_URLCONF, "para_backend.urls.ingestion")
        self.assertEqual(
            settings.REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"],
            ["rest_framework.renderers.JSONRenderer"],
        )

    def test_all_online_and_batch_routes_resolve_with_and_without_trailing_slash(self):
        expected_routes = [
            ("/aqs/SAPA", SAPAAPIView),
            ("/aqs/SAPA/batch", SAPABatchAPIView),
            ("/aqs/OSPM", OSPMAPIView),
            ("/aqs/OSPM/batch", OSPMBatchAPIView),
            ("/aqs/ESPS", ESPSAPIView),
            ("/aqs/ESPS/batch", ESPSBatchAPIView),
            ("/aqs/SATA", SATAAPIView),
            ("/aqs/SATA/batch", SATABatchAPIView),
            ("/aqs/SATA2", SATA2APIView),
            ("/aqs/SATA2/batch", SATA2BatchAPIView),
            ("/aqs/OSPL", OSPLAPIView),
            ("/aqs/OSPL/batch", OSPLBatchAPIView),
            ("/aqs/OSPLC1", OSPLC1APIView),
            ("/aqs/OSPLC1/batch", OSPLC1BatchAPIView),
            ("/aqs/OPSGA", OPSGAAPIView),
            ("/aqs/OPSGA/batch", OPSGABatchAPIView),
            ("/aqs/PHmeter", PHmeterAPIView),
            ("/aqs/PHmeter/batch", PHmeterBatchAPIView),
            ("/aqs/Kit", KitAPIView),
            ("/aqs/Kit/batch", KitBatchAPIView),
            ("/aqs/MultiGas", MultiGasAPIView),
            ("/aqs/MultiGas/batch", MultiGasBatchAPIView),
        ]
        for path, expected_view in expected_routes:
            self.assertIs(resolve(path).func.view_class, expected_view)
            self.assertIs(resolve(f"{path}/").func.view_class, expected_view)

    def test_panel_urls_are_not_available_from_ingestion_urlconf(self):
        with self.assertRaises(Exception):
            resolve("/admin/")

    def test_manage_wsgi_and_asgi_default_to_ingestion_settings(self):
        import manage
        import para_backend.asgi
        import para_backend.wsgi

        self.assertEqual(
            manage.DEFAULT_SETTINGS_MODULE, "para_backend.settings.ingestion"
        )
        self.assertEqual(
            para_backend.asgi.DEFAULT_SETTINGS_MODULE,
            "para_backend.settings.ingestion",
        )
        self.assertEqual(
            para_backend.wsgi.DEFAULT_SETTINGS_MODULE,
            "para_backend.settings.ingestion",
        )


class WireNormalizationTests(SimpleTestCase):
    factory = APIRequestFactory()

    def test_querydict_flattens_and_applies_aliases_without_mutation(self):
        spec = get_device_spec("OSPL")
        qd = QueryDict("name=42&temp=24.5&hum=41&pm10=65&no2=1012")
        normalized = normalize_wire_mapping(qd, spec)

        self.assertEqual(normalized["device_id"], "42")
        self.assertEqual(normalized["temperature"], "24.5")
        self.assertEqual(normalized["humidity"], "41")
        self.assertEqual(normalized["leq"], "65")
        self.assertEqual(normalized["pressure"], "1012")
        self.assertNotIn("name", normalized)

    def test_canonical_key_takes_precedence_over_alias(self):
        spec = get_device_spec("KIT")
        normalized = normalize_wire_mapping(
            {"dvc": 0, "device": "OSPM", "press": 999, "pressure": 1012, "name": 5},
            spec,
        )
        self.assertEqual(normalized["device"], "OSPM")
        self.assertEqual(normalized["pressure"], 1012)
        self.assertEqual(normalized["device_id"], 5)

    def test_legacy_kit_integer_dvc_codes_map_to_device_types(self):
        spec = get_device_spec("KIT")
        self.assertEqual(normalize_wire_mapping({"dvc": "0"}, spec)["device"], "SAPA")
        self.assertEqual(normalize_wire_mapping({"dvc": 1}, spec)["device"], "OSPM")
        self.assertEqual(normalize_wire_mapping({"dvc": "esps"}, spec)["device"], "ESPS")

    def test_json_single_item_list_is_never_unwrapped(self):
        spec = get_device_spec("OSPM")
        raw = {
            "device_id": 10,
            "total_batch": 1,
            "batch_id": 1,
            "data_h": [{"created_datetime": "2026-09-17T10:00:00+03:30", "pm10": 15}],
        }
        normalized = normalize_wire_mapping(raw, spec)
        self.assertIsInstance(normalized["data_h"], list)
        self.assertEqual(len(normalized["data_h"]), 1)

    def test_get_device_id_validation_errors(self):
        view = BaseInsertDataAPIView()
        view.device_code = "SAPA"
        view.request = self.factory.get("/aqs/SAPA/", {"pm10": "12"})
        with self.assertRaises(ValidationError):
            view.get_device_id()

        view2 = BaseInsertDataAPIView()
        view2.device_code = "SAPA"
        view2.request = self.factory.get("/aqs/SAPA/", {"name": "abc"})
        with self.assertRaises(ValidationError):
            view2.get_device_id()


@pytest.mark.django_db
def test_broker_failure_rolls_back_latest_data_atomically(mocker):
    factory = APIRequestFactory()
    dev = Device.objects.create(
        device_id=611,
        device_type=DeviceType.OSPM,
        status=DeviceStatus.PRODUCTION,
        station_name="RollbackStation",
        city="Tehran",
        province="Tehran",
    )
    mocker.patch(
        "para_backend.apps.api_ingestion.views.base.history_data_store.delay",
        side_effect=RuntimeError("RabbitMQ unavailable"),
    )

    request = factory.post(
        "/aqs/OSPM/",
        {"device_id": 611, "pm10": 22.0, "pm25": 11.0, "temperature": 20.0, "humidity": 40.0},
        format="json",
    )

    with pytest.raises(RuntimeError, match="RabbitMQ unavailable"):
        OSPMAPIView.as_view()(request)

    assert not LatestData.objects.filter(device=dev).exists()


@pytest.mark.django_db
def test_deactivated_parent_blocks_active_sub_device(mocker):
    factory = APIRequestFactory()
    parent = Device.objects.create(
        device_id=612,
        device_type=DeviceType.SAPA,
        status=DeviceStatus.DEACTIVATED,
    )
    SubDevice.objects.create(
        parent=parent,
        device_type=SubDeviceType.KIT,
        status=DeviceStatus.PRODUCTION,
    )
    history_delay = mocker.patch(
        "para_backend.apps.api_ingestion.views.base.history_data_store.delay"
    )

    request = factory.get(
        "/aqs/Kit/",
        {"name": "612", "dvc": "0", "spl": "55", "voc": "1.2", "press": "1010"},
    )
    response = KitAPIView.as_view()(request)

    assert response.status_code == 403
    history_delay.assert_not_called()


@pytest.mark.django_db
def test_municipality_forwarding_only_fires_for_production_data_status(mocker):
    factory = APIRequestFactory()
    dev = Device.objects.create(
        device_id=613,
        device_type=DeviceType.SAPA,
        status=DeviceStatus.PRODUCTION,
        station_name="MuniStation",
        city="Tehran",
        province="Tehran",
        forwards_to_municipality=True,
    )
    fwd = mocker.patch(
        "para_backend.apps.api_ingestion.views.base.forward_reading_to_municipality.delay"
    )
    mocker.patch(
        "para_backend.apps.api_ingestion.views.base.history_data_store.delay"
    )

    # Suspicious reading (error_code != 0) must NOT forward to municipality
    bad_req = factory.post(
        "/aqs/SAPA/",
        {
            "device_id": dev.device_id,
            "pm10": 20,
            "pm25": 10,
            "so2": 5,
            "no2": 5,
            "o3": 5,
            "co": 5,
            "temperature": 20,
            "humidity": 40,
            "error_code": 4,
        },
        format="json",
    )
    resp = SAPAAPIView.as_view()(bad_req)
    assert resp.status_code == 200
    fwd.assert_not_called()

    # Valid PRODUCTION reading DOES forward to municipality
    good_req = factory.post(
        "/aqs/SAPA/",
        {
            "device_id": dev.device_id,
            "pm10": 20,
            "pm25": 10,
            "so2": 5,
            "no2": 5,
            "o3": 5,
            "co": 5,
            "temperature": 20,
            "humidity": 40,
            "error_code": 0,
        },
        format="json",
    )
    resp2 = SAPAAPIView.as_view()(good_req)
    assert resp2.status_code == 200
    fwd.assert_called_once()
    assert fwd.call_args.args[0] == "SAPA"
    assert fwd.call_args.args[1]["device_id"] == dev.device_id


@pytest.mark.django_db
def test_online_rejects_float_device_id():
    factory = APIRequestFactory()
    Device.objects.create(
        device_id=10,
        device_type=DeviceType.OSPM,
        status=DeviceStatus.PRODUCTION,
        station_name="FloatCheck",
        city="Tehran",
        province="Tehran",
    )
    req = factory.post(
        "/aqs/OSPM/",
        {"device_id": 10.7, "pm10": 15.0, "pm25": 7.0, "temperature": 20.0, "humidity": 40.0},
        format="json",
    )
    resp = OSPMAPIView.as_view()(req)
    assert resp.status_code == 400
    assert "device_id" in resp.data


@pytest.mark.django_db(transaction=True)
def test_online_offline_db_error_is_savepoint_isolated_and_history_broker_failure_blocks_municipality(
    mocker,
):
    from django.db import DatabaseError

    factory = APIRequestFactory()
    dev = Device.objects.create(
        device_id=614,
        device_type=DeviceType.SAPA,
        status=DeviceStatus.PRODUCTION,
        station_name="SavepointStation",
        city="Tehran",
        province="Tehran",
        forwards_to_municipality=True,
    )
    fwd = mocker.patch(
        "para_backend.apps.api_ingestion.views.base.forward_reading_to_municipality.delay"
    )
    hist = mocker.patch(
        "para_backend.apps.api_ingestion.views.base.history_data_store.delay"
    )
    # Force a DB error inside offline tracking on first reading -> savepoint must isolate it
    mocker.patch(
        "para_backend.apps.device.offline_monitoring.OfflineDeviceService.get_last_real_seen",
        side_effect=DatabaseError("transient offline table error"),
    )
    payload = {
        "device_id": 614,
        "pm10": 20.0,
        "pm25": 10.0,
        "so2": 5.0,
        "no2": 5.0,
        "o3": 5.0,
        "co": 5.0,
        "temperature": 20.0,
        "humidity": 40.0,
        "error_code": 0,
    }
    resp = SAPAAPIView.as_view()(factory.post("/aqs/SAPA/", payload, format="json"))
    assert resp.status_code == 200
    assert LatestData.objects.filter(device=dev).exists()
    hist.assert_called_once()
    fwd.assert_called_once()

    # Now if history_data_store.delay fails on another device, municipality MUST NOT forward
    dev2 = Device.objects.create(
        device_id=615,
        device_type=DeviceType.SAPA,
        status=DeviceStatus.PRODUCTION,
        station_name="BrokerFailMuniStation",
        city="Tehran",
        province="Tehran",
        forwards_to_municipality=True,
    )
    fwd.reset_mock()
    hist.side_effect = RuntimeError("RabbitMQ down")
    payload2 = {**payload, "device_id": 615}
    with pytest.raises(RuntimeError, match="RabbitMQ down"):
        SAPAAPIView.as_view()(factory.post("/aqs/SAPA/", payload2, format="json"))
    assert not LatestData.objects.filter(device=dev2).exists()
    fwd.assert_not_called()


@pytest.mark.django_db
def test_healthy_online_streaming_performs_minimal_db_queries_with_empty_offline_config(
    mocker, django_assert_num_queries
):
    from datetime import timedelta
    from django.core.cache import cache
    from django.utils import timezone

    cache.clear()
    factory = APIRequestFactory()
    dev = Device.objects.create(
        device_id=616,
        device_type=DeviceType.OSPM,
        status=DeviceStatus.PRODUCTION,
        station_name="FastPathStation",
        city="Tehran",
        province="Tehran",
    )
    # Pre-seed an existing recent reading 5 minutes ago and warm the negative config cache
    LatestData.objects.create(
        device=dev,
        status=DataStatus.PRODUCTION,
        granularity=0,
        created_datetime=timezone.localtime(timezone.now()) - timedelta(minutes=5),
        data={"device_id": 616, "pm10": 15.0},
    )
    mocker.patch("para_backend.apps.api_ingestion.views.base.history_data_store.delay")
    from para_backend.apps.device.offline_monitoring import OfflineDeviceService

    OfflineDeviceService.get_effective_config()  # populates negative cache (exists=False)

    # Healthy steady-state insert under @pytest.mark.django_db:
    # 1 device lookup + outer atomic SAVEPOINT + 1 SELECT FOR UPDATE + 1 UPDATE + RELEASE SAVEPOINT = 5
    # (in production outside test tx: 3 queries + BEGIN/COMMIT; 0 offline queries, 0 inner savepoints!)
    req = factory.post(
        "/aqs/OSPM/",
        {"device_id": 616, "pm10": 18.0, "pm25": 9.0, "temperature": 21.0, "humidity": 42.0},
        format="json",
    )
    with django_assert_num_queries(5):
        resp = OSPMAPIView.as_view()(req)
    assert resp.status_code == 200


def test_test_api_returns_404_when_not_debug_or_test():
    from para_backend.apps.api_ingestion.views import test_api

    factory = APIRequestFactory()
    with override_settings(DEBUG=False, TEST=False):
        resp = test_api(factory.get("/aqs/test/"))
        assert resp.status_code == 404
    with override_settings(DEBUG=False, TEST=True):
        resp2 = test_api(factory.get("/aqs/test/", {"ok": "1"}))
        assert resp2.status_code == 200
