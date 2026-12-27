from datetime import timedelta

from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from para_backend.apps.custom.serializers.fields import (
    RoundedFloatField,
    to_persian_string,
)
from .base import (
    AirConcentrationSerializer,
    AirDataSerializer,
    KitDataSerializer,
    MultiGasDataSerializer,
    OSPLC1DataSerializer,
    SoundDataSerializer,
    StackDataSerializer,
    WaterDataSerializer,
    WeatherDataSerializer,
)


class _PersianBucketMixin(serializers.Serializer):
    persian_datetime = serializers.SerializerMethodField(label=_("Persian Date"))

    @cached_property
    def _tz(self):
        return timezone.get_current_timezone()

    def _bucket(self, obj):
        view = self.context.get("view")
        time_add = getattr(view, "time_add", timedelta())
        return obj["bucket"] + time_add

    def get_persian_datetime(self, obj):
        return to_persian_string(self._bucket(obj), self._tz)


class PublicAirConcentrationExcelSerializer(
    _PersianBucketMixin, AirConcentrationSerializer
):
    """Excel serializer with concentrations only (used for Air 3-minute & 1-hour exports)."""


class PublicSATAConcentrationExcelSerializer(PublicAirConcentrationExcelSerializer):
    """Excel serializer for SATA 3-minute & 1-hour exports (includes weather/sound/TVOC fields)."""

    pressure = RoundedFloatField(required=False, allow_null=True, label=_("Pressure"))
    wind_speed = RoundedFloatField(required=False, allow_null=True, label=_("Wind Speed"))
    wind_direction = RoundedFloatField(
        required=False, allow_null=True, label=_("Wind Direction")
    )
    spl = RoundedFloatField(required=False, allow_null=True, label=_("SPL"))
    tvoc = RoundedFloatField(required=False, allow_null=True, label=_("TVOC"))
    flow = RoundedFloatField(required=False, allow_null=True, label=_("Flow"))


class PublicAirExcelSerializer(_PersianBucketMixin, AirDataSerializer):
    """Excel serializer with concentrations + EPA AQI (Daily, NowCast 12h, Rolling 24h)."""


class PublicSoundExcelSerializer(_PersianBucketMixin, SoundDataSerializer):
    """Excel serializer for OSPL sound exports (3m, 30m, 1h, daytime, nighttime, daily)."""


class PublicOSPLC1ExcelSerializer(_PersianBucketMixin, OSPLC1DataSerializer):
    """Excel serializer for OSPLC1 exports."""


class PublicStackExcelSerializer(_PersianBucketMixin, StackDataSerializer):
    """Excel serializer for OPSGA stack exports."""


class PublicWeatherExcelSerializer(_PersianBucketMixin, WeatherDataSerializer):
    """Excel serializer for SATA2 weather exports."""


class PublicWaterExcelSerializer(_PersianBucketMixin, WaterDataSerializer):
    """Excel serializer for PHmeter water exports."""


class PublicKitExcelSerializer(_PersianBucketMixin, KitDataSerializer):
    """Excel serializer for KIT sub-device exports."""


class PublicMultiGasExcelSerializer(_PersianBucketMixin, MultiGasDataSerializer):
    """Excel serializer for MULTI_GAS sub-device exports."""


# Backward-compatible alias
PublicAirSerializer = PublicAirExcelSerializer
