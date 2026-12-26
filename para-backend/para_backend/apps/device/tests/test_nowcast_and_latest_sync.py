from datetime import timedelta

from django.conf import settings
from django.db import OperationalError, connection
from django.utils import timezone
import pytest

from para_backend.apps.aqi.AQICalculator import AQICalculator
from para_backend.apps.aqi.nowcast import (
    calculate_pm_nowcast,
    calculate_trailing_average,
    compute_air_nowcast_payload,
)
from para_backend.apps.device.constants import AIR_RESOLUTION
from para_backend.apps.device.latest_sync import (
    LatestAggregateSyncService,
    current_aqi_day_start,
    current_sound_day_start,
    current_sound_night_start,
    current_thirty_min_start,
)
from para_backend.apps.device.models import (
    AirNowCast,
    AirRolling24h,
    DataStatus,
    Device,
    DeviceStatus,
    DeviceType,
    ESPS,
    Granularity,
    LatestData,
    OSPL,
    OSPM,
    SAPA,
    SAPADaily,
    SATA,
)
from para_backend.apps.device.services import ContinuousAggregateService
from para_backend.apps.device.tasks import (
    sync_latest_daily_air,
    sync_latest_daily_sound,
    sync_latest_daily_temperature,
    sync_latest_hourly_and_nowcast,
    sync_latest_thirty_min_sound,
)


class TestEPANowCastMath:
    def test_constant_concentrations_return_same_value(self):
        hourly = {lag: 42.0 for lag in range(12)}
        assert calculate_pm_nowcast(hourly) == pytest.approx(42.0)

    def test_all_zero_concentrations_return_zero_without_division_error(self):
        hourly = {lag: 0.0 for lag in range(12)}
        assert calculate_pm_nowcast(hourly) == 0.0

    def test_rapid_spike_clamps_weight_to_half(self):
        # Lag 0 = 100, lags 1..11 = 10 -> c_min/c_max = 0.1 < 0.5 => w = 0.5
        hourly = {0: 100.0, **{lag: 10.0 for lag in range(1, 12)}}
        w = 0.5
        expected = sum(hourly[i] * (w**i) for i in range(12)) / sum(
            w**i for i in range(12)
        )
        assert calculate_pm_nowcast(hourly) == pytest.approx(expected)

    def test_moderate_variation_uses_exact_scaled_weight(self):
        # c_max = 30, c_min = 20 => w = 1 - (30-20)/30 = 2/3
        hourly = {0: 30.0, 1: 25.0, 2: 20.0}
        w = 2.0 / 3.0
        expected = (30.0 + 25.0 * w + 20.0 * (w**2)) / (1.0 + w + w**2)
        assert calculate_pm_nowcast(hourly) == pytest.approx(expected)

    def test_missing_newest_hour_still_valid_when_lags_1_and_2_present(self):
        hourly = {0: None, 1: 30.0, 2: 20.0, 5: 25.0}
        # c_max=30, c_min=20 -> w=2/3; true lag exponents 1, 2, 5
        w = 2.0 / 3.0
        expected = (30.0 * w + 20.0 * (w**2) + 25.0 * (w**5)) / (
            w + (w**2) + (w**5)
        )
        assert calculate_pm_nowcast(hourly) == pytest.approx(expected)

    def test_fewer_than_two_of_three_most_recent_hours_returns_none(self):
        # Even with 10 valid older hours, only 1 valid in lags 0..2 -> None
        hourly = {0: None, 1: None, 2: 20.0, **{lag: 20.0 for lag in range(3, 12)}}
        assert calculate_pm_nowcast(hourly) is None

    def test_trailing_average_enforces_75_percent_completeness(self):
        assert (
            calculate_trailing_average(
                {i: 10.0 for i in range(5)}, window_hours=8, min_valid=6
            )
            is None
        )
        assert calculate_trailing_average(
            {i: 10.0 for i in range(6)}, window_hours=8, min_valid=6
        ) == pytest.approx(10.0)

    def test_compute_air_nowcast_payload_preserves_unrounded_values_for_epa_truncation(self):
        anchor = timezone.datetime(
            2026, 9, 20, 13, 0, tzinfo=timezone.get_current_timezone()
        )
        rows = [
            {
                "hour": anchor - timedelta(hours=lag),
                "pm10": 54.96,
                "pm25": 12.06,
                "co": 4450.0,
                "no2": 35.56,
                "so2": 12.24,
                "o3": 50.0,
            }
            for lag in range(24)
        ]
        payload = compute_air_nowcast_payload(
            device_id=101,
            hourly_rows=rows,
            anchor_hour=anchor,
            include_gases=True,
            resolutions=AIR_RESOLUTION,
        )
        assert payload is not None
        assert payload["device_id"] == 101
        # Must NOT round 12.06 -> 12.1 or 54.96 -> 55.0 before EPA truncation!
        assert payload["pm10"] == pytest.approx(54.96)
        assert payload["pm25"] == pytest.approx(12.06)
        assert payload["co"] == pytest.approx(4450.0)
        assert payload["no2"] == pytest.approx(35.56)
        assert payload["so2_1h"] == pytest.approx(12.24)
        assert payload["so2_24h"] == pytest.approx(12.24)
        assert payload["o3_8h"] == pytest.approx(50.0)
        assert payload["o3_1h"] == pytest.approx(50.0)
        assert AQICalculator.PM10(payload["pm10"]) == 50
        assert AQICalculator.PM25(payload["pm25"]) == 50
        assert AQICalculator.CO(payload["co"]) == 50

    def test_nowcast_ignores_offline_so2_24h_only_rows_below_305_ppb(self):
        anchor = timezone.datetime(
            2026, 9, 20, 13, 0, tzinfo=timezone.get_current_timezone()
        )
        # Station offline for the last 3 hours (lags 0, 1, 2 missing), 21 older hours valid:
        # pm10/pm25/co/o3_8h/no2/so2_1h/o3_1h are all None, only so2_24h has >= 18 valid hours.
        rows_low_so2 = [
            {
                "hour": anchor - timedelta(hours=lag),
                "pm10": 30.0,
                "pm25": 15.0,
                "co": 1000.0,
                "no2": 20.0,
                "so2": 12.0,
                "o3": 35.0,
            }
            for lag in range(3, 24)
        ]
        assert (
            compute_air_nowcast_payload(
                device_id=101,
                hourly_rows=rows_low_so2,
                anchor_hour=anchor,
                include_gases=True,
            )
            is None
        )

        # However, if 24h SO2 >= 305 ppb (AQI >= 201 emergency), it MUST still emit!
        rows_high_so2 = [{**r, "so2": 350.0} for r in rows_low_so2]
        high_payload = compute_air_nowcast_payload(
            device_id=101,
            hourly_rows=rows_high_so2,
            anchor_hour=anchor,
            include_gases=True,
        )
        assert high_payload is not None
        assert high_payload["so2_24h"] == pytest.approx(350.0)
        assert AQICalculator.SO2(value_24h=high_payload["so2_24h"]) == 216

    def test_current_aqi_day_start_handles_before_and_after_10am(self):
        tz = timezone.get_current_timezone()
        before_10 = timezone.datetime(2026, 6, 2, 9, 30, tzinfo=tz)
        after_10 = timezone.datetime(2026, 6, 2, 10, 6, tzinfo=tz)
        assert current_aqi_day_start(before_10) == timezone.datetime(
            2026, 6, 1, 10, 0, tzinfo=tz
        )
        assert current_aqi_day_start(after_10) == timezone.datetime(
            2026, 6, 2, 10, 0, tzinfo=tz
        )

    def test_sound_window_boundary_helpers(self):
        tz = timezone.get_current_timezone()
        assert current_thirty_min_start(
            timezone.datetime(2026, 6, 2, 14, 17, tzinfo=tz)
        ) == timezone.datetime(2026, 6, 2, 14, 0, tzinfo=tz)
        assert current_thirty_min_start(
            timezone.datetime(2026, 6, 2, 14, 32, tzinfo=tz)
        ) == timezone.datetime(2026, 6, 2, 14, 30, tzinfo=tz)

        assert current_sound_day_start(
            timezone.datetime(2026, 6, 2, 14, 0, tzinfo=tz)
        ) == timezone.datetime(2026, 6, 1, 22, 0, tzinfo=tz)
        assert current_sound_day_start(
            timezone.datetime(2026, 6, 2, 22, 6, tzinfo=tz)
        ) == timezone.datetime(2026, 6, 2, 22, 0, tzinfo=tz)

        assert current_sound_night_start(
            timezone.datetime(2026, 6, 2, 3, 0, tzinfo=tz)
        ) == timezone.datetime(2026, 6, 1, 7, 0, tzinfo=tz)
        assert current_sound_night_start(
            timezone.datetime(2026, 6, 2, 7, 6, tzinfo=tz)
        ) == timezone.datetime(2026, 6, 2, 7, 0, tzinfo=tz)
        assert current_sound_night_start(
            timezone.datetime(2026, 6, 2, 23, 30, tzinfo=tz)
        ) == timezone.datetime(2026, 6, 2, 7, 0, tzinfo=tz)


def test_latest_sync_tasks_routes_schedules_and_retries(mocker):
    routes = settings.CELERY_TASK_ROUTES
    schedule = settings.CELERY_BEAT_SCHEDULE

    for task, task_name in (
        (
            sync_latest_thirty_min_sound,
            "para_backend.apps.device.tasks.sync_latest_thirty_min_sound",
        ),
        (
            sync_latest_hourly_and_nowcast,
            "para_backend.apps.device.tasks.sync_latest_hourly_and_nowcast",
        ),
        (
            sync_latest_daily_air,
            "para_backend.apps.device.tasks.sync_latest_daily_air",
        ),
        (
            sync_latest_daily_sound,
            "para_backend.apps.device.tasks.sync_latest_daily_sound",
        ),
        (
            sync_latest_daily_temperature,
            "para_backend.apps.device.tasks.sync_latest_daily_temperature",
        ),
    ):
        assert routes[task_name]["queue"] == "ingestion_cagg"
        assert task.acks_late is True
        assert task.reject_on_worker_lost is True

    scheduled_tasks = {entry["task"] for entry in schedule.values()}
    assert "para_backend.apps.device.tasks.sync_latest_thirty_min_sound" in scheduled_tasks
    assert "para_backend.apps.device.tasks.sync_latest_hourly_and_nowcast" in scheduled_tasks
    assert "para_backend.apps.device.tasks.sync_latest_daily_air" in scheduled_tasks
    assert "para_backend.apps.device.tasks.sync_latest_daily_sound" in scheduled_tasks
    assert "para_backend.apps.device.tasks.sync_latest_daily_temperature" in scheduled_tasks

    mocker.patch("para_backend.apps.device.tasks._refresh_db_connections")
    mocker.patch(
        "para_backend.apps.device.tasks.LatestAggregateSyncService.sync_hourly_latest",
        side_effect=OperationalError("db gone"),
    )
    retry = mocker.patch.object(
        sync_latest_hourly_and_nowcast,
        "retry",
        side_effect=RuntimeError("retry-called"),
    )
    with pytest.raises(RuntimeError, match="retry-called"):
        sync_latest_hourly_and_nowcast.run()
    retry.assert_called_once()

    mocker.patch(
        "para_backend.apps.device.tasks.LatestAggregateSyncService.sync_thirty_min_latest",
        side_effect=OperationalError("db gone"),
    )
    retry_30m = mocker.patch.object(
        sync_latest_thirty_min_sound,
        "retry",
        side_effect=RuntimeError("retry-30m-called"),
    )
    with pytest.raises(RuntimeError, match="retry-30m-called"):
        sync_latest_thirty_min_sound.run()
    retry_30m.assert_called_once()

    daytime_mock = mocker.patch(
        "para_backend.apps.device.tasks.LatestAggregateSyncService.sync_sound_daytime_latest",
        return_value=2,
    )
    nighttime_mock = mocker.patch(
        "para_backend.apps.device.tasks.LatestAggregateSyncService.sync_sound_nighttime_latest",
        return_value=2,
    )
    daily_mock = mocker.patch(
        "para_backend.apps.device.tasks.LatestAggregateSyncService.sync_daily_latest",
        return_value=2,
    )
    result = sync_latest_daily_sound.run()
    assert result == {"daytime_sound": 2, "nighttime_sound": 2, "daily_sound": 2}
    daytime_mock.assert_called_once()
    nighttime_mock.assert_called_once()
    daily_mock.assert_called_once()

    hourly_mock = mocker.patch(
        "para_backend.apps.device.tasks.LatestAggregateSyncService.sync_hourly_latest",
        return_value=5,
    )
    nowcast_mock = mocker.patch(
        "para_backend.apps.device.tasks.LatestAggregateSyncService.sync_air_nowcast",
        return_value=4,
    )
    rolling_mock = mocker.patch(
        "para_backend.apps.device.tasks.LatestAggregateSyncService.sync_air_rolling_24h",
        return_value=4,
    )
    hourly_res = sync_latest_hourly_and_nowcast.run()
    assert hourly_res == {"hourly": 5, "nowcast": 4, "rolling_24h": 4}
    hourly_mock.assert_called_once()
    nowcast_mock.assert_called_once()
    rolling_mock.assert_called_once()


@pytest.mark.django_db(transaction=True)
def test_end_to_end_nowcast_hourly_and_daily_latest_sync_for_air_and_sound():
    sapa_dev = Device.objects.create(
        device_id=1001,
        device_type=DeviceType.SAPA,
        status=DeviceStatus.PRODUCTION,
        station_name="SyncSAPA",
        city="Tehran",
        province="Tehran",
    )
    sata_dev = Device.objects.create(
        device_id=1002,
        device_type=DeviceType.SATA,
        status=DeviceStatus.PRODUCTION,
        station_name="SyncSATA",
        city="Tehran",
        province="Tehran",
    )
    ospm_dev = Device.objects.create(
        device_id=1003,
        device_type=DeviceType.OSPM,
        status=DeviceStatus.PRODUCTION,
        station_name="SyncOSPM",
        city="Tehran",
        province="Tehran",
    )
    esps_dev = Device.objects.create(
        device_id=1004,
        device_type=DeviceType.ESPS,
        status=DeviceStatus.PRODUCTION,
        station_name="SyncESPS",
        city="Tehran",
        province="Tehran",
    )
    ospl_dev = Device.objects.create(
        device_id=1005,
        device_type=DeviceType.OSPL,
        status=DeviceStatus.PRODUCTION,
        station_name="SyncOSPL",
        city="Tehran",
        province="Tehran",
    )
    # TEST device must NOT appear in production LatestData aggregate rows
    test_dev = Device.objects.create(
        device_id=1099,
        device_type=DeviceType.OSPM,
        status=DeviceStatus.TEST,
    )

    # Anchor our test window to a recent completed 10:00->10:00 AQI day
    ref_now = timezone.localtime(timezone.now()).replace(
        hour=12, minute=5, second=0, microsecond=0
    )
    completed_day_start = current_aqi_day_start(ref_now) - timedelta(days=1)
    # Also seed 2 hours in the newly open AQI day (10:00 and 11:00 today) so:
    # - anchor_hour = 11:00 today (most recently completed hourly bucket)
    # - completed_day_start is the latest COMPLETED AQI day (open day must NOT publish!)
    anchor_hour = completed_day_start + timedelta(hours=25)  # today 11:00

    sapa_rows, sata_rows, ospm_rows, esps_rows = [], [], [], []
    for h in range(26):  # 24h in completed AQI day + 2h in open AQI day (10:00, 11:00)
        ts = completed_day_start + timedelta(hours=h)
        # Put a strong PM spike at lag 0 (h=25) so NowCast weight clamps to 0.5
        pm10_val = 100.0 if h == 25 else 20.0
        pm25_val = 50.0 if h == 25 else 10.0
        # 8h CO & O3 peak inside completed day (h=4..11)
        co_val = 6000.0 if 4 <= h <= 11 else 1000.0
        o3_val = 80.0 if 4 <= h <= 11 else 20.0

        sapa_rows.append(
            SAPA(
                created_datetime=ts,
                device_id=1001,
                pm10=pm10_val,
                pm25=pm25_val,
                so2=15.0,
                no2=40.0,
                co=co_val,
                o3=o3_val,
                temperature=20.0 + (h % 5),
                humidity=40.0,
                status=DataStatus.PRODUCTION,
            )
        )
        sata_rows.append(
            SATA(
                created_datetime=ts,
                device_id=1002,
                pm10=pm10_val,
                pm25=pm25_val,
                so2=12.0,
                no2=30.0,
                co=co_val,
                o3=o3_val,
                temperature=22.0,
                humidity=45.0,
                pressure=101.0,
                wind_speed=2.5,
                wind_direction=180.0,
                spl=55.0,
                tvoc=0.3,
                status=DataStatus.PRODUCTION,
            )
        )
        ospm_rows.append(
            OSPM(
                created_datetime=ts,
                device_id=1003,
                pm10=pm10_val,
                pm25=pm25_val,
                temperature=19.0,
                humidity=50.0,
                status=DataStatus.PRODUCTION,
            )
        )
        ospm_rows.append(
            OSPM(
                created_datetime=ts,
                device_id=1099,  # TEST device
                pm10=33.0,
                pm25=11.0,
                temperature=19.0,
                humidity=50.0,
                status=DataStatus.PRODUCTION,
            )
        )
        esps_rows.append(
            ESPS(
                created_datetime=ts,
                device_id=1004,
                pm10=pm10_val,
                pm25=pm25_val,
                temperature=18.0,
                humidity=55.0,
                status=DataStatus.PRODUCTION,
            )
        )

    SAPA.objects.bulk_create(sapa_rows)
    SATA.objects.bulk_create(sata_rows)
    OSPM.objects.bulk_create(ospm_rows)
    ESPS.objects.bulk_create(esps_rows)

    # Sound OSPL: full completed night (22:00 -> 07:00, 50 dB) + day (07:00 -> 22:00, 60 dB)
    sound_day_start = (ref_now - timedelta(days=2)).replace(
        hour=22, minute=0, second=0, microsecond=0
    )
    ospl_rows = []
    for h in range(24):
        ts = sound_day_start + timedelta(hours=h)
        is_night = h < 9
        ospl_rows.append(
            OSPL(
                created_datetime=ts,
                device_id=1005,
                leq=50.0 if is_night else 60.0,
                spl=50.0 if is_night else 60.0,
                humidity=60.0 if is_night else 40.0,
                pressure=100.0 if is_night else 102.0,
                temperature=15.0 if is_night else 27.0,
                status=DataStatus.PRODUCTION,
            )
        )
    OSPL.objects.bulk_create(ospl_rows)

    # Materialize CAGGs
    for code in ("SAPA", "SATA", "OSPM", "ESPS"):
        ContinuousAggregateService.refresh_for_device(
            code, completed_day_start, anchor_hour
        )
    ContinuousAggregateService.refresh_for_device(
        "OSPL", sound_day_start, sound_day_start + timedelta(hours=23)
    )

    # 1. Sync NowCast (granularity = 12) for all 4 air devices
    nowcast_count = LatestAggregateSyncService.sync_air_nowcast(
        anchor_hour=anchor_hour
    )
    assert nowcast_count == 4

    # Expected exact unrounded NowCast for pm10 (100 at lag 0, 20 at lags 1..11 => w=0.5)
    w = 0.5
    expected_pm10_nc = (
        100.0 + sum(20.0 * (w**i) for i in range(1, 12))
    ) / sum(w**i for i in range(12))

    sapa_nc = LatestData.objects.get(
        device=sapa_dev,
        sub_device__isnull=True,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.TWELVE_HOURS,
    )
    assert sapa_nc.created_datetime == anchor_hour
    assert sapa_nc.data["pm10"] == pytest.approx(expected_pm10_nc)
    assert sapa_nc.data["co"] == pytest.approx(1000.0)
    assert sapa_nc.data["no2"] == pytest.approx(40.0)
    assert sapa_nc.data["so2_1h"] == pytest.approx(15.0)
    assert sapa_nc.data["so2_24h"] == pytest.approx(15.0)
    assert sapa_nc.data["o3_8h"] == pytest.approx(20.0)
    assert sapa_nc.data["o3_1h"] == pytest.approx(20.0)

    for air_dev in (sata_dev, ospm_dev, esps_dev):
        row = LatestData.objects.get(
            device=air_dev,
            sub_device__isnull=True,
            status=DataStatus.PRODUCTION,
            granularity=Granularity.TWELVE_HOURS,
        )
        assert row.created_datetime == anchor_hour
        assert row.data["pm10"] == pytest.approx(expected_pm10_nc)

    # OSPL and TEST device must NOT get granularity=12 rows
    assert not LatestData.objects.filter(
        device=ospl_dev, granularity=Granularity.TWELVE_HOURS
    ).exists()
    assert not LatestData.objects.filter(device=test_dev).exists()

    # Older anchor_hour must NOT overwrite newer NowCast row
    LatestAggregateSyncService.sync_air_nowcast(
        anchor_hour=anchor_hour - timedelta(hours=1)
    )
    sapa_nc.refresh_from_db()
    assert sapa_nc.created_datetime == anchor_hour
    assert sapa_nc.data["pm10"] == pytest.approx(expected_pm10_nc)

    # 2. Sync Hourly (granularity = 1) for all 4 air devices + OSPL sound
    hourly_count = LatestAggregateSyncService.sync_hourly_latest(
        now=ref_now, lookback_hours=72
    )
    assert hourly_count == 5

    sapa_h = LatestData.objects.get(
        device=sapa_dev,
        sub_device__isnull=True,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.HOURLY,
    )
    assert sapa_h.created_datetime == anchor_hour
    assert sapa_h.data["pm10"] == 100.0
    assert sapa_h.data["no2"] == 40.0

    ospl_h = LatestData.objects.get(
        device=ospl_dev,
        sub_device__isnull=True,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.HOURLY,
    )
    assert ospl_h.created_datetime == sound_day_start + timedelta(hours=23)
    assert ospl_h.data["leq"] == 60.0

    # 3. Sync Daily (granularity = 2) for all 4 air devices + OSPL sound
    daily_count = LatestAggregateSyncService.sync_daily_latest(
        now=ref_now, lookback_days=7
    )
    assert daily_count == 5

    sapa_d = LatestData.objects.get(
        device=sapa_dev,
        sub_device__isnull=True,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.DAILY,
    )
    assert sapa_d.created_datetime == completed_day_start
    assert sapa_d.data["pm10"] == 20.0
    assert sapa_d.data["co"] == 6000.0
    assert sapa_d.data["o3_8h"] == 80.0
    assert sapa_d.data["o3_1h"] == 80.0
    assert sapa_d.data["so2_1h"] == 15.0
    assert sapa_d.data["so2_24h"] == 15.0

    ospm_d = LatestData.objects.get(
        device=ospm_dev,
        sub_device__isnull=True,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.DAILY,
    )
    assert ospm_d.created_datetime == completed_day_start
    assert ospm_d.data["pm10"] == 20.0
    assert ospm_d.data["pm25"] == 10.0

    ospl_d = LatestData.objects.get(
        device=ospl_dev,
        sub_device__isnull=True,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.DAILY,
    )
    assert ospl_d.created_datetime == sound_day_start + timedelta(hours=2)
    assert ospl_d.data["leq"] == 60.0
    assert ospl_d.data["daytime_leq"] == 60.0
    assert ospl_d.data["nighttime_leq"] == 50.0
    assert ospl_d.data["humidity"] == pytest.approx(
        (15 * 40.0 + 9 * 60.0) / 24.0
    )

    # 4. Sync Daily Temperature (granularity = 20) for all 4 air devices
    # Must publish YESTERDAY's completed calendar day (NOT today's in-progress day!)
    temp_count = LatestAggregateSyncService.sync_daily_temperature_latest(
        now=ref_now, lookback_days=7
    )
    assert temp_count == 4
    sapa_temp = LatestData.objects.get(
        device=sapa_dev,
        sub_device__isnull=True,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.DAILY_TEMPERATURE,
    )
    expected_completed_cal_day = ref_now.replace(
        hour=0, minute=0, second=0, microsecond=0
    ) - timedelta(days=1)
    assert sapa_temp.created_datetime == expected_completed_cal_day
    assert sapa_temp.data["temperature_min"] == 20.0
    assert sapa_temp.data["temperature_max"] == 24.0

    # 5. Sync OSPL 30-minute (30), Daytime (7), and Nighttime (22)
    thirty_count = LatestAggregateSyncService.sync_thirty_min_latest(
        now=ref_now, lookback_hours=72
    )
    assert thirty_count == 1
    ospl_30m = LatestData.objects.get(
        device=ospl_dev,
        sub_device__isnull=True,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.THIRTY_MINUTE,
    )
    assert ospl_30m.created_datetime == sound_day_start + timedelta(hours=23)
    assert ospl_30m.data["leq"] == 60.0
    assert ospl_30m.data["humidity"] == 40.0
    assert ospl_30m.data["pressure"] == 102.0
    assert ospl_30m.data["temperature"] == 27.0

    daytime_count = LatestAggregateSyncService.sync_sound_daytime_latest(
        now=ref_now, lookback_days=7
    )
    assert daytime_count == 1
    ospl_day = LatestData.objects.get(
        device=ospl_dev,
        sub_device__isnull=True,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.DAYTIME,
    )
    assert ospl_day.created_datetime == sound_day_start + timedelta(hours=2)
    assert ospl_day.data["leq"] == 60.0
    # Verify true average (NOT raw CAGG sum of 15 * 40 = 600 / 15 * 102 = 1530)
    assert ospl_day.data["humidity"] == 40.0
    assert ospl_day.data["pressure"] == 102.0
    assert ospl_day.data["temperature_min"] == 27.0
    assert ospl_day.data["temperature_max"] == 27.0

    nighttime_count = LatestAggregateSyncService.sync_sound_nighttime_latest(
        now=ref_now, lookback_days=7
    )
    assert nighttime_count == 1
    ospl_night = LatestData.objects.get(
        device=ospl_dev,
        sub_device__isnull=True,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.NIGHTTIME,
    )
    assert ospl_night.created_datetime == sound_day_start
    assert ospl_night.data["leq"] == 50.0
    # Verify true average (NOT raw CAGG sum of 9 * 60 = 540 / 9 * 100 = 900)
    assert ospl_night.data["humidity"] == 60.0
    assert ospl_night.data["pressure"] == 100.0
    assert ospl_night.data["temperature_min"] == 15.0
    assert ospl_night.data["temperature_max"] == 15.0

    # Air devices must NOT get OSPL-only granularities
    assert not LatestData.objects.filter(
        device=sapa_dev,
        granularity__in=[
            Granularity.THIRTY_MINUTE,
            Granularity.DAYTIME,
            Granularity.NIGHTTIME,
        ],
    ).exists()

    # 6. Rolling hypertables (device_air12, device_air24), ORM models, and backfill
    # Verify both tables are real TimescaleDB hypertables with compression policies
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT hypertable_name, compression_enabled
            FROM timescaledb_information.hypertables
            WHERE hypertable_name IN ('device_air12', 'device_air24')
            ORDER BY hypertable_name;
            """
        )
        hypertables = dict(cursor.fetchall())
    assert hypertables == {"device_air12": True, "device_air24": True}

    # Verify step 1 (sync_air_nowcast) already persisted all 4 air devices into device_air12
    for dev_type, dev_id, expected_gases in (
        (DeviceType.SAPA, 1001, (40.0, 15.0)),
        (DeviceType.SATA, 1002, (30.0, 12.0)),
        (DeviceType.OSPM, 1003, None),
        (DeviceType.ESPS, 1004, None),
    ):
        air12_row = AirNowCast.objects.get(
            device_type=dev_type,
            device_id=dev_id,
            created_datetime=anchor_hour,
        )
        assert air12_row.pm10 == pytest.approx(expected_pm10_nc)
        if expected_gases is not None:
            exp_no2, exp_so2 = expected_gases
            assert air12_row.co == pytest.approx(1000.0)
            assert air12_row.no2 == pytest.approx(exp_no2)
            assert air12_row.so2_1h == pytest.approx(exp_so2)
            assert air12_row.so2_24h == pytest.approx(exp_so2)
            assert air12_row.o3_8h == pytest.approx(20.0)
            assert air12_row.o3_1h == pytest.approx(20.0)
        else:
            assert air12_row.co is None
            assert air12_row.no2 is None

    # Insert SUSPICIOUS/TEST spikes and an open-hour (12:00) reading to confirm
    # CAGGs exclude status != 0 and sync excludes the still-open 12:00 hour.
    SAPA.objects.bulk_create(
        [
            SAPA(
                created_datetime=anchor_hour + timedelta(minutes=3),
                device_id=1001,
                pm10=9999.0,
                pm25=9999.0,
                so2=9999.0,
                no2=9999.0,
                co=9999.0,
                o3=9999.0,
                status=DataStatus.SUSPICIOUS,
            ),
            SAPA(
                created_datetime=anchor_hour + timedelta(minutes=6),
                device_id=1001,
                pm10=8888.0,
                pm25=8888.0,
                status=DataStatus.TEST,
            ),
            SAPA(
                created_datetime=anchor_hour + timedelta(hours=1),  # 12:00 (open at 12:05!)
                device_id=1001,
                pm10=450.0,
                pm25=250.0,
                so2=99.0,
                no2=99.0,
                co=9900.0,
                o3=199.0,
                status=DataStatus.PRODUCTION,
            ),
        ]
    )
    ContinuousAggregateService.refresh_for_device(
        "SAPA", anchor_hour, anchor_hour + timedelta(hours=1)
    )

    # Backfill full range into device_air12 & device_air24 across all 4 air types
    for code in ("SAPA", "SATA", "OSPM", "ESPS"):
        bf = LatestAggregateSyncService.backfill_air_rolling_range(
            code, completed_day_start, anchor_hour, now=ref_now
        )
        assert bf["air12"] > 0
        assert bf["air24"] > 0

    # Before 18 valid hours (h=10 => only 11 hours), no invalid row is written to device_air24
    assert not AirRolling24h.objects.filter(
        device_type=DeviceType.OSPM,
        device_id=1003,
        created_datetime=completed_day_start + timedelta(hours=10),
    ).exists()

    # At last hour of completed AQI day (h=23), device_air24 matches SAPADaily exactly!
    end_of_day_r24 = AirRolling24h.objects.get(
        device_type=DeviceType.SAPA,
        device_id=1001,
        created_datetime=completed_day_start + timedelta(hours=23),
    )
    daily_sapa_view = SAPADaily.objects.get(
        device_id=1001, created_datetime=completed_day_start
    )
    assert end_of_day_r24.pm10 == pytest.approx(daily_sapa_view.pm10)
    assert end_of_day_r24.pm25 == pytest.approx(daily_sapa_view.pm25)
    assert end_of_day_r24.co == pytest.approx(daily_sapa_view.co)
    assert end_of_day_r24.o3_8h == pytest.approx(daily_sapa_view.o3_8h)

    # At anchor_hour (h=25, window h=2..25: 23 hours of 20.0 + 1 hour of 100.0) - unrounded!
    expected_r24_pm10 = (23 * 20.0 + 100.0) / 24.0
    expected_r24_pm25 = (23 * 10.0 + 50.0) / 24.0
    for dev_type, dev_id in (
        (DeviceType.SAPA, 1001),
        (DeviceType.SATA, 1002),
        (DeviceType.OSPM, 1003),
        (DeviceType.ESPS, 1004),
    ):
        row_24 = AirRolling24h.objects.get(
            device_type=dev_type, device_id=dev_id, created_datetime=anchor_hour
        )
        assert row_24.pm10 == pytest.approx(expected_r24_pm10)
        assert row_24.pm25 == pytest.approx(expected_r24_pm25)

    # Open 12:00 hour must NOT be materialized into device_air24 or LatestData(24)
    assert not AirRolling24h.objects.filter(
        device_type=DeviceType.SAPA,
        device_id=1001,
        created_datetime=anchor_hour + timedelta(hours=1),
    ).exists()

    # Explicit hourly sync for Granularity.TWENTY_FOUR_HOURS (24) at anchor_hour
    r24_count = LatestAggregateSyncService.sync_air_rolling_24h(
        anchor_hour=anchor_hour
    )
    assert r24_count == 4

    sapa_r24 = LatestData.objects.get(
        device=sapa_dev,
        sub_device__isnull=True,
        status=DataStatus.PRODUCTION,
        granularity=Granularity.TWENTY_FOUR_HOURS,
    )
    # Must pick closed anchor_hour (11:00), NOT open 12:00, and ignore SUSPICIOUS/TEST spikes
    assert sapa_r24.created_datetime == anchor_hour
    assert sapa_r24.data["pm10"] == pytest.approx(expected_r24_pm10)
    assert sapa_r24.data["pm25"] == pytest.approx(expected_r24_pm25)
    assert sapa_r24.data["co"] == 6000.0
    assert sapa_r24.data["o3_8h"] == 80.0
    assert sapa_r24.data["o3_1h"] == 80.0
    assert sapa_r24.data["so2_1h"] == 15.0
    assert sapa_r24.data["so2_24h"] == 15.0
    assert sapa_r24.data["no2"] == 40.0

    for air_dev in (sata_dev, ospm_dev, esps_dev):
        row = LatestData.objects.get(
            device=air_dev,
            sub_device__isnull=True,
            status=DataStatus.PRODUCTION,
            granularity=Granularity.TWENTY_FOUR_HOURS,
        )
        assert row.created_datetime == anchor_hour
        assert row.data["pm10"] == pytest.approx(expected_r24_pm10)
        assert row.data["pm25"] == pytest.approx(expected_r24_pm25)

    # OSPL and TEST device must NOT get granularity=24 or hypertable rows
    assert not LatestData.objects.filter(
        device=ospl_dev, granularity=Granularity.TWENTY_FOUR_HOURS
    ).exists()
    assert not LatestData.objects.filter(device=test_dev).exists()
    assert not AirNowCast.objects.filter(device_id=1099).exists()
    assert not AirRolling24h.objects.filter(device_id=1099).exists()

    # Backfilling an older range must NOT downgrade newer LatestData(12) / LatestData(24)
    LatestAggregateSyncService.sync_air_rolling_24h(
        anchor_hour=completed_day_start + timedelta(hours=23)
    )
    sapa_r24.refresh_from_db()
    assert sapa_r24.created_datetime == anchor_hour
    assert sapa_r24.data["pm10"] == pytest.approx(expected_r24_pm10)

    # Post-batch helper must include rolling_24h
    sapa_summary = LatestAggregateSyncService.sync_for_device_type("SAPA", now=ref_now)
    assert sapa_summary["rolling_24h"] == 1

    # Verify idempotency: re-running all syncs produces exact same row counts (no duplicates)
    before_latest = LatestData.objects.count()
    before_air12 = AirNowCast.objects.count()
    before_air24 = AirRolling24h.objects.count()
    LatestAggregateSyncService.sync_air_nowcast(anchor_hour=anchor_hour)
    LatestAggregateSyncService.sync_air_rolling_24h(anchor_hour=anchor_hour)
    LatestAggregateSyncService.sync_hourly_latest(now=ref_now, lookback_hours=72)
    LatestAggregateSyncService.sync_daily_latest(now=ref_now, lookback_days=7)
    LatestAggregateSyncService.sync_daily_temperature_latest(now=ref_now, lookback_days=7)
    LatestAggregateSyncService.sync_thirty_min_latest(now=ref_now, lookback_hours=72)
    LatestAggregateSyncService.sync_sound_daytime_latest(now=ref_now, lookback_days=7)
    LatestAggregateSyncService.sync_sound_nighttime_latest(now=ref_now, lookback_days=7)
    assert LatestData.objects.count() == before_latest
    assert AirNowCast.objects.count() == before_air12
    assert AirRolling24h.objects.count() == before_air24


@pytest.mark.django_db(transaction=True)
def test_ospl_sound_period_open_window_publishing_timeline():
    """
    Verifies exact sound publishing windows across a 2-day timeline:
    - Nighttime (22:00->07:00) publishes right at 07:06 AM without waiting for 22:00.
    - Daytime (07:00->22:00) and Daily Ldn never publish an in-progress day before 22:00.
    - 30-minute index never publishes an in-progress 30-min bucket.
    """
    ospl_dev = Device.objects.create(
        device_id=1055,
        device_type=DeviceType.OSPL,
        status=DeviceStatus.PRODUCTION,
        station_name="TimelineOSPL",
        city="Tehran",
        province="Tehran",
    )

    today_00 = timezone.localtime(timezone.now()).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    # Day 1 acoustic day: (today - 2d) 22:00 -> (today - 1d) 22:00 (labeled today - 1d 00:00)
    night1_start = today_00 - timedelta(days=1, hours=2)  # D-2 22:00
    day1_label = today_00 - timedelta(days=1)  # D-1 00:00
    # Day 2 acoustic day: (today - 1d) 22:00 -> today 22:00 (labeled today 00:00)
    night2_start = today_00 - timedelta(hours=2)  # D-1 22:00
    day2_label = today_00  # D 00:00

    rows = []
    # Day 1: Night 1 = 50 dB, Day 1 = 60 dB => Ldn1 = 60.0 dB
    for h in range(24):
        ts = night1_start + timedelta(hours=h)
        is_night = h < 9
        rows.append(
            OSPL(
                created_datetime=ts,
                device_id=1055,
                leq=50.0 if is_night else 60.0,
                humidity=55.0 if is_night else 35.0,
                pressure=100.0,
                temperature=14.0 if is_night else 26.0,
                status=DataStatus.PRODUCTION,
            )
        )
    # Day 2: Night 2 = 55 dB (9h), Day 2 = 65 dB (all 15h + a :30 reading inside 14:30 bucket)
    for h in range(24):
        ts = night2_start + timedelta(hours=h)
        is_night = h < 9
        rows.append(
            OSPL(
                created_datetime=ts,
                device_id=1055,
                leq=55.0 if is_night else 65.0,
                humidity=50.0 if is_night else 30.0,
                pressure=101.0,
                temperature=16.0 if is_night else 29.0,
                status=DataStatus.PRODUCTION,
            )
        )
    # Add an extra 14:30 bucket reading on Day 2 to verify open 30-min exclusion at 14:35
    rows.append(
        OSPL(
            created_datetime=today_00 + timedelta(hours=14, minutes=33),
            device_id=1055,
            leq=72.0,
            humidity=31.0,
            pressure=101.0,
            temperature=30.0,
            status=DataStatus.PRODUCTION,
        )
    )
    OSPL.objects.bulk_create(rows)

    # Materialize all buckets across both days (even open ones, like after a batch refresh)
    ContinuousAggregateService.refresh_for_device(
        "OSPL", night1_start, night2_start + timedelta(hours=23, minutes=30)
    )

    # Checkpoint 1: Day 2 at 07:06 AM (Night 2 just closed; Day 2 daytime just opened)
    at_07_06 = today_00 + timedelta(hours=7, minutes=6)
    LatestAggregateSyncService.sync_sound_nighttime_latest(now=at_07_06)
    LatestAggregateSyncService.sync_sound_daytime_latest(now=at_07_06)
    LatestAggregateSyncService.sync_daily_latest(
        device_types=(DeviceType.OSPL.value,), now=at_07_06
    )

    night_row = LatestData.objects.get(
        device=ospl_dev, granularity=Granularity.NIGHTTIME
    )
    assert night_row.created_datetime == night2_start
    assert night_row.data["leq"] == 55.0
    assert night_row.data["humidity"] == 50.0

    day_row = LatestData.objects.get(device=ospl_dev, granularity=Granularity.DAYTIME)
    assert day_row.created_datetime == day1_label
    assert day_row.data["leq"] == 60.0

    daily_row = LatestData.objects.get(device=ospl_dev, granularity=Granularity.DAILY)
    assert daily_row.created_datetime == day1_label
    assert daily_row.data["leq"] == 60.0

    # Checkpoint 2: Day 2 at 14:35 PM (14:30 30-min bucket is open; 14:00 is closed)
    at_14_35 = today_00 + timedelta(hours=14, minutes=35)
    LatestAggregateSyncService.sync_thirty_min_latest(now=at_14_35)
    thirty_row = LatestData.objects.get(
        device=ospl_dev, granularity=Granularity.THIRTY_MINUTE
    )
    assert thirty_row.created_datetime == today_00 + timedelta(hours=14)
    assert thirty_row.data["leq"] == 65.0

    # Checkpoint 2b: Day 2 at 15:02 PM (14:30 30-min bucket with 72.0 dB is now closed!)
    at_15_02 = today_00 + timedelta(hours=15, minutes=2)
    LatestAggregateSyncService.sync_thirty_min_latest(now=at_15_02)
    thirty_row.refresh_from_db()
    assert thirty_row.created_datetime == today_00 + timedelta(hours=14, minutes=30)
    assert thirty_row.data["leq"] == 72.0

    # Checkpoint 3: Day 2 at 22:06 PM (Day 2 daytime & Daily Ldn just closed!)
    at_22_06 = today_00 + timedelta(hours=22, minutes=6)
    summary = LatestAggregateSyncService.sync_for_device_type("OSPL", now=at_22_06)
    assert summary["thirty_min"] == 1
    assert summary["hourly"] == 1
    assert summary["daytime"] == 1
    assert summary["nighttime"] == 1
    assert summary["daily"] == 1

    import math

    # Hour 14 combined 65.0 and 72.0 => 10*log10((10^6.5 + 10^7.2) / 2)
    hour14_leq = 10.0 * math.log10((10.0**6.5 + 10.0**7.2) / 2.0)
    expected_day2_leq = 10.0 * math.log10(
        (14.0 * (10.0**6.5) + (10.0 ** (hour14_leq / 10.0))) / 15.0
    )
    expected_ldn2 = 10.0 * math.log10(
        (
            15.0 * (10.0 ** (expected_day2_leq / 10.0))
            + 9.0 * (10.0 ** ((55.0 + 10.0) / 10.0))
        )
        / 24.0
    )

    day_row.refresh_from_db()
    assert day_row.created_datetime == day2_label
    assert day_row.data["leq"] == pytest.approx(expected_day2_leq)
    # Hour 14 had 30.0 and 31.0 => avg 30.5; other 14 daytime hours had 30.0
    assert day_row.data["humidity"] == pytest.approx((14 * 30.0 + 30.5) / 15.0)

    daily_row.refresh_from_db()
    assert daily_row.created_datetime == day2_label
    assert daily_row.data["daytime_leq"] == pytest.approx(expected_day2_leq)
    assert daily_row.data["nighttime_leq"] == 55.0
    assert daily_row.data["leq"] == pytest.approx(expected_ldn2)


@pytest.mark.django_db(transaction=True)
def test_device_air12_and_air24_shared_device_id_across_types_and_old_backfill():
    """
    Verifies two critical properties of unified device_air12 / device_air24 hypertables:
    1. Same device_id across different device_types (SAPA 2001 & OSPM 2001) coexist
       without primary-key collision.
    2. Backfilling a 14-day-old batch populates historical device_air12 & device_air24
       rows without downgrading newer LatestData(12) / LatestData(24) rows.
    """
    sapa_dev = Device.objects.create(
        device_id=2001,
        device_type=DeviceType.SAPA,
        status=DeviceStatus.PRODUCTION,
        station_name="SharedIdSAPA",
        city="Tehran",
        province="Tehran",
    )
    ospm_dev = Device.objects.create(
        device_id=2001,
        device_type=DeviceType.OSPM,
        status=DeviceStatus.PRODUCTION,
        station_name="SharedIdOSPM",
        city="Tehran",
        province="Tehran",
    )

    ref_now = timezone.localtime(timezone.now()).replace(
        hour=12, minute=5, second=0, microsecond=0
    )
    recent_end = ref_now.replace(minute=0) - timedelta(hours=1)  # 11:00 today
    recent_start = recent_end - timedelta(hours=23)
    old_end = recent_end - timedelta(days=14)
    old_start = old_end - timedelta(hours=23)

    sapa_rows, ospm_rows = [], []
    for h in range(24):
        sapa_rows.append(
            SAPA(
                created_datetime=recent_start + timedelta(hours=h),
                device_id=2001,
                pm10=40.0,
                pm25=20.0,
                so2=10.0,
                no2=25.0,
                co=1200.0,
                o3=30.0,
                temperature=20.0,
                humidity=40.0,
                status=DataStatus.PRODUCTION,
            )
        )
        ospm_rows.append(
            OSPM(
                created_datetime=recent_start + timedelta(hours=h),
                device_id=2001,
                pm10=80.0,
                pm25=35.0,
                temperature=21.0,
                humidity=45.0,
                status=DataStatus.PRODUCTION,
            )
        )
        # 14-day-old historical batch for SAPA 2001 with different values
        sapa_rows.append(
            SAPA(
                created_datetime=old_start + timedelta(hours=h),
                device_id=2001,
                pm10=15.0,
                pm25=7.0,
                so2=5.0,
                no2=12.0,
                co=500.0,
                o3=18.0,
                temperature=18.0,
                humidity=38.0,
                status=DataStatus.PRODUCTION,
            )
        )
    SAPA.objects.bulk_create(sapa_rows)
    OSPM.objects.bulk_create(ospm_rows)

    ContinuousAggregateService.refresh_for_device("SAPA", recent_start, recent_end)
    ContinuousAggregateService.refresh_for_device("OSPM", recent_start, recent_end)
    ContinuousAggregateService.refresh_for_device("SAPA", old_start, old_end)

    # First sync recent hour for BOTH SAPA 2001 and OSPM 2001
    LatestAggregateSyncService.sync_air_nowcast(anchor_hour=recent_end)
    LatestAggregateSyncService.sync_air_rolling_24h(anchor_hour=recent_end)

    assert AirNowCast.objects.get(
        device_type=DeviceType.SAPA, device_id=2001, created_datetime=recent_end
    ).pm10 == pytest.approx(40.0)
    assert AirNowCast.objects.get(
        device_type=DeviceType.OSPM, device_id=2001, created_datetime=recent_end
    ).pm10 == pytest.approx(80.0)
    assert AirRolling24h.objects.get(
        device_type=DeviceType.SAPA, device_id=2001, created_datetime=recent_end
    ).pm10 == pytest.approx(40.0)
    assert AirRolling24h.objects.get(
        device_type=DeviceType.OSPM, device_id=2001, created_datetime=recent_end
    ).pm10 == pytest.approx(80.0)

    # Now backfill the 14-day-old SAPA batch
    bf = LatestAggregateSyncService.backfill_air_rolling_range(
        "SAPA", old_start, old_end, now=ref_now
    )
    assert bf["air12"] > 0
    assert bf["air24"] > 0

    # Historical rows exist in device_air12 & device_air24
    assert AirNowCast.objects.get(
        device_type=DeviceType.SAPA, device_id=2001, created_datetime=old_end
    ).pm10 == pytest.approx(15.0)
    assert AirRolling24h.objects.get(
        device_type=DeviceType.SAPA, device_id=2001, created_datetime=old_end
    ).pm10 == pytest.approx(15.0)

    # Newer LatestData(12) & LatestData(24) for SAPA 2001 must remain at recent_end (40.0)!
    latest_12 = LatestData.objects.get(
        device=sapa_dev, granularity=Granularity.TWELVE_HOURS
    )
    latest_24 = LatestData.objects.get(
        device=sapa_dev, granularity=Granularity.TWENTY_FOUR_HOURS
    )
    assert latest_12.created_datetime == recent_end
    assert latest_12.data["pm10"] == pytest.approx(40.0)
    assert latest_24.created_datetime == recent_end
    assert latest_24.data["pm10"] == pytest.approx(40.0)
    assert LatestData.objects.get(
        device=ospm_dev, granularity=Granularity.TWENTY_FOUR_HOURS
    ).data["pm10"] == pytest.approx(80.0)


@pytest.mark.django_db(transaction=True)
def test_offline_station_nowcast_preserved_and_rolling_24h_handles_missing_hours():
    """
    End-to-end verification of both offline edge cases:
    1. When a SAPA station goes offline for 3+ hours, sync_air_nowcast must NOT
       overwrite LatestData(TWELVE_HOURS) with a so2_24h-only row whose AQI is None.
    2. When SAPA / OSPM misses 1..6 hours (still >= 18/24 valid hours),
       sync_air_rolling_24h MUST still emit valid rows for the missing hour(s)
       without rounding, and stop emitting once offline >= 7 hours (< 18 valid hours).
    """
    sapa_dev = Device.objects.create(
        device_id=2051,
        device_type=DeviceType.SAPA,
        status=DeviceStatus.PRODUCTION,
        station_name="OfflineEdgeSAPA",
        city="Shiraz",
        province="Fars",
    )
    ospm_dev = Device.objects.create(
        device_id=2052,
        device_type=DeviceType.OSPM,
        status=DeviceStatus.PRODUCTION,
        station_name="OfflineEdgeOSPM",
        city="Shiraz",
        province="Fars",
    )

    ref_now = timezone.localtime(timezone.now()).replace(
        hour=15, minute=5, second=0, microsecond=0
    )
    last_online_hour = ref_now.replace(minute=0) - timedelta(hours=4)  # 11:00
    seed_start = last_online_hour - timedelta(hours=23)  # yesterday 12:00

    # Seed 24 valid hours ending at 11:00 (23 hours of 12.0 + 1 hour of 13.44 => mean 12.06!)
    sapa_rows, ospm_rows = [], []
    for h in range(24):
        ts = seed_start + timedelta(hours=h)
        pm25 = 13.44 if h == 0 else 12.0
        sapa_rows.append(
            SAPA(
                created_datetime=ts,
                device_id=2051,
                pm10=54.96,
                pm25=pm25,
                so2=15.0,
                no2=30.0,
                co=4450.0,
                o3=40.0,
                temperature=20.0,
                humidity=40.0,
                status=DataStatus.PRODUCTION,
            )
        )
        ospm_rows.append(
            OSPM(
                created_datetime=ts,
                device_id=2052,
                pm10=54.96,
                pm25=pm25,
                temperature=20.0,
                humidity=40.0,
                status=DataStatus.PRODUCTION,
            )
        )
    SAPA.objects.bulk_create(sapa_rows)
    OSPM.objects.bulk_create(ospm_rows)

    ContinuousAggregateService.refresh_for_device("SAPA", seed_start, last_online_hour)
    ContinuousAggregateService.refresh_for_device("OSPM", seed_start, last_online_hour)

    # Sync at last_online_hour (11:00): establishes valid NowCast & Rolling 24h
    LatestAggregateSyncService.sync_air_nowcast(anchor_hour=last_online_hour)
    LatestAggregateSyncService.sync_air_rolling_24h(anchor_hour=last_online_hour)

    sapa_nc = LatestData.objects.get(
        device=sapa_dev, granularity=Granularity.TWELVE_HOURS
    )
    assert sapa_nc.created_datetime == last_online_hour
    assert sapa_nc.data["pm25"] == pytest.approx(12.0)

    # Rolling 24h mean is exact 12.06 (NOT rounded to 12.1!), so EPA legacy PM2.5 AQI == 50
    sapa_r24 = LatestData.objects.get(
        device=sapa_dev, granularity=Granularity.TWENTY_FOUR_HOURS
    )
    assert sapa_r24.data["pm25"] == pytest.approx(12.06)
    assert AQICalculator.PM25(sapa_r24.data["pm25"]) == 50

    # 1 hour offline (12:00, missing hourly row): 23/24 valid hours >= 18 -> rolling 24h STILL emits!
    offline_1h = last_online_hour + timedelta(hours=1)
    r24_1h = LatestAggregateSyncService.sync_air_rolling_24h(anchor_hour=offline_1h)
    assert r24_1h == 2
    assert AirRolling24h.objects.filter(
        device_type=DeviceType.SAPA, device_id=2051, created_datetime=offline_1h
    ).exists()
    assert AirRolling24h.objects.filter(
        device_type=DeviceType.OSPM, device_id=2052, created_datetime=offline_1h
    ).exists()

    # 3 hours offline (14:00):
    # - NowCast must NOT emit a so2_24h-only zombie row or overwrite LatestData(12)
    # - Rolling 24h STILL has 21/24 valid hours >= 18 -> valid row
    offline_3h = last_online_hour + timedelta(hours=3)
    nc_3h = LatestAggregateSyncService.sync_air_nowcast(anchor_hour=offline_3h)
    assert nc_3h == 0
    assert not AirNowCast.objects.filter(
        device_type=DeviceType.SAPA, device_id=2051, created_datetime=offline_3h
    ).exists()
    sapa_nc.refresh_from_db()
    assert sapa_nc.created_datetime == last_online_hour  # preserved!

    r24_3h = LatestAggregateSyncService.sync_air_rolling_24h(anchor_hour=offline_3h)
    assert r24_3h == 2

    # 7 hours offline (18:00): only 17/24 valid hours (< 18) -> rolling 24h must NOT emit!
    offline_7h = last_online_hour + timedelta(hours=7)
    r24_7h = LatestAggregateSyncService.sync_air_rolling_24h(anchor_hour=offline_7h)
    assert r24_7h == 0
    assert not AirRolling24h.objects.filter(
        device_type=DeviceType.SAPA, device_id=2051, created_datetime=offline_7h
    ).exists()


@pytest.mark.django_db(transaction=True)
def test_backfill_air_rolling_range_extends_30h_for_gas_devices():
    """
    For SAPA/SATA, a single backfilled hour H affects 8h rolling CO/O3 through H+7h
    and thus 24h max of 8h rolling CO/O3 in device_air24 through H+30h.
    """
    Device.objects.create(
        device_id=2091,
        device_type=DeviceType.SAPA,
        status=DeviceStatus.PRODUCTION,
        station_name="GasTailSAPA",
        city="Shiraz",
        province="Fars",
    )
    ref_now = timezone.localtime(timezone.now()).replace(
        minute=10, second=0, microsecond=0
    )
    start_h = ref_now.replace(minute=0) - timedelta(hours=40)
    # Seed 38 consecutive hours; put a big CO spike at hour 0 (H)
    rows = [
        SAPA(
            created_datetime=start_h + timedelta(hours=h),
            device_id=2091,
            pm10=20.0,
            pm25=10.0,
            so2=10.0,
            no2=20.0,
            co=9000.0 if h == 0 else 1000.0,
            o3=30.0,
            temperature=20.0,
            humidity=40.0,
            status=DataStatus.PRODUCTION,
        )
        for h in range(38)
    ]
    SAPA.objects.bulk_create(rows)
    ContinuousAggregateService.refresh_for_device(
        "SAPA", start_h, start_h + timedelta(hours=37)
    )

    # Backfill ONLY the single spiked hour [start_h, start_h]
    LatestAggregateSyncService.backfill_air_rolling_range(
        "SAPA", start_h, start_h, now=ref_now
    )

    # Hour +30h MUST be recomputed and reflect the 8h rolling average that included H=0!
    row_30 = AirRolling24h.objects.get(
        device_type=DeviceType.SAPA,
        device_id=2091,
        created_datetime=start_h + timedelta(hours=30),
    )
    # At h=7, co_8h = (9000 + 7*1000) / 8 = 2000.0, which is still inside w24 at h=30 (h=7..30)!
    assert row_30.co == pytest.approx(2000.0)
