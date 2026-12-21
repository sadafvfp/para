from dataclasses import dataclass, field
from datetime import timedelta
import math
from types import MappingProxyType
from typing import Mapping

from django.db import models

from .constants import (
    AIR_RESOLUTION,
    AIR_THRESHOLD,
    DEFAULT_MIN_GAP_MAP,
    KIT_RESOLUTION,
    KIT_THRESHOLD,
    MULTIGAS_RESOLUTION,
    MULTIGAS_THRESHOLD,
    OSPLC1_RESOLUTION,
    OSPLC1_THRESHOLD,
    PHMETER_RESOLUTION,
    PHMETER_THRESHOLD,
    SOUND_RESOLUTION,
    SOUND_THRESHOLD,
    STACK_RESOLUTION,
    STACK_THRESHOLD,
    WEATHER_RESOLUTION,
    WEATHER_THRESHOLD,
)
from .models import (
    ESPS,
    OPSGA,
    OSPL,
    OSPLC1,
    OSPM,
    SAPA,
    SATA,
    SATA2,
    DataStatus,
    DeviceCategory,
    DeviceType,
    Kit,
    MultiGas,
    PHmeter,
    SubDeviceType,
)


@dataclass(frozen=True)
class DeviceSpec:
    """
    Declarative specification for a single main device or sub-device type.
    Adding a future device type only requires a historical model + one DeviceSpec entry.
    """

    code: str
    category: DeviceCategory
    model: type[models.Model]
    is_sub_device: bool = False
    measurement_fields: tuple[str, ...] = ()
    required_fields: tuple[str, ...] = ()
    field_aliases: Mapping[str, str] = field(
        default_factory=lambda: MappingProxyType({"name": "device_id"})
    )
    thresholds: Mapping[str, tuple[float, float]] = field(
        default_factory=lambda: MappingProxyType({})
    )
    resolutions: Mapping[str, float | int] = field(
        default_factory=lambda: MappingProxyType({})
    )
    min_gap_map: Mapping[DataStatus, timedelta] = field(
        default_factory=lambda: MappingProxyType(DEFAULT_MIN_GAP_MAP)
    )
    supports_interpolation: bool = True
    interpolation_interval: timedelta = timedelta(minutes=3)
    interpolation_max_gap: timedelta = timedelta(hours=4)
    cagg_views: tuple[tuple[str, timedelta], ...] = ()
    apply_batch_calibration: bool = False

    def __post_init__(self):
        missing_required = set(self.required_fields) - set(self.measurement_fields)
        if missing_required:
            raise ValueError(
                f"DeviceSpec '{self.code}' has required_fields not in measurement_fields: "
                f"{sorted(missing_required)}"
            )
        for param, step in self.resolutions.items():
            if (
                isinstance(step, bool)
                or not isinstance(step, (int, float))
                or not math.isfinite(step)
                or step <= 0
            ):
                raise ValueError(
                    f"DeviceSpec '{self.code}' has invalid resolution for '{param}': {step!r}"
                )


_OSPLC1_FIELDS = (
    "rh",
    "laf",
    "las",
    "lcf",
    "lcs",
    "lzf",
    "lzs",
    "power",
    "temp_inside",
    "temp_outside",
    "fleq_8h",
    "laf_max",
    "laf_min",
    "las_max",
    "las_min",
    "laeq_t",
    "la_peak",
    "lcf_max",
    "lcf_min",
    "lcs_max",
    "lcs_min",
    "lceq_t",
    "lc_peak",
    "lzf_max",
    "lzf_min",
    "lzeq_t",
    "lz_peak",
    "lzs_min",
    "lzs_max",
    "rleq_8h",
    "current",
    "fleq_24h",
    "rleq_24h",
    "voltage",
    "daily_idx",
    "night_idx",
    "online_idx",
    "pressure",
)


DEVICE_REGISTRY: dict[str, DeviceSpec] = {
    DeviceType.SAPA.value: DeviceSpec(
        code=DeviceType.SAPA.value,
        category=DeviceCategory.AIR,
        model=SAPA,
        measurement_fields=(
            "pm10",
            "pm25",
            "so2",
            "no2",
            "o3",
            "co",
            "temperature",
            "humidity",
            "flow",
        ),
        required_fields=(
            "pm10",
            "pm25",
            "so2",
            "no2",
            "o3",
            "co",
            "temperature",
            "humidity",
        ),
        field_aliases=MappingProxyType({"name": "device_id"}),
        thresholds=MappingProxyType(AIR_THRESHOLD),
        resolutions=MappingProxyType(AIR_RESOLUTION),
        cagg_views=(
            ("hourly_sapa", timedelta(hours=1)),
            ("hourly_sapa_temp", timedelta(hours=1)),
            ("daily_sapa_temp", timedelta(days=1)),
        ),
    ),
    DeviceType.OSPM.value: DeviceSpec(
        code=DeviceType.OSPM.value,
        category=DeviceCategory.AIR,
        model=OSPM,
        measurement_fields=("pm10", "pm25", "temperature", "humidity", "flow"),
        required_fields=("pm10", "pm25", "temperature", "humidity"),
        field_aliases=MappingProxyType({"name": "device_id"}),
        thresholds=MappingProxyType(AIR_THRESHOLD),
        resolutions=MappingProxyType(AIR_RESOLUTION),
        cagg_views=(
            ("hourly_ospm", timedelta(hours=1)),
            ("daily_ospm", timedelta(days=1)),
            ("hourly_ospm_temp", timedelta(hours=1)),
            ("daily_ospm_temp", timedelta(days=1)),
        ),
    ),
    DeviceType.ESPS.value: DeviceSpec(
        code=DeviceType.ESPS.value,
        category=DeviceCategory.AIR,
        model=ESPS,
        measurement_fields=("pm10", "pm25", "temperature", "humidity", "flow"),
        required_fields=("pm10", "pm25", "temperature", "humidity"),
        field_aliases=MappingProxyType({"name": "device_id"}),
        thresholds=MappingProxyType(AIR_THRESHOLD),
        resolutions=MappingProxyType(AIR_RESOLUTION),
        cagg_views=(
            ("hourly_esps", timedelta(hours=1)),
            ("daily_esps", timedelta(days=1)),
            ("hourly_esps_temp", timedelta(hours=1)),
            ("daily_esps_temp", timedelta(days=1)),
        ),
    ),
    DeviceType.SATA.value: DeviceSpec(
        code=DeviceType.SATA.value,
        category=DeviceCategory.AIR,
        model=SATA,
        measurement_fields=(
            "pm10",
            "pm25",
            "so2",
            "no2",
            "o3",
            "co",
            "temperature",
            "humidity",
            "pressure",
            "wind_speed",
            "wind_direction",
            "spl",
            "tvoc",
            "flow",
        ),
        required_fields=(
            "pm10",
            "pm25",
            "so2",
            "no2",
            "o3",
            "co",
            "temperature",
            "humidity",
        ),
        field_aliases=MappingProxyType(
            {
                "name": "device_id",
                "T": "temperature",
                "H": "humidity",
                "P": "pressure",
                "B": "tvoc",
                "D": "wind_direction",
                "V": "wind_speed",
            }
        ),
        thresholds=MappingProxyType(AIR_THRESHOLD),
        resolutions=MappingProxyType(AIR_RESOLUTION),
        cagg_views=(
            ("hourly_sata", timedelta(hours=1)),
            ("hourly_sata_temp", timedelta(hours=1)),
            ("daily_sata_temp", timedelta(days=1)),
        ),
    ),
    DeviceType.SATA2.value: DeviceSpec(
        code=DeviceType.SATA2.value,
        category=DeviceCategory.WEATHER,
        model=SATA2,
        measurement_fields=(
            "temperature",
            "humidity",
            "solar_radiation",
            "rain",
            "snow",
            "evaporation",
            "wind_speed",
            "wind_direction",
            "soil_temperature",
            "soil_moisture",
        ),
        required_fields=(),
        field_aliases=MappingProxyType({"name": "device_id"}),
        thresholds=MappingProxyType(WEATHER_THRESHOLD),
        resolutions=MappingProxyType(WEATHER_RESOLUTION),
        supports_interpolation=False,
    ),
    DeviceType.OSPL.value: DeviceSpec(
        code=DeviceType.OSPL.value,
        category=DeviceCategory.SOUND,
        model=OSPL,
        measurement_fields=(
            "leq",
            "spl",
            "spl_min",
            "spl_max",
            "pressure",
            "temperature",
            "humidity",
        ),
        required_fields=(),
        field_aliases=MappingProxyType(
            {
                "name": "device_id",
                "pm10": "leq",
                "no2": "pressure",
                "temp": "temperature",
                "hum": "humidity",
                "min": "spl_min",
                "max": "spl_max",
            }
        ),
        thresholds=MappingProxyType(SOUND_THRESHOLD),
        resolutions=MappingProxyType(SOUND_RESOLUTION),
        cagg_views=(
            ("thirty_min_ospl", timedelta(minutes=30)),
            ("hourly_ospl", timedelta(hours=1)),
            ("nighttime_leq_cagg", timedelta(days=1)),
            ("daytime_leq_cagg", timedelta(days=1)),
        ),
    ),
    DeviceType.OSPLC1.value: DeviceSpec(
        code=DeviceType.OSPLC1.value,
        category=DeviceCategory.SOUND,
        model=OSPLC1,
        measurement_fields=_OSPLC1_FIELDS,
        required_fields=(),
        field_aliases=MappingProxyType({"name": "device_id"}),
        thresholds=MappingProxyType(OSPLC1_THRESHOLD),
        resolutions=MappingProxyType(OSPLC1_RESOLUTION),
        supports_interpolation=False,
    ),
    DeviceType.OPSGA.value: DeviceSpec(
        code=DeviceType.OPSGA.value,
        category=DeviceCategory.STACK,
        model=OPSGA,
        measurement_fields=(
            "co",
            "no",
            "no2",
            "so2",
            "flow",
            "o2",
            "h2s",
            "dust",
            "temperature",
            "pressure",
        ),
        required_fields=(),
        field_aliases=MappingProxyType({"name": "device_id", "amb": "pressure"}),
        thresholds=MappingProxyType(STACK_THRESHOLD),
        resolutions=MappingProxyType(STACK_RESOLUTION),
        supports_interpolation=False,
    ),
    DeviceType.PHMETER.value: DeviceSpec(
        code=DeviceType.PHMETER.value,
        category=DeviceCategory.WATER,
        model=PHmeter,
        measurement_fields=(
            "ph",
            "ph_min",
            "ph_max",
            "ph_avg",
            "temperature",
            "temperature_avg",
            "temperature_min",
            "temperature_max",
        ),
        required_fields=(),
        field_aliases=MappingProxyType({"name": "device_id"}),
        thresholds=MappingProxyType(PHMETER_THRESHOLD),
        resolutions=MappingProxyType(PHMETER_RESOLUTION),
        supports_interpolation=False,
    ),
    SubDeviceType.KIT.value: DeviceSpec(
        code=SubDeviceType.KIT.value,
        category=DeviceCategory.AIR,
        model=Kit,
        is_sub_device=True,
        measurement_fields=("spl", "voc", "pressure"),
        required_fields=(),
        field_aliases=MappingProxyType(
            {
                "name": "device_id",
                "press": "pressure",
                "dvc": "device",
            }
        ),
        thresholds=MappingProxyType(KIT_THRESHOLD),
        resolutions=MappingProxyType(KIT_RESOLUTION),
    ),
    SubDeviceType.MULTI_GAS.value: DeviceSpec(
        code=SubDeviceType.MULTI_GAS.value,
        category=DeviceCategory.AIR,
        model=MultiGas,
        is_sub_device=True,
        measurement_fields=("nh3", "voc"),
        required_fields=(),
        field_aliases=MappingProxyType({"name": "device_id"}),
        thresholds=MappingProxyType(MULTIGAS_THRESHOLD),
        resolutions=MappingProxyType(MULTIGAS_RESOLUTION),
    ),
}

# Friendly aliases (e.g. legacy model names "Kit" / "MultiGas" -> canonical registry keys)
_CODE_ALIASES = {
    "KIT": SubDeviceType.KIT.value,
    "Kit": SubDeviceType.KIT.value,
    "KITHAVA": SubDeviceType.KIT.value,
    "MULTI_GAS": SubDeviceType.MULTI_GAS.value,
    "MultiGas": SubDeviceType.MULTI_GAS.value,
    "PHmeter": DeviceType.PHMETER.value,
    "PHMETER": DeviceType.PHMETER.value,
}


def get_device_spec(device_code: str) -> DeviceSpec:
    canonical = _CODE_ALIASES.get(device_code, device_code)
    spec = DEVICE_REGISTRY.get(canonical)
    if spec is None:
        raise KeyError(f"Unknown device code: '{device_code}'")
    return spec
