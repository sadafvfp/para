from datetime import timedelta

from para_backend.settings.base import get_env_var
from .models import DataStatus, DeviceType

MAX_ERROR_CODE = 32767  # PostgreSQL SMALLINT upper bound
MAX_BATCH_RECORDS = int(get_env_var("MAX_BATCH_RECORDS", 500))
MAX_FUTURE_SKEW = timedelta(minutes=5)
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
    "so2": (0, 1100),
    "no2": (0, 1100),
    "co": (0, 13000),
    "o3": (0, 1100),
    "pm10": (0, 500),
    "pm25": (0, 500),
    "temperature": (-45, 95),
    "humidity": (0, 100),
}

# Backward-compatible alias
DEFAULT_SENSOR_THRESHOLD = AIR_THRESHOLD

SOUND_THRESHOLD = {
    "leq": (20, 145),
    "spl": (20, 145),
    "spl_min": (20, 145),
    "spl_max": (20, 145),
    "temperature": (-45, 95),
    "humidity": (0, 100),
    "pressure": (0, 120),
}

KIT_THRESHOLD = {
    "pressure": (0, 120),
    "voc": (0, 21),
    "spl": (25, 145),
}

WEATHER_THRESHOLD = {
    "temperature": (-45, 95),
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

# Legacy Kit firmware sent integer `dvc` codes for the parent device type.
LEGACY_PARENT_DEVICE_TYPE_MAP = {
    "0": DeviceType.SAPA.value,
    "1": DeviceType.OSPM.value,
}
