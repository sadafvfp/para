from datetime import timedelta

from django.utils import timezone
import pytest

from para_backend.apps.device.models import (
    DataStatus,
    Device,
    DeviceStatus,
    DeviceType,
    Granularity,
    LatestData,
    PHmeter,
    SAPA,
)
from para_backend.apps.device.registry import DEVICE_REGISTRY, get_device_spec
from para_backend.apps.device.services import HistoryDataService, IngestionService
from para_backend.apps.device.utils import apply_device_resolution, apply_resolution


class TestApplyResolution:
    @pytest.mark.parametrize(
        "value, resolution, expected",
        [
            (20.14, 0.1, 20.1),
            (20.15, 0.1, 20.2),
            (20.16, 0.1, 20.2),
            (1.254, 0.01, 1.25),
            (1.255, 0.01, 1.26),
            (179.4, 1, 179.0),
            (179.5, 1, 180.0),
            (20.26, 0.5, 20.5),
            (-0.04, 0.1, 0.0),
            (None, 0.1, None),
            (12.345, None, 12.345),
        ],
    )
    def test_rounding_steps(self, value, resolution, expected):
        result = apply_resolution(value, resolution)
        if expected is None:
            assert result is None
        else:
            assert result == expected

    def test_invalid_resolution_raises(self):
        with pytest.raises(ValueError):
            apply_resolution(10.0, 0)
        with pytest.raises(ValueError):
            apply_resolution(10.0, -0.1)
        with pytest.raises(ValueError):
            apply_resolution(10.0, True)


class TestDeviceRegistryResolutions:
    def test_every_measurement_field_on_every_device_has_positive_resolution(self):
        for code, spec in DEVICE_REGISTRY.items():
            missing = [
                f for f in spec.measurement_fields if f not in spec.resolutions
            ]
            assert not missing, f"{code} is missing resolutions for: {missing}"
            for field_name in spec.measurement_fields:
                step = spec.resolutions[field_name]
                assert step > 0

    def test_apply_device_resolution_is_non_mutating_and_ignores_metadata(self):
        spec = get_device_spec("SAPA")
        raw = {
            "device_id": 10,
            "co": 20.149,
            "pm10": 45.67,
            "flow": 1.256,
            "error_code": 3,
        }
        resolved = apply_device_resolution(spec, raw)

        assert resolved is not raw
        assert raw["co"] == 20.149
        assert resolved["co"] == 20.1
        assert resolved["pm10"] == 45.7
        assert resolved["flow"] == 1.26
        assert resolved["device_id"] == 10
        assert resolved["error_code"] == 3


class TestResolutionDuringDatabaseSave:
    @pytest.mark.django_db
    def test_online_and_interpolated_readings_save_with_resolution(self):
        dev = Device.objects.create(
            device_id=850,
            device_type=DeviceType.SAPA,
            status=DeviceStatus.PRODUCTION,
            station_name="ResStation",
            city="Tehran",
            province="Tehran",
        )
        spec = get_device_spec("SAPA")

        # Value slightly over upper threshold (1000.04) must STILL be classified SUSPICIOUS
        # before resolution rounds it to 1000.0
        susp = IngestionService.prepare_reading(
            dev,
            {
                "pm10": 1000.04,
                "pm25": 10.14,
                "so2": 5.04,
                "no2": 10.06,
                "o3": 15.15,
                "co": 20.14,
                "temperature": 22.36,
                "humidity": 40.44,
                "flow": 1.256,
            },
            spec=spec,
        )
        assert susp["status"] == DataStatus.SUSPICIOUS
        assert susp["co"] == 20.1
        assert susp["flow"] == 1.26

        latest_susp = LatestData.objects.get(
            device=dev,
            sub_device__isnull=True,
            status=DataStatus.SUSPICIOUS,
            granularity=Granularity.THREE_MINUTE,
        )
        assert latest_susp.data["co"] == 20.1
        assert latest_susp.data["pm25"] == 10.1
        assert latest_susp.data["flow"] == 1.26

        # Interpolation produces 1/3 fractions (e.g., 10 -> 20 in 3 steps = 13.3333...);
        # resolution must quantize interpolated rows as well as the real reading.
        base = timezone.datetime(
            2026, 9, 18, 10, 0, tzinfo=timezone.get_current_timezone()
        )
        HistoryDataService.store_reading(
            "SAPA",
            interpolate=True,
            data_status=DataStatus.PRODUCTION,
            validated_data={
                "device_id": 850,
                "pm10": 20.0,
                "pm25": 10.0,
                "co": 20.14,
                "flow": 1.256,
                "created_datetime": base + timedelta(minutes=9),
            },
            prev_dt=base,
            prev_data={"pm10": 10.0, "pm25": 10.0, "co": 10.0, "flow": 1.0},
        )

        rows = list(SAPA.objects.filter(device_id=850).order_by("created_datetime"))
        assert len(rows) == 3
        # Interpolated step 1: 10 + (20-10)/3 = 13.3333... -> 13.3
        assert rows[0].is_interpolated is True
        assert rows[0].pm10 == 13.3
        assert rows[0].co == 13.4  # 10 + (20.1 - 10)/3 = 13.3666... -> 13.4
        assert rows[0].flow == 1.09  # 1.0 + (1.26 - 1.0)/3 = 1.0866... -> 1.09
        # Real row
        assert rows[2].is_interpolated is False
        assert rows[2].co == 20.1
        assert rows[2].flow == 1.26

    @pytest.mark.django_db
    def test_batch_readings_save_with_resolution(self):
        dev = Device.objects.create(
            device_id=851,
            device_type=DeviceType.PHMETER,
            status=DeviceStatus.PRODUCTION,
            station_name="WaterResStation",
            city="Tehran",
            province="Tehran",
        )
        spec = get_device_spec("PHMETER")
        ts = (timezone.localtime(timezone.now()) - timedelta(minutes=15)).replace(
            minute=0, second=0, microsecond=0
        )

        result = HistoryDataService.process_batch(
            spec=spec,
            device_info=dev,
            validated_payload={
                "device_id": 851,
                "total_batch": 1,
                "batch_id": 1,
                "data_h": [
                    {
                        "created_datetime": ts,
                        "ph": 7.126,
                        "ph_avg": 7.124,
                        "temperature": 19.46,
                        "error_code": 0,
                    }
                ],
                "data_s": [],
            },
        )
        assert result["inserted"] == 1

        row = PHmeter.objects.get(device_id=851, created_datetime=ts)
        assert row.ph == 7.13
        assert row.ph_avg == 7.12
        assert row.temperature == 19.5

        latest = LatestData.objects.get(
            device=dev,
            sub_device__isnull=True,
            status=DataStatus.PRODUCTION,
            granularity=Granularity.THREE_MINUTE,
        )
        assert latest.data["ph"] == 7.13
        assert latest.data["temperature"] == 19.5
