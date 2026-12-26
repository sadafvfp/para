from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
import pytest
from rest_framework.test import APIRequestFactory, force_authenticate

from para_backend.apps.api_public.serializers.base import (
    AQI_GRANULARITIES,
    AirConcentrationSerializer,
    AirDataSerializer,
)
from para_backend.apps.api_public.serializers.excel import (
    PublicAirConcentrationExcelSerializer,
    PublicAirExcelSerializer,
)
from para_backend.apps.api_public.serializers.history import (
    PublicAirAQISerializer,
    PublicAirConcentrationSerializer,
)
from para_backend.apps.api_public.views.excel import (
    AirExcelDailyListAPIView,
    AirExcelHourlyListAPIView,
    AirExcelNowCastListAPIView,
    AirExcelOnlineListAPIView,
    AirExcelRolling24hListAPIView,
)
from para_backend.apps.api_public.views.history import (
    AirHistoryDailyListAPIView,
    AirHistoryHourlyListAPIView,
    AirHistoryNowCastListAPIView,
    AirHistoryOnlineListAPIView,
    AirHistoryOnlineSusListAPIView,
    AirHistoryOnlineTestListAPIView,
    AirHistoryRolling24hListAPIView,
)
from para_backend.apps.device.access_control import StationAccessService
from para_backend.apps.api_public.views.latest import AirListAPIView
from para_backend.apps.api_public.views.station import StationListAPIView
from para_backend.apps.device.latest_sync import (
    LatestAggregateSyncService,
    current_aqi_day_start,
)
from para_backend.apps.device.models import (
    AirNowCast,
    AirRolling24h,
    DataStatus,
    Device,
    DeviceStatus,
    DeviceType,
    Granularity,
    LatestData,
    SAPA,
)
from para_backend.apps.device.services import ContinuousAggregateService

AQI_KEYS = {
    "pm10_aqi",
    "pm25_aqi",
    "so2_aqi",
    "no2_aqi",
    "o3_aqi",
    "co_aqi",
    "aqi",
    "main_pollutant",
}


class TestPublicAirSerializersUnit:
    def test_concentration_serializer_has_no_aqi_keys(self):
        raw = {
            "pm10": 80.0,
            "pm25": 35.5,
            "so2": 40.0,
            "no2": 30.0,
            "o3": 50.0,
            "co": 2.0,
            "temperature": 24.5,
            "humidity": 42.0,
        }
        data = AirConcentrationSerializer(raw).data
        assert data["pm10"] == 80.0
        assert data["pm25"] == 35.5
        assert data["so2"] == 40.0
        assert data["no2"] == 30.0
        assert data["o3"] == 50.0
        assert data["co"] == 2.0
        assert data["temperature"] == 24.5
        assert data["humidity"] == 42.0
        assert AQI_KEYS.isdisjoint(data.keys())

    def test_air_data_serializer_includes_paired_epa_fields_and_exact_aqi(self):
        # 12.06 truncates to 12.0 -> AQI 50 in legacy EPA (must NOT pre-round to 12.1 -> 51)
        raw = {
            "pm10": 80.0,
            "pm25": 12.06,
            "so2_1h": 150.0,
            "so2_24h": 400.0,
            "no2": 40.0,
            "co": 8.5,
            "o3_8h": 77.0,
            "o3_1h": 130.0,
        }
        data = AirDataSerializer(raw).data
        assert data["so2_1h"] == 150.0
        assert data["so2_24h"] == 400.0
        assert data["o3_8h"] == 77.0
        assert data["o3_1h"] == 130.0
        assert data["pm25_aqi"] == 50
        assert data["so2_aqi"] == 232
        assert data["o3_aqi"] == 122
        assert data["aqi"] == 232
        assert data["main_pollutant"] == "SO2"

    def test_particle_only_air_data_serializer_omits_absent_gas_aqi_keys(self):
        raw = {"pm10": 80.0, "pm25": 12.06}
        data = AirDataSerializer(raw).data
        assert data["pm10"] == 80.0
        assert data["pm25"] == 12.06
        assert data["pm10_aqi"] == 63
        assert data["pm25_aqi"] == 50
        assert data["aqi"] == 63
        assert data["main_pollutant"] == "PM10"
        assert "so2_aqi" not in data
        assert "no2_aqi" not in data
        assert "o3_aqi" not in data
        assert "co_aqi" not in data

    def test_history_concentration_vs_aqi_serializers(self):
        now = timezone.now()
        online_row = {
            "bucket": now,
            "pm10": 80.0,
            "pm25": 35.5,
            "so2": 40.0,
            "no2": 30.0,
            "o3": 50.0,
            "co": 2.0,
            "temperature": 25.0,
            "humidity": 40.0,
        }
        conc = PublicAirConcentrationSerializer(online_row).data
        assert conc["pm25"] == 35.5
        assert conc["so2"] == 40.0
        assert AQI_KEYS.isdisjoint(conc.keys())

        epa_row = {
            "bucket": now,
            "pm10": 80.0,
            "pm25": 12.06,
            "so2_1h": 150.0,
            "so2_24h": 400.0,
            "no2": 40.0,
            "co": 8.5,
            "o3_8h": 77.0,
            "o3_1h": 130.0,
        }
        aqi_out = PublicAirAQISerializer(epa_row).data
        assert aqi_out["so2_1h"] == 150.0
        assert aqi_out["so2_24h"] == 400.0
        assert aqi_out["o3_8h"] == 77.0
        assert aqi_out["o3_1h"] == 130.0
        assert aqi_out["pm25_aqi"] == 50
        assert aqi_out["so2_aqi"] == 232
        assert aqi_out["o3_aqi"] == 122
        assert aqi_out["aqi"] == 232
        assert aqi_out["main_pollutant"] == "SO2"

    def test_view_serializer_and_excel_wiring(self):
        assert AirHistoryOnlineListAPIView.serializer_class is PublicAirConcentrationSerializer
        assert AirHistoryHourlyListAPIView.serializer_class is PublicAirConcentrationSerializer
        assert AirHistoryOnlineTestListAPIView.serializer_class is PublicAirConcentrationSerializer
        assert AirHistoryOnlineSusListAPIView.serializer_class is PublicAirConcentrationSerializer

        assert AirHistoryDailyListAPIView.serializer_class is PublicAirAQISerializer
        assert AirHistoryNowCastListAPIView.serializer_class is PublicAirAQISerializer
        assert AirHistoryRolling24hListAPIView.serializer_class is PublicAirAQISerializer

        assert AirExcelOnlineListAPIView.serializer_class is PublicAirConcentrationExcelSerializer
        assert AirExcelHourlyListAPIView.serializer_class is PublicAirConcentrationExcelSerializer
        assert not hasattr(AirExcelOnlineListAPIView, "excel_legend")
        assert not hasattr(AirExcelOnlineListAPIView, "excel_color_bands")
        assert not hasattr(AirExcelHourlyListAPIView, "excel_legend")
        assert not hasattr(AirExcelHourlyListAPIView, "excel_color_bands")

        for aqi_excel_view in (
            AirExcelDailyListAPIView,
            AirExcelNowCastListAPIView,
            AirExcelRolling24hListAPIView,
        ):
            assert aqi_excel_view.serializer_class is PublicAirExcelSerializer
            assert hasattr(aqi_excel_view, "excel_legend")
            assert "aqi" in aqi_excel_view.excel_color_bands


@pytest.mark.django_db
class TestPublicAirEndpointsGranularity:
    def _create_station_and_user(self, device_id=7701):
        user_model = get_user_model()
        user = user_model.objects.create_user(
            username=f"public_aqi_user_{device_id}",
            password="test-password-123",
        )
        device = Device.objects.create(
            device_type=DeviceType.SAPA,
            device_id=device_id,
            province="Fars",
            city="Shiraz",
            station_name=f"AQI Gate Station {device_id}",
            status=DeviceStatus.PRODUCTION,
        )
        StationAccessService.grant_device(device, user=user)
        return device, user

    def test_latest_and_station_views_gate_aqi_strictly_to_daily_nowcast_rolling24h(self):
        device, user = self._create_station_and_user(device_id=7701)
        now = timezone.now().replace(minute=0, second=0, microsecond=0)

        conc_payload = {
            "device_id": device.device_id,
            "pm10": 80.0,
            "pm25": 35.5,
            "so2": 40.0,
            "no2": 30.0,
            "o3": 50.0,
            "co": 2.0,
            "temperature": 25.0,
            "humidity": 40.0,
        }
        epa_payload = {
            "device_id": device.device_id,
            "pm10": 80.0,
            "pm25": 12.06,
            "so2_1h": 150.0,
            "so2_24h": 400.0,
            "no2": 40.0,
            "co": 8.5,
            "o3_8h": 77.0,
            "o3_1h": 130.0,
        }
        temp_payload = {
            "device_id": device.device_id,
            "temperature": 25.0,
            "temperature_min": 18.0,
            "temperature_max": 32.0,
            "humidity": 40.0,
        }

        payload_by_gran = {
            Granularity.THREE_MINUTE: conc_payload,
            Granularity.HOURLY: conc_payload,
            Granularity.DAILY_TEMPERATURE: temp_payload,
            Granularity.DAILY: epa_payload,
            Granularity.TWELVE_HOURS: epa_payload,
            Granularity.TWENTY_FOUR_HOURS: epa_payload,
        }
        for gran, payload in payload_by_gran.items():
            LatestData.objects.create(
                device=device,
                granularity=gran,
                status=DataStatus.PRODUCTION,
                created_datetime=now,
                data=payload,
            )

        factory = APIRequestFactory()

        # 1. AirListAPIView per granularity:
        #    - granularity=0 (3-minute) requires authentication + station access
        #    - all other granularities are publicly accessible without login
        latest_view = AirListAPIView.as_view()
        anon_3m = latest_view(factory.get("/kwz/air/?granularity=0"))
        assert anon_3m.status_code in (401, 403)

        for gran in payload_by_gran:
            req = factory.get(f"/kwz/air/?granularity={int(gran)}")
            if gran == Granularity.THREE_MINUTE:
                force_authenticate(req, user=user)
            resp = latest_view(req)
            assert resp.status_code == 200
            rows = [r for r in resp.data if r["device"]["slug"] == device.slug]
            assert len(rows) == 1
            data_out = rows[0]["data"]
            if gran in AQI_GRANULARITIES:
                assert data_out["pm25_aqi"] == 50
                assert data_out["so2_aqi"] == 232
                assert data_out["o3_aqi"] == 122
                assert data_out["aqi"] == 232
                assert data_out["main_pollutant"] == "SO2"
                assert data_out["so2_1h"] == 150.0
                assert data_out["so2_24h"] == 400.0
            else:
                assert AQI_KEYS.isdisjoint(data_out.keys())
                assert data_out["temperature"] == 25.0

        # 2. StationListAPIView returns device metadata + all granularities in one response
        station_view = StationListAPIView.as_view()
        req = factory.get(f"/kwz/station/air/{device.slug}/")
        force_authenticate(req, user=user)
        resp = station_view(req, category="air", slug=device.slug)
        assert resp.status_code == 200
        assert resp.data["device"]["slug"] == device.slug
        assert resp.data["device"]["device_type"] == DeviceType.SAPA
        by_gran = {
            row["granularity"]: row["data"] for row in resp.data["granularities"]
        }
        assert set(by_gran.keys()) == set(payload_by_gran.keys())

        for gran in (
            Granularity.THREE_MINUTE,
            Granularity.HOURLY,
            Granularity.DAILY_TEMPERATURE,
        ):
            assert AQI_KEYS.isdisjoint(by_gran[gran].keys())

        for gran in (
            Granularity.DAILY,
            Granularity.TWELVE_HOURS,
            Granularity.TWENTY_FOUR_HOURS,
        ):
            assert by_gran[gran]["aqi"] == 232
            assert by_gran[gran]["pm25_aqi"] == 50
            assert by_gran[gran]["main_pollutant"] == "SO2"

@pytest.mark.django_db(transaction=True)
def test_history_and_excel_views_end_to_end_against_timescaledb():
    user_model = get_user_model()
    user = user_model.objects.create_user(
        username="public_aqi_user_7702",
        password="test-password-123",
    )
    device = Device.objects.create(
        device_type=DeviceType.SAPA,
        device_id=7702,
        province="Fars",
        city="Shiraz",
        station_name="AQI Gate Station 7702",
        status=DeviceStatus.PRODUCTION,
    )
    StationAccessService.grant_device(device, user=user)

    ref_now = timezone.localtime(timezone.now()).replace(
        hour=12, minute=30, second=0, microsecond=0
    )
    completed_day_start = current_aqi_day_start(ref_now) - timedelta(days=1)
    end_hour = completed_day_start + timedelta(hours=23)

    rows = [
        SAPA(
            device_id=device.device_id,
            created_datetime=completed_day_start + timedelta(hours=h),
            status=DataStatus.PRODUCTION,
            pm10=80.0,
            pm25=12.06,
            so2=150.0,
            no2=40.0,
            co=8.5,
            o3=77.0,
            temperature=22.0,
            humidity=45.0,
        )
        for h in range(24)
    ]

    try:
        SAPA.objects.bulk_create(rows)
        ContinuousAggregateService.refresh_for_device(
            DeviceType.SAPA,
            completed_day_start - timedelta(hours=1),
            end_hour + timedelta(days=2),
        )
        LatestAggregateSyncService.sync_air_nowcast(
            start_hour=completed_day_start,
            end_hour=end_hour,
            device_types=(DeviceType.SAPA,),
            now=ref_now,
        )
        LatestAggregateSyncService.sync_air_rolling_24h(
            start_hour=completed_day_start,
            end_hour=end_hour,
            device_types=(DeviceType.SAPA,),
            now=ref_now,
        )

        factory = APIRequestFactory()
        qs_params = {
            "start_date": (completed_day_start - timedelta(hours=1)).isoformat(),
            "end_date": (end_hour + timedelta(hours=2)).isoformat(),
        }

        def call_view(view_cls, params=None):
            req = factory.get("/history/", params or qs_params)
            force_authenticate(req, user=user)
            resp = view_cls.as_view()(req, category="air", slug=device.slug)
            assert resp.status_code == 200
            return resp

        # 3-minute online: concentrations only, no AQI
        online_resp = call_view(AirHistoryOnlineListAPIView)
        online_non_empty = [
            r for r in online_resp.data["results"] if r.get("pm25") is not None
        ]
        assert online_non_empty
        assert AQI_KEYS.isdisjoint(online_non_empty[0].keys())

        # 1-hour history: concentrations only, no AQI, +1 hour end-of-bucket label (:00, not :30!)
        hourly_resp = call_view(AirHistoryHourlyListAPIView)
        hourly_non_empty = [
            r for r in hourly_resp.data["results"] if r.get("pm25") is not None
        ]
        assert hourly_non_empty
        assert AQI_KEYS.isdisjoint(hourly_non_empty[0].keys())
        # Oldest bucket is completed_day_start (10:00) -> announced as 11:00:00
        assert hourly_non_empty[-1]["persian_datetime"].endswith(" 11:00:00")
        # Newest bucket is end_hour (09:00 next day) -> announced as 10:00:00
        assert hourly_non_empty[0]["persian_datetime"].endswith(" 10:00:00")

        # Daily history: concentrations + EPA AQI, yesterday 10:00 -> today 10:00 announced at TODAY 11:00:00
        daily_resp = call_view(
            AirHistoryDailyListAPIView,
            params={
                "start_date": (completed_day_start - timedelta(days=1)).isoformat(),
                "end_date": (completed_day_start + timedelta(days=2)).isoformat(),
            },
        )
        daily_non_empty = [
            r for r in daily_resp.data["results"] if r.get("pm25") is not None
        ]
        assert daily_non_empty
        from para_backend.apps.custom.serializers.fields import to_persian_string

        expected_daily_label = to_persian_string(
            completed_day_start + timedelta(days=1, hours=1),
            timezone.get_current_timezone(),
        )
        assert expected_daily_label.endswith(" 11:00:00")
        assert daily_non_empty[-1]["persian_datetime"] == expected_daily_label
        assert daily_non_empty[-1]["pm25_aqi"] == 50
        assert daily_non_empty[-1]["so2_aqi"] == 134
        assert daily_non_empty[-1]["o3_aqi"] == 122
        assert daily_non_empty[-1]["aqi"] == 134
        assert daily_non_empty[-1]["main_pollutant"] == "SO2"

        # NowCast 12h history: concentrations + EPA AQI (default ordering is -bucket, so [0] is newest)
        nowcast_resp = call_view(AirHistoryNowCastListAPIView)
        nowcast_non_empty = [
            r for r in nowcast_resp.data["results"] if r.get("pm25") is not None
        ]
        assert nowcast_non_empty
        assert nowcast_non_empty[0]["pm25_aqi"] == 50
        assert nowcast_non_empty[0]["so2_aqi"] == 134
        assert nowcast_non_empty[0]["o3_aqi"] == 122
        assert nowcast_non_empty[0]["aqi"] == 134
        assert nowcast_non_empty[0]["main_pollutant"] == "SO2"

        # Rolling 24h history: concentrations + EPA AQI
        rolling_resp = call_view(AirHistoryRolling24hListAPIView)
        rolling_non_empty = [
            r for r in rolling_resp.data["results"] if r.get("pm25") is not None
        ]
        assert rolling_non_empty
        assert rolling_non_empty[0]["pm25_aqi"] == 50
        assert rolling_non_empty[0]["o3_aqi"] == 122
        assert rolling_non_empty[0]["aqi"] == 134

        # Online & Hourly Excel exports: valid XLSX without AQI columns
        for excel_view in (AirExcelOnlineListAPIView, AirExcelHourlyListAPIView):
            excel_resp = call_view(excel_view)
            excel_resp.render()
            assert excel_resp.content[:2] == b"PK"
            assert all(AQI_KEYS.isdisjoint(r.keys()) for r in excel_resp.data)

        # Daily, NowCast & Rolling 24h Excel exports: valid XLSX WITH AQI columns
        for excel_view, params in (
            (
                AirExcelDailyListAPIView,
                {
                    "start_date": (completed_day_start - timedelta(days=1)).isoformat(),
                    "end_date": (completed_day_start + timedelta(days=2)).isoformat(),
                },
            ),
            (AirExcelNowCastListAPIView, qs_params),
            (AirExcelRolling24hListAPIView, qs_params),
        ):
            excel_resp = call_view(excel_view, params=params)
            excel_resp.render()
            assert excel_resp.content[:2] == b"PK"
            non_empty_excel = [r for r in excel_resp.data if r.get("pm25") is not None]
            assert non_empty_excel
            assert non_empty_excel[0]["aqi"] == 134
            assert non_empty_excel[0]["pm25_aqi"] == 50
            assert non_empty_excel[0]["o3_aqi"] == 122
    finally:
        SAPA.objects.filter(device_id=7702).delete()
        AirNowCast.objects.filter(device_id=7702).delete()
        AirRolling24h.objects.filter(device_id=7702).delete()
        ContinuousAggregateService.refresh_for_device(
            DeviceType.SAPA,
            completed_day_start - timedelta(hours=1),
            end_hour + timedelta(days=2),
        )
