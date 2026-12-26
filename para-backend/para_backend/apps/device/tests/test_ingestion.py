from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
import pytest

from para_backend.apps.device.exceptions import DataDropped
from para_backend.apps.device.models import (
    DataStatus,
    Device,
    DeviceCategory,
    DeviceStatus,
    DeviceType,
    Granularity,
    Kit,
    LatestData,
    MultiGas,
    OPSGA,
    OSPL,
    SAPA,
    SubDevice,
    SubDeviceType,
)
from para_backend.apps.device.registry import get_device_spec
from para_backend.apps.device.services import (
    HistoryDataService,
    IngestionService,
    LatestDataService,
)


@pytest.fixture
def info(db):
    return Device.objects.create(
        device_id=136,
        device_type=DeviceType.SAPA,
        status=DeviceStatus.PRODUCTION,
        station_name="Azadi",
        city="Tehran",
        province="Tehran",
        is_opm=False,
        forwards_to_municipality=False,
    )


@pytest.fixture
def sub_info(db, info):
    return SubDevice.objects.create(
        device_type=SubDeviceType.KIT,
        parent=info,
        status=DeviceStatus.PRODUCTION,
    )


class TestDeviceAndSubDeviceModels:
    @pytest.mark.django_db
    def test_device_resolves_category_and_slug(self, info):
        assert info.category == DeviceCategory.AIR
        assert info.slug == "azadi-tehran-tehran"

    @pytest.mark.django_db
    def test_production_device_requires_station_city_province(self):
        dev = Device(
            device_id=500,
            device_type=DeviceType.OSPM,
            status=DeviceStatus.PRODUCTION,
        )
        with pytest.raises(ValidationError):
            dev.full_clean()

    @pytest.mark.django_db
    def test_device_validates_coordinates_and_calibration(self):
        dev = Device(
            device_id=501,
            device_type=DeviceType.OSPM,
            status=DeviceStatus.TEST,
            latitude=95.0,
        )
        with pytest.raises(ValidationError):
            dev.full_clean()

        dev_bad_cal = Device(
            device_id=502,
            device_type=DeviceType.OSPM,
            status=DeviceStatus.TEST,
            calibration_factors={"pm10": {"operation": "/", "value": 0}},
        )
        with pytest.raises(ValidationError):
            dev_bad_cal.full_clean()

    @pytest.mark.django_db
    def test_subdevice_enforces_one_per_type_per_parent(self, info, sub_info):
        assert sub_info.category == DeviceCategory.AIR
        assert str(sub_info) == f"KIT ({info})"

        with pytest.raises(IntegrityError):
            with transaction.atomic():
                SubDevice.objects.create(
                    device_type=SubDeviceType.KIT,
                    parent=info,
                    status=DeviceStatus.PRODUCTION,
                )

        # A different sub-device type on the same parent is allowed
        mg = SubDevice.objects.create(
            device_type=SubDeviceType.MULTI_GAS,
            parent=info,
            status=DeviceStatus.PRODUCTION,
        )
        assert mg.category == DeviceCategory.AIR


class TestLatestDataServiceMainDevice:
    @pytest.mark.django_db
    def test_first_reading_is_accepted(self, info):
        now = timezone.now()
        payload = {
            "device_id": 136,
            "pm10": 20.0,
            "pm25": 10.0,
            "created_datetime": now,
        }

        accepted, prev_dt, prev_data = LatestDataService.try_accept_and_store(
            device_info=info,
            status=DataStatus.PRODUCTION,
            payload=payload,
            min_gap=timedelta(minutes=3),
        )

        assert accepted is True
        assert prev_dt is None
        assert prev_data is None

        row = LatestData.objects.get(
            device=info,
            sub_device__isnull=True,
            status=DataStatus.PRODUCTION,
            granularity=Granularity.THREE_MINUTE,
        )
        assert row.created_datetime == now
        assert row.data["pm10"] == 20.0
        assert row.data["pm25"] == 10.0

    @pytest.mark.django_db
    def test_existing_reading_less_than_min_gap_is_rejected(self, info):
        previous = timezone.now()
        LatestData.objects.create(
            device=info,
            status=DataStatus.PRODUCTION,
            granularity=Granularity.THREE_MINUTE,
            created_datetime=previous,
            data={"device_id": 136, "pm10": 20},
        )

        accepted, prev_dt, prev_data = LatestDataService.try_accept_and_store(
            device_info=info,
            status=DataStatus.PRODUCTION,
            payload={
                "device_id": 136,
                "pm10": 30,
                "created_datetime": previous + timedelta(minutes=2),
            },
            min_gap=timedelta(minutes=3),
        )

        assert accepted is False
        assert prev_dt is None
        assert prev_data is None

        row = LatestData.objects.get(
            device=info,
            sub_device__isnull=True,
            status=DataStatus.PRODUCTION,
            granularity=Granularity.THREE_MINUTE,
        )
        assert row.created_datetime == previous
        assert row.data["pm10"] == 20

    @pytest.mark.django_db
    def test_reading_exactly_min_gap_is_accepted(self, info):
        previous = timezone.now()
        LatestData.objects.create(
            device=info,
            status=DataStatus.PRODUCTION,
            granularity=Granularity.THREE_MINUTE,
            created_datetime=previous,
            data={"pm10": 20},
        )
        new_time = previous + timedelta(minutes=3)

        accepted, prev_dt, prev_data = LatestDataService.try_accept_and_store(
            device_info=info,
            status=DataStatus.PRODUCTION,
            payload={"device_id": 136, "pm10": 30, "created_datetime": new_time},
            min_gap=timedelta(minutes=3),
        )

        assert accepted is True
        assert prev_dt == previous
        assert prev_data == {"pm10": 20}

        row = LatestData.objects.get(
            device=info,
            sub_device__isnull=True,
            status=DataStatus.PRODUCTION,
            granularity=Granularity.THREE_MINUTE,
        )
        assert row.created_datetime == new_time
        assert row.data["pm10"] == 30

    @pytest.mark.django_db
    def test_suspicious_and_production_have_independent_latest_rows(self, info):
        now = timezone.now()
        LatestData.objects.create(
            device=info,
            status=DataStatus.PRODUCTION,
            granularity=Granularity.THREE_MINUTE,
            created_datetime=now,
            data={"pm10": 20},
        )
        LatestData.objects.create(
            device=info,
            status=DataStatus.SUSPICIOUS,
            granularity=Granularity.THREE_MINUTE,
            created_datetime=now,
            data={"pm10": 5000},
        )

        assert (
            LatestData.objects.filter(
                device=info,
                sub_device__isnull=True,
                granularity=Granularity.THREE_MINUTE,
            ).count()
            == 2
        )


class TestLatestDataServiceSubDevice:
    @pytest.mark.django_db
    def test_sub_device_latest_always_stores_parent_device(self, info, sub_info):
        now = timezone.now()
        payload = {
            "parent_device_id": info.device_id,
            "parent_device_type": info.device_type,
            "spl": 55.0,
            "voc": 1.2,
            "pressure": 1010.0,
            "created_datetime": now,
        }

        accepted, prev_dt, prev_data = LatestDataService.try_accept_and_store(
            device_info=sub_info,
            status=DataStatus.PRODUCTION,
            payload=payload,
            min_gap=timedelta(minutes=3),
        )

        assert accepted is True
        assert prev_dt is None
        assert prev_data is None

        row = LatestData.objects.get(
            sub_device=sub_info,
            status=DataStatus.PRODUCTION,
            granularity=Granularity.THREE_MINUTE,
        )
        assert row.device == info
        assert row.sub_device == sub_info
        assert row.data["spl"] == 55.0

    @pytest.mark.django_db
    def test_parent_and_sub_device_coexist_and_query_together_by_parent(
        self, info, sub_info
    ):
        now = timezone.now()

        LatestDataService.try_accept_and_store(
            device_info=info,
            status=DataStatus.PRODUCTION,
            payload={"device_id": info.device_id, "pm10": 25.0, "created_datetime": now},
            min_gap=timedelta(minutes=3),
        )
        LatestDataService.try_accept_and_store(
            device_info=sub_info,
            status=DataStatus.PRODUCTION,
            payload={
                "parent_device_id": info.device_id,
                "parent_device_type": info.device_type,
                "spl": 61.5,
                "created_datetime": now,
            },
            min_gap=timedelta(minutes=3),
        )

        station_rows = list(
            LatestData.objects.filter(
                device=info,
                status=DataStatus.PRODUCTION,
                granularity=Granularity.THREE_MINUTE,
            ).select_related("sub_device")
        )
        assert len(station_rows) == 2

        parent_row = next(r for r in station_rows if r.sub_device is None)
        sub_row = next(r for r in station_rows if r.sub_device == sub_info)
        assert parent_row.data["pm10"] == 25.0
        assert sub_row.data["spl"] == 61.5

    @pytest.mark.django_db
    def test_sub_device_min_gap_enforcement(self, info, sub_info):
        previous = timezone.now()
        LatestData.objects.create(
            device=info,
            sub_device=sub_info,
            status=DataStatus.PRODUCTION,
            granularity=Granularity.THREE_MINUTE,
            created_datetime=previous,
            data={"spl": 50.0},
        )

        accepted, _, _ = LatestDataService.try_accept_and_store(
            device_info=sub_info,
            status=DataStatus.PRODUCTION,
            payload={"spl": 52.0, "created_datetime": previous + timedelta(minutes=2)},
            min_gap=timedelta(minutes=3),
        )
        assert accepted is False

        accepted_ok, prev_dt, prev_data = LatestDataService.try_accept_and_store(
            device_info=sub_info,
            status=DataStatus.PRODUCTION,
            payload={"spl": 54.0, "created_datetime": previous + timedelta(minutes=3)},
            min_gap=timedelta(minutes=3),
        )
        assert accepted_ok is True
        assert prev_dt == previous
        assert prev_data == {"spl": 50.0}

    @pytest.mark.django_db
    def test_sub_device_parent_reassignment_updates_latest_data_cleanly(
        self, info, sub_info
    ):
        now = timezone.now()
        LatestDataService.try_accept_and_store(
            device_info=sub_info,
            status=DataStatus.PRODUCTION,
            payload={"spl": 52.0, "created_datetime": now},
            min_gap=timedelta(minutes=3),
        )
        new_parent = Device.objects.create(
            device_id=137,
            device_type=DeviceType.SAPA,
            status=DeviceStatus.PRODUCTION,
            station_name="NewParent",
            city="Tehran",
            province="Tehran",
        )
        sub_info.parent = new_parent
        sub_info.save(update_fields=["parent"])

        accepted, prev_dt, _ = LatestDataService.try_accept_and_store(
            device_info=sub_info,
            status=DataStatus.PRODUCTION,
            payload={"spl": 58.0, "created_datetime": now + timedelta(minutes=5)},
            min_gap=timedelta(minutes=3),
        )
        assert accepted is True
        assert prev_dt == now
        row = LatestData.objects.get(
            sub_device=sub_info,
            status=DataStatus.PRODUCTION,
            granularity=Granularity.THREE_MINUTE,
        )
        assert row.device == new_parent
        assert row.data["spl"] == 58.0


class TestIngestionServiceClassification:
    @pytest.mark.django_db
    def test_out_of_range_production_becomes_suspicious(self, info):
        spec = get_device_spec("SAPA")
        over_limit = spec.thresholds["pm10"][1] + 1.0
        result = IngestionService.prepare_reading(
            info,
            {"pm10": over_limit, "pm25": 20.0},
            spec=spec,
        )
        assert result["status"] == DataStatus.SUSPICIOUS

    @pytest.mark.django_db
    def test_nonzero_error_code_overrides_valid_measurements_as_suspicious(self, info):
        spec = get_device_spec("SAPA")
        result = IngestionService.prepare_reading(
            info,
            {"pm10": 25.0, "pm25": 12.0, "error_code": 3},
            spec=spec,
        )
        assert result["status"] == DataStatus.SUSPICIOUS
        assert result["error_code"] == 3

    @pytest.mark.django_db
    def test_zero_error_code_stays_production(self, info):
        spec = get_device_spec("SAPA")
        result = IngestionService.prepare_reading(
            info,
            {"pm10": 25.0, "pm25": 12.0, "error_code": 0},
            spec=spec,
        )
        assert result["status"] == DataStatus.PRODUCTION
        assert result["error_code"] == 0

    @pytest.mark.django_db
    def test_test_device_keeps_test_status_even_with_error_code(self, info):
        info.status = DeviceStatus.TEST
        info.save(update_fields=["status"])
        spec = get_device_spec("SAPA")

        result = IngestionService.prepare_reading(
            info,
            {"pm10": 9999.0, "error_code": 7},
            spec=spec,
        )
        assert result["status"] == DataStatus.TEST

    @pytest.mark.django_db
    def test_duplicate_within_min_gap_raises_data_dropped(self, info):
        spec = get_device_spec("SAPA")
        IngestionService.prepare_reading(info, {"pm10": 25.0}, spec=spec)
        with pytest.raises(DataDropped):
            IngestionService.prepare_reading(info, {"pm10": 26.0}, spec=spec)


class TestHistoryDataServiceInterpolation:
    def test_interpolate_only_numeric_measurement_fields_never_error_code(self):
        spec = get_device_spec("SAPA")
        identity = {"device_id": 136}
        start = timezone.datetime(
            2026, 9, 17, 10, 0, tzinfo=timezone.get_current_timezone()
        )
        end = start + timedelta(minutes=9)

        rows = HistoryDataService._interpolate(
            spec,
            identity,
            prev_data={"device_id": 136, "pm10": 10.0, "pm25": 20.0, "error_code": 0},
            new_data={"device_id": 136, "pm10": 40.0, "pm25": 50.0, "error_code": 5},
            start=start,
            end=end,
            interval=timedelta(minutes=3),
        )

        assert len(rows) == 2
        assert rows[0].created_datetime == start + timedelta(minutes=3)
        assert rows[1].created_datetime == start + timedelta(minutes=6)
        assert rows[0].pm10 == pytest.approx(20.0)
        assert rows[1].pm10 == pytest.approx(30.0)
        assert rows[0].pm25 == pytest.approx(30.0)
        assert rows[1].pm25 == pytest.approx(40.0)
        for row in rows:
            assert row.device_id == 136
            assert row.status == DataStatus.PRODUCTION
            assert row.is_interpolated is True
            assert row.error_code is None

    @pytest.mark.django_db
    def test_store_reading_respects_interpolate_flag_and_status(self):
        base = timezone.datetime(
            2026, 9, 17, 10, 0, tzinfo=timezone.get_current_timezone()
        )
        # interpolate=False -> 1 row only
        HistoryDataService.store_reading(
            "SAPA",
            interpolate=False,
            data_status=DataStatus.PRODUCTION,
            validated_data={
                "device_id": 801,
                "pm10": 40.0,
                "pm25": 20.0,
                "flow": 1.4,
                "error_code": 0,
                "created_datetime": base + timedelta(minutes=9),
            },
            prev_dt=base,
            prev_data={"pm10": 10.0, "pm25": 5.0},
        )
        assert SAPA.objects.filter(device_id=801).count() == 1

        # interpolate=True with PRODUCTION -> 2 interpolated + 1 real = 3 rows
        HistoryDataService.store_reading(
            "SAPA",
            interpolate=True,
            data_status=DataStatus.PRODUCTION,
            validated_data={
                "device_id": 802,
                "pm10": 40.0,
                "pm25": 20.0,
                "flow": 1.6,
                "error_code": 0,
                "created_datetime": base + timedelta(minutes=9),
            },
            prev_dt=base,
            prev_data={"pm10": 10.0, "pm25": 5.0, "flow": 1.0},
        )
        rows = list(SAPA.objects.filter(device_id=802).order_by("created_datetime"))
        assert len(rows) == 3
        assert rows[0].is_interpolated is True
        assert rows[0].error_code is None
        assert rows[1].is_interpolated is True
        assert rows[2].is_interpolated is False
        assert rows[2].flow == pytest.approx(1.6)

        # SUSPICIOUS never interpolates even when interpolate=True
        HistoryDataService.store_reading(
            "SAPA",
            interpolate=True,
            data_status=DataStatus.SUSPICIOUS,
            validated_data={
                "device_id": 803,
                "pm10": 999.0,
                "error_code": 2,
                "created_datetime": base + timedelta(minutes=9),
            },
            prev_dt=base,
            prev_data={"pm10": 10.0},
        )
        assert SAPA.objects.filter(device_id=803).count() == 1

        # Gap >= max_gap (4h) does not interpolate
        HistoryDataService.store_reading(
            "SAPA",
            interpolate=True,
            data_status=DataStatus.PRODUCTION,
            validated_data={
                "device_id": 804,
                "pm10": 30.0,
                "created_datetime": base + timedelta(hours=4),
            },
            prev_dt=base,
            prev_data={"pm10": 10.0},
        )
        assert SAPA.objects.filter(device_id=804).count() == 1

    @pytest.mark.django_db
    def test_store_reading_for_sub_devices_uses_plain_parent_keys(self):
        ts = timezone.datetime(
            2026, 9, 17, 11, 0, tzinfo=timezone.get_current_timezone()
        )
        HistoryDataService.store_reading(
            "KIT",
            interpolate=False,
            data_status=DataStatus.PRODUCTION,
            validated_data={
                "parent_device_id": 901,
                "parent_device_type": "SAPA",
                "spl": 58.2,
                "voc": 0.4,
                "pressure": 1012.3,
                "error_code": 0,
                "created_datetime": ts,
            },
        )
        kit_row = Kit.objects.get(
            parent_device_id=901, parent_device_type="SAPA", created_datetime=ts
        )
        assert kit_row.spl == pytest.approx(58.2)
        assert kit_row.pressure == pytest.approx(1012.3)

        HistoryDataService.store_reading(
            "MULTI_GAS",
            interpolate=False,
            data_status=DataStatus.PRODUCTION,
            validated_data={
                "parent_device_id": 901,
                "parent_device_type": "SAPA",
                "nh3": 1.1,
                "voc": 0.8,
                "created_datetime": ts,
            },
        )
        mg_row = MultiGas.objects.get(
            parent_device_id=901, parent_device_type="SAPA", created_datetime=ts
        )
        assert mg_row.nh3 == pytest.approx(1.1)
        assert mg_row.voc == pytest.approx(0.8)

    def test_flow_field_only_exists_on_air_and_stack_models(self):
        for code in ("SAPA", "OSPM", "ESPS", "SATA", "OPSGA"):
            assert "flow" in get_device_spec(code).measurement_fields
        for code in ("SATA2", "OSPL", "OSPLC1", "PHMETER", "KIT", "MULTI_GAS"):
            assert "flow" not in get_device_spec(code).measurement_fields
        assert hasattr(OPSGA, "flow")
        assert not hasattr(OSPL, "flow")
