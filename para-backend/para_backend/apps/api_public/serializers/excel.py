from datetime import timedelta
from rest_framework import serializers
from django.utils.translation import gettext_lazy as _
from django.utils.functional import cached_property
from django.utils import timezone
from para_backend.apps.custom.serializers.fields import to_persian_string

from .base import AirConcentrationSerializer, AirDataSerializer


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
    """Excel serializer with concentrations only (used for 3-minute & 1-hour exports)."""


class PublicAirExcelSerializer(_PersianBucketMixin, AirDataSerializer):
    """Excel serializer with concentrations + EPA AQI (Daily, NowCast 12h, Rolling 24h)."""


# Backward-compatible alias
PublicAirSerializer = PublicAirExcelSerializer
