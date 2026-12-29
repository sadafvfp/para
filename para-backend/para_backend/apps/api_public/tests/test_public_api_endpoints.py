from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
import pytest
from rest_framework.test import APIClient

from para_backend.apps.custom.serializers.fields import to_persian_string
from para_backend.apps.device.access_control import StationAccessService
from para_backend.apps.device.models import (
    DataStatus,
    Device,
    DeviceStatus,
    DeviceType,
    Granularity,
    Kit,
    LatestData,
    OPSGA,
    OSPL,
    OSPLC1,
    PHmeter,
    SATA2,
    SubDevice,
    SubDeviceType,
)
from para_backend.apps.device.services import ContinuousAggregateService

User = get_user_model()


def _make_station(
    device_id,
    *,
    device_type=DeviceType.SAPA,
    province="فارس",
    city="شیراز",
    station_name=None,
):
    return Device.objects.create(
        device_type=device_type,
        device_id=device_id,
        status=DeviceStatus.PRODUCTION,
        province=province,
        city=city,
        station_name=station_name or f"Station-{device_type}-{device_id}",
    )


@override_settings(ROOT_URLCONF="para_backend.urls.api")
class TestLatestMapAccessAndDisplayTimestamps(TestCase):
    def test_public_map_latest_rules_and_serializer_timestamp_shifts(self):
        tz = timezone.get_current_timezone()
        base_10 = timezone.localtime(timezone.now()).replace(
            hour=10, minute=0, second=0, microsecond=0
        )
        yesterday_10 = base_10 - timedelta(days=1)
        midnight = base_10.replace(hour=0)

        air_allowed = _make_station(9101, device_type=DeviceType.SAPA, station_name="AirA")
        air_other = _make_station(9102, device_type=DeviceType.OSPM, station_name="AirB")
        sound_ospl = _make_station(9103, device_type=DeviceType.OSPL, station_name="SoundA")
        stack_dev = _make_station(9104, device_type=DeviceType.OPSGA, station_name="StackA")
        weather_dev = _make_station(9105, device_type=DeviceType.SATA2, station_name="WeatherA")
        water_dev = _make_station(9106, device_type=DeviceType.PHMETER, station_name="WaterA")

        user = User.objects.create_user(username="map.user", password="TestPassword123!")
        StationAccessService.grant_device(air_allowed, user=user)
        StationAccessService.grant_device(sound_ospl, user=user)
        StationAccessService.grant_device(stack_dev, user=user)

        # Air LatestData across 3m, 1h, 12h, 24h, Daily
        LatestData.objects.create(
            device=air_allowed,
            granularity=Granularity.THREE_MINUTE,
            status=DataStatus.PRODUCTION,
            created_datetime=base_10,
            data={"pm10": 30.0, "pm25": 12.0, "temperature": 20.0, "humidity": 40.0},
        )
        LatestData.objects.create(
            device=air_other,
            granularity=Granularity.THREE_MINUTE,
            status=DataStatus.PRODUCTION,
            created_datetime=base_10,
            data={"pm10": 50.0, "pm25": 20.0, "temperature": 22.0, "humidity": 35.0},
        )
        LatestData.objects.create(
            device=air_allowed,
            granularity=Granularity.HOURLY,
            status=DataStatus.PRODUCTION,
            created_datetime=base_10,
            data={"pm10": 30.0, "pm25": 12.0, "temperature": 20.0, "humidity": 40.0},
        )
        LatestData.objects.create(
            device=air_other,
            granularity=Granularity.HOURLY,
            status=DataStatus.PRODUCTION,
            created_datetime=base_10,
            data={"pm10": 50.0, "pm25": 20.0, "temperature": 22.0, "humidity": 35.0},
        )
        LatestData.objects.create(
            device=air_allowed,
            granularity=Granularity.TWELVE_HOURS,
            status=DataStatus.PRODUCTION,
            created_datetime=base_10,
            data={"pm10": 30.0, "pm25": 12.0},
        )
        LatestData.objects.create(
            device=air_allowed,
            granularity=Granularity.DAILY,
            status=DataStatus.PRODUCTION,
            created_datetime=yesterday_10,
            data={"pm10": 30.0, "pm25": 12.0},
        )

        # Sound LatestData: 30m (10:00 -> displays 10:30) and Daily Ldn (00:00 -> stays 00:00)
        LatestData.objects.create(
            device=sound_ospl,
            granularity=Granularity.THIRTY_MINUTE,
            status=DataStatus.PRODUCTION,
            created_datetime=base_10,
            data={"leq": 64.5, "temperature": 21.0, "humidity": 40.0, "pressure": 101.2},
        )
        LatestData.objects.create(
            device=sound_ospl,
            granularity=Granularity.DAILY,
            status=DataStatus.PRODUCTION,
            created_datetime=midnight,
            data={"leq": 68.1, "daytime_leq": 65.0, "nighttime_leq": 59.0},
        )

        # Stack / Weather / Water (3-minute only)
        LatestData.objects.create(
            device=stack_dev,
            granularity=Granularity.THREE_MINUTE,
            status=DataStatus.PRODUCTION,
            created_datetime=base_10,
            data={"co": 12.3, "so2": 5.5, "o2": 18.2, "temperature": 120.0},
        )
        LatestData.objects.create(
            device=weather_dev,
            granularity=Granularity.THREE_MINUTE,
            status=DataStatus.PRODUCTION,
            created_datetime=base_10,
            data={"temperature": 19.5, "humidity": 44.0, "wind_speed": 3.2},
        )
        LatestData.objects.create(
            device=water_dev,
            granularity=Granularity.THREE_MINUTE,
            status=DataStatus.PRODUCTION,
            created_datetime=base_10,
            data={"ph": 7.2, "temperature": 16.4},
        )

        anon = APIClient()

        # Anonymous gets ALL production stations for hourly / 12h / daily / 30m
        hourly_pub = anon.get("/kwz/air/?granularity=1")
        assert hourly_pub.status_code == 200
        assert {r["device"]["slug"] for r in hourly_pub.data} == {
            air_allowed.slug,
            air_other.slug,
        }
        # Hourly 10:00 stored in DB displays as 11:00 in serializer
        assert hourly_pub.data[0]["created_datetime"] == to_persian_string(
            base_10 + timedelta(hours=1), tz
        )

        # Air Daily yesterday 10:00 stored in DB displays as TODAY 11:00 in serializer
        daily_pub = anon.get("/kwz/air/?granularity=2")
        assert daily_pub.status_code == 200
        assert daily_pub.data[0]["created_datetime"] == to_persian_string(
            yesterday_10 + timedelta(days=1, hours=1), tz
        )
        assert daily_pub.data[0]["created_datetime"].endswith(" 11:00:00")

        # Sound 30m displays as 10:30, Sound Daily Ldn stays at 00:00
        sound_30m = anon.get("/kwz/sound/")
        assert sound_30m.status_code == 200
        assert sound_30m.data[0]["created_datetime"] == to_persian_string(
            base_10 + timedelta(minutes=30), tz
        )
        assert sound_30m.data[0]["data"]["leq"] == 64.5

        sound_daily = anon.get("/kwz/sound/?granularity=2")
        assert sound_daily.status_code == 200
        assert sound_daily.data[0]["created_datetime"] == to_persian_string(midnight, tz)
        assert sound_daily.data[0]["created_datetime"].endswith(" 00:00:00")

        # Anonymous is blocked on granularity=0 (3-minute) across all categories
        assert anon.get("/kwz/air/?granularity=0").status_code in (401, 403)
        assert anon.get("/kwz/stack/").status_code in (401, 403)
        assert anon.get("/kwz/weather/").status_code in (401, 403)
        assert anon.get("/kwz/water/").status_code in (401, 403)

        # Authenticated user gets granularity=0 strictly for their granted stations
        auth = APIClient()
        auth.force_authenticate(user=user)
        air_3m = auth.get("/kwz/air/?granularity=0")
        assert air_3m.status_code == 200
        assert [r["device"]["slug"] for r in air_3m.data] == [air_allowed.slug]
        assert air_3m.data[0]["created_datetime"] == to_persian_string(base_10, tz)

        stack_3m = auth.get("/kwz/stack/")
        assert stack_3m.status_code == 200
        assert len(stack_3m.data) == 1
        assert stack_3m.data[0]["data"]["o2"] == 18.2

        # User has no weather/water grants -> receives empty list (not other users' stations)
        assert auth.get("/kwz/weather/").data == []
        assert auth.get("/kwz/water/").data == []

        # Toggling PUBLIC_3M_LATEST_ENABLED=True opens granularity=0 publicly
        with override_settings(PUBLIC_3M_LATEST_ENABLED=True):
            pub_3m = anon.get("/kwz/air/?granularity=0")
            assert pub_3m.status_code == 200
            assert {r["device"]["slug"] for r in pub_3m.data} == {
                air_allowed.slug,
                air_other.slug,
            }

    def test_single_station_page_returns_device_granularities_and_sub_devices(self):
        now = timezone.localtime(timezone.now()).replace(
            hour=10, minute=0, second=0, microsecond=0
        )
        parent = _make_station(9201, device_type=DeviceType.SAPA, station_name="MainAir")
        kit = SubDevice.objects.create(
            device_type=SubDeviceType.KIT,
            parent=parent,
            status=DeviceStatus.PRODUCTION,
        )
        user = User.objects.create_user(username="single.user", password="TestPassword123!")
        StationAccessService.grant_device(parent, user=user)

        LatestData.objects.create(
            device=parent,
            granularity=Granularity.THREE_MINUTE,
            status=DataStatus.PRODUCTION,
            created_datetime=now,
            data={"pm10": 45.0, "pm25": 18.0},
        )
        LatestData.objects.create(
            device=parent,
            granularity=Granularity.HOURLY,
            status=DataStatus.PRODUCTION,
            created_datetime=now,
            data={"pm10": 40.0, "pm25": 16.0},
        )
        LatestData.objects.create(
            device=parent,
            sub_device=kit,
            granularity=Granularity.THREE_MINUTE,
            status=DataStatus.PRODUCTION,
            created_datetime=now,
            data={"spl": 58.2, "voc": 1.4, "pressure": 101.0},
        )

        client = APIClient()
        client.force_authenticate(user=user)
        resp = client.get(f"/kwz/station/air/{parent.slug}/")
        assert resp.status_code == 200
        assert resp.data["device"]["id"] == parent.pk
        assert resp.data["device"]["slug"] == parent.slug
        assert len(resp.data["granularities"]) == 2
        hourly_row = next(
            g for g in resp.data["granularities"] if g["granularity"] == Granularity.HOURLY
        )
        assert hourly_row["created_datetime"].endswith(" 11:00:00")
        assert len(resp.data["sub_devices"]) == 1
        assert resp.data["sub_devices"][0]["device_type"] == SubDeviceType.KIT
        assert resp.data["sub_devices"][0]["readings"][0]["data"]["voc"] == 1.4

    def test_public_station_category_counts_endpoint(self):
        # Create production stations across categories plus TEST/DEACTIVATED and a SubDevice
        air_1 = _make_station(9401, device_type=DeviceType.SAPA, station_name="CountAir1")
        _make_station(9402, device_type=DeviceType.OSPM, station_name="CountAir2")
        _make_station(9403, device_type=DeviceType.OSPL, station_name="CountSound1")
        _make_station(9404, device_type=DeviceType.OPSGA, station_name="CountStack1")
        _make_station(9405, device_type=DeviceType.SATA2, station_name="CountWeather1")
        # Intentionally 0 production water stations to verify zero-count key is still returned

        # Non-production devices and sub-devices must NOT be counted
        Device.objects.create(
            device_type=DeviceType.SAPA,
            device_id=9491,
            status=DeviceStatus.TEST,
        )
        Device.objects.create(
            device_type=DeviceType.PHMETER,
            device_id=9492,
            status=DeviceStatus.DEACTIVATED,
        )
        SubDevice.objects.create(
            device_type=SubDeviceType.KIT,
            parent=air_1,
            status=DeviceStatus.PRODUCTION,
        )

        anon = APIClient()
        resp = anon.get("/kwz/stations/counts/")
        assert resp.status_code == 200
        assert resp.data["counts"] == {
            "air": 2,
            "sound": 1,
            "stack": 1,
            "weather": 1,
            "water": 0,
        }
        assert resp.data["total"] == 5


@pytest.mark.django_db(transaction=True)
@override_settings(ROOT_URLCONF="para_backend.urls.api")
def test_sound_stack_weather_water_and_subdevice_history_charts_and_excel():
    # Anchor on a completed Tehran day at 10:00 so daytime, nighttime, 30m, hourly, and daily are populated
    anchor_day = (
        timezone.localtime(timezone.now()) - timedelta(days=2)
    ).replace(hour=0, minute=0, second=0, microsecond=0)

    ospl = _make_station(9301, device_type=DeviceType.OSPL, station_name="Noise1")
    osplc1 = _make_station(9302, device_type=DeviceType.OSPLC1, station_name="NoiseC1")
    stack = _make_station(9303, device_type=DeviceType.OPSGA, station_name="Stack1")
    weather = _make_station(9304, device_type=DeviceType.SATA2, station_name="Weather1")
    water = _make_station(9305, device_type=DeviceType.PHMETER, station_name="Water1")
    air_parent = _make_station(9306, device_type=DeviceType.SAPA, station_name="AirKit")
    SubDevice.objects.create(
        device_type=SubDeviceType.KIT,
        parent=air_parent,
        status=DeviceStatus.PRODUCTION,
    )

    user = User.objects.create_user(username="multi.hist", password="TestPassword123!")
    StationAccessService.grant_all(user=user)

    ospl_rows = [
        OSPL(
            device_id=ospl.device_id,
            created_datetime=anchor_day + timedelta(hours=h),
            status=DataStatus.PRODUCTION,
            leq=60.0 + (h % 5),
            spl=61.0,
            spl_min=55.0,
            spl_max=70.0,
            temperature=20.0,
            humidity=40.0,
            pressure=101.0,
        )
        for h in range(24)
    ]
    # Also include 22:00..23:00 of previous day so nighttime window for anchor_day is complete
    ospl_rows.extend(
        OSPL(
            device_id=ospl.device_id,
            created_datetime=anchor_day - timedelta(hours=2) + timedelta(hours=h),
            status=DataStatus.PRODUCTION,
            leq=55.0,
            spl=55.0,
            temperature=15.0,
            humidity=50.0,
            pressure=101.0,
        )
        for h in range(2)
    )

    sample_ts = anchor_day + timedelta(hours=10)
    try:
        OSPL.objects.bulk_create(ospl_rows)
        OSPLC1.objects.create(
            device_id=osplc1.device_id,
            created_datetime=sample_ts,
            status=DataStatus.PRODUCTION,
            laeq_t=62.5,
            online_idx=61.0,
            pressure=101.0,
        )
        OPSGA.objects.create(
            device_id=stack.device_id,
            created_datetime=sample_ts,
            status=DataStatus.PRODUCTION,
            co=14.0,
            o2=17.5,
            temperature=130.0,
        )
        SATA2.objects.create(
            device_id=weather.device_id,
            created_datetime=sample_ts,
            status=DataStatus.PRODUCTION,
            temperature=21.5,
            humidity=38.0,
            rain=0.5,
        )
        PHmeter.objects.create(
            device_id=water.device_id,
            created_datetime=sample_ts,
            status=DataStatus.PRODUCTION,
            ph=7.1,
            temperature=18.0,
        )
        Kit.objects.create(
            parent_device_id=air_parent.device_id,
            parent_device_type=air_parent.device_type,
            created_datetime=sample_ts,
            status=DataStatus.PRODUCTION,
            spl=57.0,
            voc=1.2,
            pressure=100.8,
        )

        ContinuousAggregateService.refresh_for_device(
            DeviceType.OSPL,
            anchor_day - timedelta(hours=6),
            anchor_day + timedelta(days=2),
        )

        client = APIClient()
        client.force_authenticate(user=user)

        range_params = {
            "start_date": (anchor_day - timedelta(hours=3)).isoformat(),
            "end_date": (anchor_day + timedelta(days=1, hours=2)).isoformat(),
            "page_size": 5000,  # chart pagination check
        }

        # Sound OSPL: online, 30m (+30m), hourly (+1h), daytime, nighttime, daily + Excel
        for url_path, expected_field in (
            (f"/kwz/history/sound/online/{ospl.slug}/", "leq"),
            (f"/kwz/history/sound/30m/{ospl.slug}/", "leq"),
            (f"/kwz/history/sound/hourly/{ospl.slug}/", "leq"),
            (f"/kwz/history/sound/daytime/{ospl.slug}/", "leq"),
            (f"/kwz/history/sound/nighttime/{ospl.slug}/", "leq"),
            (f"/kwz/history/sound/daily/{ospl.slug}/", "leq"),
        ):
            r = client.get(url_path, range_params)
            assert r.status_code == 200, f"{url_path} -> {r.status_code}: {r.data}"
            non_empty = [row for row in r.data["results"] if row.get(expected_field) is not None]
            assert non_empty, f"No non-empty rows for {url_path}"
            if "/hourly/" in url_path:
                assert non_empty[-1]["persian_datetime"].endswith(":00:00")
            if "/30m/" in url_path:
                assert non_empty[-1]["persian_datetime"].endswith((":00:00", ":30:00"))
            if "/daytime/" in url_path:
                # Humidity must be normalized average (~40), not raw sum!
                assert 35.0 <= non_empty[0]["humidity"] <= 45.0

        # OSPLC1: online works, OSPL-only hourly aggregate returns clean 404 (not 500)
        r_c1 = client.get(f"/kwz/history/sound/online/{osplc1.slug}/", range_params)
        assert r_c1.status_code == 200
        assert any(row.get("laeq_t") == 62.5 for row in r_c1.data["results"])
        assert (
            client.get(f"/kwz/history/sound/hourly/{osplc1.slug}/", range_params).status_code
            == 404
        )

        # Stack, Weather, Water, Sub-device (KIT): JSON history + Excel export
        for hist_url, excel_url, key in (
            (
                f"/kwz/history/stack/online/{stack.slug}/",
                f"/kwz/excel/stack/online/{stack.slug}/",
                "o2",
            ),
            (
                f"/kwz/history/stack/hourly/{stack.slug}/",
                f"/kwz/excel/stack/hourly/{stack.slug}/",
                "o2",
            ),
            (
                f"/kwz/history/weather/online/{weather.slug}/",
                f"/kwz/excel/weather/online/{weather.slug}/",
                "rain",
            ),
            (
                f"/kwz/history/water/online/{water.slug}/",
                f"/kwz/excel/water/online/{water.slug}/",
                "ph",
            ),
            (
                f"/kwz/history/sub/kit/online/air/{air_parent.slug}/",
                f"/kwz/excel/sub/kit/online/air/{air_parent.slug}/",
                "voc",
            ),
            (
                f"/kwz/history/sound/daily/{ospl.slug}/",
                f"/kwz/excel/sound/daily/{ospl.slug}/",
                "leq",
            ),
        ):
            hr = client.get(hist_url, range_params)
            assert hr.status_code == 200, f"{hist_url}: {hr.status_code}"
            assert any(row.get(key) is not None for row in hr.data["results"])
            er = client.get(excel_url, range_params)
            assert er.status_code == 200, f"{excel_url}: {er.status_code}"
            assert er.content[:2] == b"PK"
    finally:
        OSPL.objects.filter(device_id=ospl.device_id).delete()
        OSPLC1.objects.filter(device_id=osplc1.device_id).delete()
        OPSGA.objects.filter(device_id=stack.device_id).delete()
        SATA2.objects.filter(device_id=weather.device_id).delete()
        PHmeter.objects.filter(device_id=water.device_id).delete()
        Kit.objects.filter(parent_device_id=air_parent.device_id).delete()
        ContinuousAggregateService.refresh_for_device(
            DeviceType.OSPL,
            anchor_day - timedelta(hours=6),
            anchor_day + timedelta(days=2),
        )
