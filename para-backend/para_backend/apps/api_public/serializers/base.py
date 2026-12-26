from datetime import timedelta

from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from para_backend.apps.aqi.serializers import AQISerializer1
from para_backend.apps.custom.serializers.fields import (
    RoundedFloatField,
    to_persian_string,
)
from para_backend.apps.device.models import (
    Device,
    DeviceCategory,
    DeviceType,
    Granularity,
    SubDeviceType,
)

AQI_GRANULARITIES = frozenset(
    {
        Granularity.DAILY,
        Granularity.TWELVE_HOURS,
        Granularity.TWENTY_FOUR_HOURS,
    }
)


def get_latest_display_shift(granularity: int, category: str | None = None) -> timedelta:
    """
    Display-time offset applied to ``LatestData.created_datetime`` so map, table,
    and single-station pages match the end-of-bucket convention used by history views:

    - Hourly / NowCast 12h / Rolling 24h: ``+1 hour`` (e.g. 10:00 bucket -> 11:00)
    - Sound 30-minute: ``+30 minutes`` (e.g. 10:00 bucket -> 10:30)
    - Air Daily (10:00 yesterday -> 10:00 today): ``+1 day + 1 hour`` (-> today 11:00)
    - Sound Daily/Daytime/Nighttime, Daily Temp, Online 3m: ``0`` (already labeled)
    """
    if granularity in (
        Granularity.HOURLY,
        Granularity.TWELVE_HOURS,
        Granularity.TWENTY_FOUR_HOURS,
    ):
        return timedelta(hours=1)
    if granularity == Granularity.THIRTY_MINUTE:
        return timedelta(minutes=30)
    if granularity == Granularity.DAILY and category == DeviceCategory.AIR:
        return timedelta(days=1, hours=1)
    return timedelta()


def get_latest_display_datetime(obj):
    dt = getattr(obj, "created_datetime", None)
    if dt is None:
        return None
    category = None
    if getattr(obj, "sub_device_id", None) and getattr(obj, "sub_device", None):
        category = obj.sub_device.category
    elif getattr(obj, "device_id", None) and getattr(obj, "device", None):
        category = obj.device.category
    return dt + get_latest_display_shift(obj.granularity, category)


def format_latest_persian_datetime(obj) -> str | None:
    dt = get_latest_display_datetime(obj)
    if dt is None:
        return None
    tz = timezone.get_current_timezone()
    return to_persian_string(dt, tz)


class TemperatureSerializer(serializers.Serializer):
    temperature = RoundedFloatField(required=False, allow_null=True, label=_("Temperature"))
    temperature_min = RoundedFloatField(required=False, allow_null=True, label=_("Temperature Min"))
    temperature_max = RoundedFloatField(required=False, allow_null=True, label=_("Temperature Max"))
    humidity = RoundedFloatField(required=False, allow_null=True, label=_("Humidity"))


class AirConcentrationSerializer(TemperatureSerializer):
    """Air pollutant concentrations only (no AQI) — used for 3-minute & 1-hour data."""

    pm10 = RoundedFloatField(required=False, allow_null=True, label=_("PM10"))
    pm10_min = RoundedFloatField(required=False, allow_null=True, label=_("PM10 Min"))
    pm10_max = RoundedFloatField(required=False, allow_null=True, label=_("PM10 Max"))
    pm25 = RoundedFloatField(required=False, allow_null=True, label=_("PM2.5"))
    pm25_min = RoundedFloatField(required=False, allow_null=True, label=_("PM2.5 Min"))
    pm25_max = RoundedFloatField(required=False, allow_null=True, label=_("PM2.5 Max"))
    so2 = RoundedFloatField(required=False, allow_null=True, label=_("SO2"))
    so2_min = RoundedFloatField(required=False, allow_null=True, label=_("SO2 Min"))
    so2_max = RoundedFloatField(required=False, allow_null=True, label=_("SO2 Max"))
    so2_1h = RoundedFloatField(required=False, allow_null=True, label=_("SO2 (1h)"))
    so2_24h = RoundedFloatField(required=False, allow_null=True, label=_("SO2 (24h)"))
    no2 = RoundedFloatField(required=False, allow_null=True, label=_("NO2"))
    no2_min = RoundedFloatField(required=False, allow_null=True, label=_("NO2 Min"))
    no2_max = RoundedFloatField(required=False, allow_null=True, label=_("NO2 Max"))
    o3 = RoundedFloatField(required=False, allow_null=True, label=_("O3"))
    o3_min = RoundedFloatField(required=False, allow_null=True, label=_("O3 Min"))
    o3_max = RoundedFloatField(required=False, allow_null=True, label=_("O3 Max"))
    o3_8h = RoundedFloatField(required=False, allow_null=True, label=_("O3 (8h)"))
    o3_1h = RoundedFloatField(required=False, allow_null=True, label=_("O3 (1h)"))
    co = RoundedFloatField(required=False, allow_null=True, label=_("CO"))
    co_min = RoundedFloatField(required=False, allow_null=True, label=_("CO Min"))
    co_max = RoundedFloatField(required=False, allow_null=True, label=_("CO Max"))


class AirDataSerializer(AQISerializer1, AirConcentrationSerializer):
    """Air concentrations + EPA AQI — strictly for Daily, NowCast (12h), and Rolling 24h."""


class SoundDataSerializer(TemperatureSerializer):
    leq = RoundedFloatField(required=False, allow_null=True, label=_("LEQ"))
    leq_min = RoundedFloatField(required=False, allow_null=True, label=_("LEQ Min"))
    leq_max = RoundedFloatField(required=False, allow_null=True, label=_("LEQ Max"))
    daytime_leq = RoundedFloatField(required=False, allow_null=True, label=_("Daytime LEQ"))
    nighttime_leq = RoundedFloatField(required=False, allow_null=True, label=_("Nighttime LEQ"))
    spl = RoundedFloatField(required=False, allow_null=True, label=_("SPL"))
    spl_min = RoundedFloatField(required=False, allow_null=True, label=_("SPL Min"))
    spl_max = RoundedFloatField(required=False, allow_null=True, label=_("SPL Max"))
    pressure = RoundedFloatField(required=False, allow_null=True, label=_("Pressure"))


class OSPLC1DataSerializer(serializers.Serializer):
    rh = RoundedFloatField(required=False, allow_null=True, label=_("Relative Humidity"))
    laf = RoundedFloatField(required=False, allow_null=True, label=_("LAF"))
    las = RoundedFloatField(required=False, allow_null=True, label=_("LAS"))
    lcf = RoundedFloatField(required=False, allow_null=True, label=_("LCF"))
    lcs = RoundedFloatField(required=False, allow_null=True, label=_("LCS"))
    lzf = RoundedFloatField(required=False, allow_null=True, label=_("LZF"))
    lzs = RoundedFloatField(required=False, allow_null=True, label=_("LZS"))
    power = RoundedFloatField(required=False, allow_null=True, label=_("Power"))
    temp_inside = RoundedFloatField(required=False, allow_null=True, label=_("Inside Temperature"))
    temp_outside = RoundedFloatField(required=False, allow_null=True, label=_("Outside Temperature"))
    fleq_8h = RoundedFloatField(required=False, allow_null=True, label=_("FLEQ 8h"))
    laf_max = RoundedFloatField(required=False, allow_null=True, label=_("LAF Max"))
    laf_min = RoundedFloatField(required=False, allow_null=True, label=_("LAF Min"))
    las_max = RoundedFloatField(required=False, allow_null=True, label=_("LAS Max"))
    las_min = RoundedFloatField(required=False, allow_null=True, label=_("LAS Min"))
    laeq_t = RoundedFloatField(required=False, allow_null=True, label=_("LAEQ t"))
    la_peak = RoundedFloatField(required=False, allow_null=True, label=_("LA Peak"))
    lcf_max = RoundedFloatField(required=False, allow_null=True, label=_("LCF Max"))
    lcf_min = RoundedFloatField(required=False, allow_null=True, label=_("LCF Min"))
    lcs_max = RoundedFloatField(required=False, allow_null=True, label=_("LCS Max"))
    lcs_min = RoundedFloatField(required=False, allow_null=True, label=_("LCS Min"))
    lceq_t = RoundedFloatField(required=False, allow_null=True, label=_("LCEQ t"))
    lc_peak = RoundedFloatField(required=False, allow_null=True, label=_("LC Peak"))
    lzf_max = RoundedFloatField(required=False, allow_null=True, label=_("LZF Max"))
    lzf_min = RoundedFloatField(required=False, allow_null=True, label=_("LZF Min"))
    lzeq_t = RoundedFloatField(required=False, allow_null=True, label=_("LZEQ t"))
    lz_peak = RoundedFloatField(required=False, allow_null=True, label=_("LZ Peak"))
    lzs_min = RoundedFloatField(required=False, allow_null=True, label=_("LZS Min"))
    lzs_max = RoundedFloatField(required=False, allow_null=True, label=_("LZS Max"))
    rleq_8h = RoundedFloatField(required=False, allow_null=True, label=_("RLEQ 8h"))
    current = RoundedFloatField(required=False, allow_null=True, label=_("Current"))
    fleq_24h = RoundedFloatField(required=False, allow_null=True, label=_("FLEQ 24h"))
    rleq_24h = RoundedFloatField(required=False, allow_null=True, label=_("RLEQ 24h"))
    voltage = RoundedFloatField(required=False, allow_null=True, label=_("Voltage"))
    daily_idx = RoundedFloatField(required=False, allow_null=True, label=_("Daily Index"))
    night_idx = RoundedFloatField(required=False, allow_null=True, label=_("Night Index"))
    online_idx = RoundedFloatField(required=False, allow_null=True, label=_("Online Index"))
    pressure = RoundedFloatField(required=False, allow_null=True, label=_("Pressure"))


class StackDataSerializer(serializers.Serializer):
    co = RoundedFloatField(required=False, allow_null=True, label=_("CO"))
    no = RoundedFloatField(required=False, allow_null=True, label=_("NO"))
    no2 = RoundedFloatField(required=False, allow_null=True, label=_("NO2"))
    so2 = RoundedFloatField(required=False, allow_null=True, label=_("SO2"))
    flow = RoundedFloatField(required=False, allow_null=True, label=_("Flow"))
    o2 = RoundedFloatField(required=False, allow_null=True, label=_("O2"))
    h2s = RoundedFloatField(required=False, allow_null=True, label=_("H2S"))
    dust = RoundedFloatField(required=False, allow_null=True, label=_("Dust"))
    temperature = RoundedFloatField(required=False, allow_null=True, label=_("Temperature"))
    pressure = RoundedFloatField(required=False, allow_null=True, label=_("Ambient Pressure"))


class WeatherDataSerializer(TemperatureSerializer):
    solar_radiation = RoundedFloatField(required=False, allow_null=True, label=_("Solar Radiation"))
    rain = RoundedFloatField(required=False, allow_null=True, label=_("Rain"))
    snow = RoundedFloatField(required=False, allow_null=True, label=_("Snow"))
    evaporation = RoundedFloatField(required=False, allow_null=True, label=_("Evaporation"))
    wind_speed = RoundedFloatField(required=False, allow_null=True, label=_("Wind Speed"))
    wind_direction = RoundedFloatField(required=False, allow_null=True, label=_("Wind Direction"))
    soil_temperature = RoundedFloatField(required=False, allow_null=True, label=_("Soil Temperature"))
    soil_moisture = RoundedFloatField(required=False, allow_null=True, label=_("Soil Moisture"))


class WaterDataSerializer(serializers.Serializer):
    ph = RoundedFloatField(required=False, allow_null=True, label=_("pH"))
    ph_min = RoundedFloatField(required=False, allow_null=True, label=_("pH Min"))
    ph_max = RoundedFloatField(required=False, allow_null=True, label=_("pH Max"))
    ph_avg = RoundedFloatField(required=False, allow_null=True, label=_("pH Avg"))
    temperature = RoundedFloatField(required=False, allow_null=True, label=_("Temperature"))
    temperature_avg = RoundedFloatField(required=False, allow_null=True, label=_("Temperature Avg"))
    temperature_min = RoundedFloatField(required=False, allow_null=True, label=_("Temperature Min"))
    temperature_max = RoundedFloatField(required=False, allow_null=True, label=_("Temperature Max"))


class KitDataSerializer(serializers.Serializer):
    spl = RoundedFloatField(required=False, allow_null=True, label=_("SPL"))
    voc = RoundedFloatField(required=False, allow_null=True, label=_("VOC"))
    pressure = RoundedFloatField(required=False, allow_null=True, label=_("Pressure"))


class MultiGasDataSerializer(serializers.Serializer):
    nh3 = RoundedFloatField(required=False, allow_null=True, label=_("NH3"))
    voc = RoundedFloatField(required=False, allow_null=True, label=_("VOC"))


def serialize_latest_air_data(obj, *, context=None):
    """
    Serialize ``LatestData.data`` with EPA AQI strictly for Daily, NowCast (12h),
    and Rolling 24h granularities; return concentrations only for 3-minute, 1-hour,
    and all other granularities.
    """
    if obj.data is None:
        return None
    serializer_cls = (
        AirDataSerializer
        if obj.granularity in AQI_GRANULARITIES
        else AirConcentrationSerializer
    )
    return serializer_cls(obj.data, context=context or {}).data


def serialize_latest_data(obj, *, context=None):
    """Category- and device-type-aware serializer for ``LatestData.data``."""
    if obj.data is None:
        return None
    ctx = context or {}
    if getattr(obj, "sub_device_id", None) and getattr(obj, "sub_device", None):
        sub_type = obj.sub_device.device_type
        if sub_type == SubDeviceType.KIT:
            return KitDataSerializer(obj.data, context=ctx).data
        if sub_type == SubDeviceType.MULTI_GAS:
            return MultiGasDataSerializer(obj.data, context=ctx).data

    device = getattr(obj, "device", None)
    category = getattr(device, "category", None)
    device_type = getattr(device, "device_type", None)

    if category == DeviceCategory.AIR:
        return serialize_latest_air_data(obj, context=ctx)
    if category == DeviceCategory.SOUND:
        if device_type == DeviceType.OSPLC1:
            return OSPLC1DataSerializer(obj.data, context=ctx).data
        return SoundDataSerializer(obj.data, context=ctx).data
    if category == DeviceCategory.STACK:
        return StackDataSerializer(obj.data, context=ctx).data
    if category == DeviceCategory.WEATHER:
        return WeatherDataSerializer(obj.data, context=ctx).data
    if category == DeviceCategory.WATER:
        return WaterDataSerializer(obj.data, context=ctx).data
    return obj.data


class DeviceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Device
        fields = [
            "province",
            "city",
            "station_name",
            "latitude",
            "longitude",
            "slug",
            "category",
        ]


class AccessibleStationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Device
        fields = [
            "id",
            "device_type",
            "device_id",
            "category",
            "status",
            "province",
            "city",
            "station_name",
            "latitude",
            "longitude",
            "slug",
        ]
