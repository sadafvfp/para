from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping
from types import MappingProxyType

from para_backend.apps.device.models.enums import DeviceType


@dataclass(frozen=True)
class AQMSPollutantSpec:
    """Mapping between internal hourly aggregate column and AQMS JSON payload keys."""

    code: str
    db_column: str
    aqms_value_key: str
    aqms_percent_key: str
    decimals: int = 2
    default_scale: float = 1.0
    min_valid: float | None = 0.0
    max_valid: float | None = None


AQMS_POLLUTANT_SPECS: Mapping[str, AQMSPollutantSpec] = MappingProxyType(
    {
        "PM10": AQMSPollutantSpec(
            code="PM10",
            db_column="pm10",
            aqms_value_key="PM10",
            aqms_percent_key="PM10_Percent",
            decimals=2,
            min_valid=0.0,
            max_valid=31000.0,
        ),
        "PM2_5": AQMSPollutantSpec(
            code="PM2_5",
            db_column="pm25",
            aqms_value_key="PM2_5",
            aqms_percent_key="PM2_5_Percent",
            decimals=2,
            min_valid=0.0,
            max_valid=31000.0,
        ),
        "SO2": AQMSPollutantSpec(
            code="SO2",
            db_column="so2",
            aqms_value_key="SO2",
            aqms_percent_key="SO2_Percent",
            decimals=2,
            min_valid=0.0,
            max_valid=5000.0,
        ),
        "NO2": AQMSPollutantSpec(
            code="NO2",
            db_column="no2",
            aqms_value_key="NO2",
            aqms_percent_key="NO2_Percent",
            decimals=2,
            min_valid=0.0,
            max_valid=5000.0,
        ),
        "O3": AQMSPollutantSpec(
            code="O3",
            db_column="o3",
            aqms_value_key="O3",
            aqms_percent_key="O3_Percent",
            decimals=2,
            min_valid=0.0,
            max_valid=5000.0,
        ),
        "CO": AQMSPollutantSpec(
            code="CO",
            db_column="co",
            aqms_value_key="CO",
            aqms_percent_key="CO_Percent",
            decimals=2,
            min_valid=0.0,
            max_valid=100000.0,
        ),
        "NO": AQMSPollutantSpec(
            code="NO",
            db_column="no",
            aqms_value_key="NO",
            aqms_percent_key="NO_Percent",
            decimals=2,
            min_valid=0.0,
            max_valid=5000.0,
        ),
        "NOx": AQMSPollutantSpec(
            code="NOx",
            db_column="nox",
            aqms_value_key="NOx",
            aqms_percent_key="NOx_Percent",
            decimals=2,
            min_valid=0.0,
            max_valid=5000.0,
        ),
    }
)

DEFAULT_ENABLED_POLLUTANTS: tuple[str, ...] = ("PM10", "PM2_5")
GAS_POLLUTANTS: tuple[str, ...] = ("SO2", "NO2", "O3", "CO")
ALL_STANDARD_POLLUTANTS: tuple[str, ...] = DEFAULT_ENABLED_POLLUTANTS + GAS_POLLUTANTS

# TimescaleDB hourly continuous aggregates for internal air devices
AQMS_HOURLY_CAGG_BY_DEVICE_TYPE: Mapping[str, tuple[str, frozenset[str]]] = MappingProxyType(
    {
        DeviceType.SAPA.value: (
            "hourly_sapa",
            frozenset({"pm10", "pm25", "so2", "no2", "o3", "co"}),
        ),
        DeviceType.SATA.value: (
            "hourly_sata",
            frozenset({"pm10", "pm25", "so2", "no2", "o3", "co"}),
        ),
        DeviceType.OSPM.value: (
            "hourly_ospm",
            frozenset({"pm10", "pm25"}),
        ),
        DeviceType.ESPS.value: (
            "hourly_esps",
            frozenset({"pm10", "pm25"}),
        ),
    }
)

# Cache keys & TTLs
AQMS_CONFIG_CACHE_KEY = "aqms:config:v1"
AQMS_CONFIG_CACHE_TTL_SECONDS = 30
AQMS_TOKEN_CACHE_PREFIX = "aqms:token"
AQMS_TOKEN_LOCK_PREFIX = "aqms:auth_lock"
AQMS_CRED_COOLDOWN_PREFIX = "aqms:cred_cooldown"
AQMS_DEVICE_LOCK_PREFIX = "aqms:device_lock"
AQMS_SCRAPE_LOCK_KEY = "aqms:scrape_lock"

AQMS_TOKEN_SAFETY_BUFFER_SECONDS = 180
AQMS_MIN_TOKEN_TTL_SECONDS = 60
AQMS_AUTH_LOCK_TTL_SECONDS = 35
AQMS_DEVICE_LOCK_TTL_SECONDS = 180
AQMS_SCRAPE_LOCK_TTL_SECONDS = 300
AQMS_TRANSIENT_COOLDOWN_SECONDS = 60

# Response/error truncation limits
AQMS_MAX_ERROR_MESSAGE_LENGTH = 1000
AQMS_MAX_SANITIZED_RESPONSE_LENGTH = 2000

# Retry backoff schedule (seconds) for transient submission failures
AQMS_TRANSIENT_BACKOFF_BASE_SECONDS = 120
AQMS_TRANSIENT_BACKOFF_CAP_SECONDS = 3600

# Scrape granularities on https://aqms.doe.ir/Home/GetAQIData/
AQMS_REMOTE_TYPE_24H = 1
AQMS_REMOTE_TYPE_12H = 2

# Browser-like headers for AQMS web scraping
AQMS_SCRAPE_DEFAULT_HEADERS = MappingProxyType(
    {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/125.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json, text/html, application/xhtml+xml, */*;q=0.8",
    }
)

# Pollutant order used when deriving overall AQI & dominant pollutant from scraped AQI columns
AQMS_MEASUREMENT_AQI_FIELDS: tuple[tuple[str, str], ...] = (
    ("pm25_aqi", "PM2.5"),
    ("pm10_aqi", "PM10"),
    ("so2_aqi", "SO2"),
    ("no2_aqi", "NO2"),
    ("o3_aqi", "O3"),
    ("co_aqi", "CO"),
)
