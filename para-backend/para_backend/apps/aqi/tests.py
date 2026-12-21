import pytest

from para_backend.apps.aqi.AQICalculator import (
    AQICalculator,
    STANDARD_EPA_2024,
    STANDARD_LEGACY,
)
from para_backend.apps.aqi.serializers import AQISerializer, AQISerializer1


def test_default_standard_is_legacy_and_settings_override_works(settings):
    assert AQICalculator.resolve_standard() == STANDARD_LEGACY
    assert AQICalculator.PM25(12.0) == 50  # legacy Good ceiling

    settings.AQI_STANDARD = STANDARD_EPA_2024
    assert AQICalculator.resolve_standard() == STANDARD_EPA_2024
    assert AQICalculator.PM25(9.0) == 50  # EPA 2024 Good ceiling
    assert AQICalculator.PM25(12.0) == 56  # Moderate under EPA 2024

    # Explicit per-call standard always overrides settings
    assert AQICalculator.PM25(12.0, standard=STANDARD_LEGACY) == 50

    with pytest.raises(ValueError, match="Unknown AQI standard"):
        AQICalculator.PM25(10.0, standard="unknown")


@pytest.mark.parametrize("bad", [None, -1, -0.1, True, False, float("nan"), float("inf"), "abc"])
def test_invalid_inputs_return_none_safely(bad):
    assert AQICalculator.PM25(bad) is None
    assert AQICalculator.PM10(bad) is None
    assert AQICalculator.NO2(bad) is None
    assert AQICalculator.CO(bad) is None
    assert AQICalculator.SO2(value_1h=bad, value_24h=bad) is None
    assert AQICalculator.O3(value_8h=bad, value_1h=bad) is None


def test_pm25_legacy_and_epa_2024_breakpoints_truncation_rounding_and_beyond_500():
    # EPA round-half-up: 50 * 3.0 / 12.0 = 12.5 -> 13 (Python banker's round would give 12)
    assert AQICalculator.PM25(3.0, standard=STANDARD_LEGACY) == 13

    # EPA TAD worked example: 35.9 µg/m³ -> 102
    assert AQICalculator.PM25(35.9, standard=STANDARD_LEGACY) == 102
    assert AQICalculator.PM25(35.9, standard=STANDARD_EPA_2024) == 102

    # Truncation to 1 decimal place (no gap between 12.0 and 12.1 or 9.0 and 9.1)
    assert AQICalculator.PM25(12.09, standard=STANDARD_LEGACY) == 50
    assert AQICalculator.PM25(12.1, standard=STANDARD_LEGACY) == 51
    assert AQICalculator.PM25(9.09, standard=STANDARD_EPA_2024) == 50
    assert AQICalculator.PM25(9.1, standard=STANDARD_EPA_2024) == 51

    # Upper tiers differ between Legacy (2018) and EPA May 2024
    assert AQICalculator.PM25(125.4, standard=STANDARD_EPA_2024) == 200
    assert AQICalculator.PM25(125.5, standard=STANDARD_EPA_2024) == 201
    assert AQICalculator.PM25(150.4, standard=STANDARD_LEGACY) == 200
    assert AQICalculator.PM25(225.4, standard=STANDARD_EPA_2024) == 300
    assert AQICalculator.PM25(225.5, standard=STANDARD_EPA_2024) == 301
    assert AQICalculator.PM25(325.4, standard=STANDARD_EPA_2024) == 500
    assert AQICalculator.PM25(500.4, standard=STANDARD_LEGACY) == 500

    # EPA "Beyond the AQI" (> 500) linear extrapolation using top Hazardous slope
    assert AQICalculator.PM25(550.0, standard=STANDARD_LEGACY) == 533
    assert AQICalculator.PM25(350.0, standard=STANDARD_EPA_2024) == 549


def test_pm10_co_and_no2_truncation_breakpoints_and_beyond_500():
    # PM10 integer truncation & legacy vs 2024 Hazardous slope
    assert AQICalculator.PM10(54.9) == 50
    assert AQICalculator.PM10(55.0) == 51
    assert AQICalculator.PM10(465, standard=STANDARD_LEGACY) == 351
    assert AQICalculator.PM10(465, standard=STANDARD_EPA_2024) == 345
    assert AQICalculator.PM10(604) == 500
    assert AQICalculator.PM10(704, standard=STANDARD_LEGACY) == 600
    assert AQICalculator.PM10(704, standard=STANDARD_EPA_2024) == 611

    # CO ppb -> ppm truncated to 1 decimal place (fixes 4.45 ppm -> 500 bug!)
    assert AQICalculator.CO(4450) == 50  # 4.45 -> 4.4 ppm -> 50
    assert AQICalculator.CO(9490) == 100  # 9.49 -> 9.4 ppm -> 100
    assert AQICalculator.CO(8400) == 90  # EPA worked example: 8.4 ppm -> 90
    assert AQICalculator.CO(50400) == 500
    assert AQICalculator.CO(60400, standard=STANDARD_LEGACY) == 600
    assert AQICalculator.CO(60400, standard=STANDARD_EPA_2024) == 600

    # NO2 ppb integer truncation & Beyond-AQI
    assert AQICalculator.NO2(53.9) == 50
    assert AQICalculator.NO2(100) == 100
    assert AQICalculator.NO2(2049) == 500
    assert AQICalculator.NO2(2449, standard=STANDARD_LEGACY) == 599
    assert AQICalculator.NO2(2449, standard=STANDARD_EPA_2024) == 600


def test_so2_exact_epa_1h_and_24h_rules():
    # Normal 1-hour SO2 (0-304 ppb -> 0-200)
    assert AQICalculator.SO2(value_1h=35.9) == 50
    assert AQICalculator.SO2(value_1h=185) == 150
    assert AQICalculator.SO2(value_1h=304) == 200

    # 1h > 304 without valid >= 305 24h caps at 200 (must NOT return 500!)
    assert AQICalculator.SO2(value_1h=310, value_24h=None) == 200
    assert AQICalculator.SO2(value_1h=310, value_24h=100) == 200
    assert AQICalculator.SO2(value_1h=400, value_24h=304) == 200

    # 24h >= 305 takes precedence even when 1h dropped below 304
    assert AQICalculator.SO2(value_1h=150, value_24h=400) == 232

    # 24h < 305 alone does not define AQI under EPA
    assert AQICalculator.SO2(value_1h=None, value_24h=200) is None

    # 24h Hazardous + Beyond-AQI (> 1004 ppb)
    assert AQICalculator.SO2(value_24h=1004) == 500
    assert AQICalculator.SO2(value_24h=1204, standard=STANDARD_LEGACY) == 599
    assert AQICalculator.SO2(value_24h=1204, standard=STANDARD_EPA_2024) == 600


def test_o3_exact_epa_8h_and_1h_rules():
    # Normal 8-hour O3
    assert AQICalculator.O3(value_8h=54.8) == 50
    assert AQICalculator.O3(value_8h=77, value_1h=130) == 122  # max(122, 107)

    # 1-hour O3 below 125 ppb has no EPA AQI
    assert AQICalculator.O3(value_8h=None, value_1h=124) is None
    assert AQICalculator.O3(value_8h=None, value_1h=125) == 101

    # 8-hour O3 > 200 ppb floors at 300 (never returns None); 1h >= 405 takes over > 300
    assert AQICalculator.O3(value_8h=220, value_1h=None) == 300
    assert AQICalculator.O3(value_8h=220, value_1h=450) == 346

    # 1-hour O3 Beyond-AQI (> 604 ppb)
    assert AQICalculator.O3(value_1h=604) == 500
    assert AQICalculator.O3(value_1h=704, standard=STANDARD_LEGACY) == 600
    assert AQICalculator.O3(value_1h=704, standard=STANDARD_EPA_2024) == 600


def test_calculate_all_category_and_serializers_with_nowcast_daily_fields():
    nowcast_row = {
        "pm10": 80.0,
        "pm25": 35.9,
        "no2": 40.0,
        "co": 8400.0,
        "so2_1h": 310.0,
        "so2_24h": 400.0,
        "o3_8h": 77.0,
        "o3_1h": 130.0,
    }

    res = AQICalculator.calculate_all(nowcast_row)
    assert res == {
        "pm10_aqi": 63,
        "pm25_aqi": 102,
        "no2_aqi": 38,
        "co_aqi": 90,
        "so2_aqi": 232,
        "o3_aqi": 122,
        "aqi": 232,
        "main_pollutant": "SO2",
    }

    # Category metadata including Beyond-AQI flag
    assert AQICalculator.get_category(232)["name"] == "Very Unhealthy"
    assert AQICalculator.get_category(232)["beyond_aqi"] is False
    assert AQICalculator.get_category(550)["name"] == "Hazardous"
    assert AQICalculator.get_category(550)["beyond_aqi"] is True

    # Serializers work cleanly with paired EPA fields and context standard override
    ser = AQISerializer(nowcast_row)
    assert ser.data["so2_aqi"] == 232
    assert ser.data["o3_aqi"] == 122
    assert ser.data["aqi"] == 232
    assert ser.data["main_pollutant"] == "SO2"

    ser1 = AQISerializer1({"pm25": 12.0}, context={"aqi_standard": STANDARD_EPA_2024})
    assert ser1.data["pm25_aqi"] == 56
    assert ser1.data["aqi"] == 56
    assert ser1.data["main_pollutant"] == "PM2.5"
