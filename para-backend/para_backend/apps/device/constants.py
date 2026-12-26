from datetime import timedelta

from para_backend.settings.base import get_env_var
from .models import DataStatus, DeviceType

MAX_ERROR_CODE = 32767  # PostgreSQL SMALLINT upper bound
MAX_BATCH_RECORDS = int(get_env_var("MAX_BATCH_RECORDS", 500))
MAX_FUTURE_SKEW = timedelta(minutes=5)
MAX_BATCH_PAST_AGE_DAYS = int(get_env_var("MAX_BATCH_PAST_AGE_DAYS", 365))
MAX_BATCH_PAST_AGE = timedelta(days=MAX_BATCH_PAST_AGE_DAYS)
BULK_INSERT_BATCH_SIZE = 500

BATCH_ACK_TTL_SECONDS = 15 * 60
CAGG_WINDOW_TTL_SECONDS = 2 * 60 * 60
CAGG_MIN_AGE = timedelta(hours=1)
CAGG_FALLBACK_COUNTDOWN = 5 * 60
CAGG_LOCK_TTL_SECONDS = 10 * 60

DEFAULT_MIN_GAP_MAP = {
    DataStatus.TEST: timedelta(seconds=int(get_env_var("DEFAULT_MIN_GAP_TEST", 30))),
    DataStatus.PRODUCTION: timedelta(
        seconds=int(get_env_var("DEFAULT_MIN_GAP_PRODUCTION", 120))
    ),
    DataStatus.SUSPICIOUS: timedelta(
        seconds=int(get_env_var("DEFAULT_MIN_GAP_SUSPICIOUS", 60))
    ),
}

# Explicit per-category / per-device sensor thresholds.
# Each DeviceSpec picks its own dict so ambient air limits never leak onto
# unrelated devices (e.g. high-temperature industrial stacks).
AIR_THRESHOLD = {
    "so2": (0, 1000),
    "no2": (0, 1000),
    "co": (0, 12500),
    "o3": (0, 1000),
    "pm10": (0, 1000),
    "pm25": (0, 1000),
    "temperature": (-40, 90),
    "humidity": (0, 100),
}

# Backward-compatible alias
DEFAULT_SENSOR_THRESHOLD = AIR_THRESHOLD

SOUND_THRESHOLD = {
    "leq": (20, 145),
    "spl": (20, 145),
    "spl_min": (20, 145),
    "spl_max": (20, 145),
    "temperature": (-40, 90),
    "humidity": (0, 100),
    "pressure": (30, 110),
}

KIT_THRESHOLD = {
    "pressure": (30, 110),
    "voc": (0, 21),
    "spl": (20, 145),
}

WEATHER_THRESHOLD = {
    "temperature": (-40, 90),
    "humidity": (0, 100),
    "wind_direction": (0, 360),
}

PHMETER_THRESHOLD = {
    "ph": (0, 14),
    "ph_min": (0, 14),
    "ph_max": (0, 14),
    "ph_avg": (0, 14),
}

# Placeholder threshold maps ready for hardware-specific ranges when provided.
STACK_THRESHOLD = {}
OSPLC1_THRESHOLD = {}
MULTIGAS_THRESHOLD = {}

# Per-category / per-device storage resolutions (rounding step applied before DB save).
# For example, 0.1 rounds 20.14 -> 20.1, 0.01 rounds 1.256 -> 1.26, 1 rounds 180.6 -> 181.0.
AIR_RESOLUTION = {
    "pm10": 0.1,
    "pm25": 0.1,
    "so2": 0.1,
    "no2": 0.1,
    "o3": 0.1,
    "co": 0.1,
    "temperature": 0.1,
    "humidity": 0.1,
    "flow": 0.01,
    "pressure": 0.1,
    "wind_speed": 0.1,
    "wind_direction": 1,
    "spl": 0.1,
    "tvoc": 0.01,
}

WEATHER_RESOLUTION = {
    "temperature": 0.1,
    "humidity": 0.1,
    "solar_radiation": 0.1,
    "rain": 0.1,
    "snow": 0.1,
    "evaporation": 0.1,
    "wind_speed": 0.1,
    "wind_direction": 1,
    "soil_temperature": 0.1,
    "soil_moisture": 0.1,
}

SOUND_RESOLUTION = {
    "leq": 0.1,
    "spl": 0.1,
    "spl_min": 0.1,
    "spl_max": 0.1,
    "pressure": 0.1,
    "temperature": 0.1,
    "humidity": 0.1,
}

OSPLC1_RESOLUTION = {
    "rh": 0.1,
    "laf": 0.1,
    "las": 0.1,
    "lcf": 0.1,
    "lcs": 0.1,
    "lzf": 0.1,
    "lzs": 0.1,
    "power": 0.01,
    "temp_inside": 0.1,
    "temp_outside": 0.1,
    "fleq_8h": 0.1,
    "laf_max": 0.1,
    "laf_min": 0.1,
    "las_max": 0.1,
    "las_min": 0.1,
    "laeq_t": 0.1,
    "la_peak": 0.1,
    "lcf_max": 0.1,
    "lcf_min": 0.1,
    "lcs_max": 0.1,
    "lcs_min": 0.1,
    "lceq_t": 0.1,
    "lc_peak": 0.1,
    "lzf_max": 0.1,
    "lzf_min": 0.1,
    "lzeq_t": 0.1,
    "lz_peak": 0.1,
    "lzs_min": 0.1,
    "lzs_max": 0.1,
    "rleq_8h": 0.1,
    "current": 0.01,
    "fleq_24h": 0.1,
    "rleq_24h": 0.1,
    "voltage": 0.01,
    "daily_idx": 0.1,
    "night_idx": 0.1,
    "online_idx": 0.1,
    "pressure": 0.1,
}

STACK_RESOLUTION = {
    "co": 0.1,
    "no": 0.1,
    "no2": 0.1,
    "so2": 0.1,
    "flow": 0.01,
    "o2": 0.1,
    "h2s": 0.1,
    "dust": 0.1,
    "temperature": 0.1,
    "pressure": 0.1,
}

PHMETER_RESOLUTION = {
    "ph": 0.01,
    "ph_min": 0.01,
    "ph_max": 0.01,
    "ph_avg": 0.01,
    "temperature": 0.1,
    "temperature_avg": 0.1,
    "temperature_min": 0.1,
    "temperature_max": 0.1,
}

KIT_RESOLUTION = {
    "spl": 0.1,
    "voc": 0.01,
    "pressure": 0.1,
}

MULTIGAS_RESOLUTION = {
    "nh3": 0.01,
    "voc": 0.01,
}

# Legacy Kit firmware sent integer `dvc` codes for the parent device type.
LEGACY_PARENT_DEVICE_TYPE_MAP = {
    "0": DeviceType.SAPA.value,
    "1": DeviceType.OSPM.value,
}
