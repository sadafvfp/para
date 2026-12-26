from datetime import timedelta

from django.utils import timezone
from django.utils.functional import cached_property
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from para_backend.apps.aqi.serializers import AQISerializer1
from para_backend.apps.custom.serializers.fields import to_persian_string


class QueryParamSerializer(serializers.Serializer):
    start_date = serializers.DateTimeField()
    end_date = serializers.DateTimeField()

    def validate(self, attrs):
        attrs = super().validate(attrs)
        max_range = getattr(self.context["view"], "max_date_range", None)
        start, end = attrs["start_date"], attrs["end_date"]

        if end <= start:
            raise ValidationError(
                {
                    "detail": "end date must be greater than start date",
                },
            )
        if max_range and end - start > max_range:
            raise serializers.ValidationError(
                {"detail": f"Date range cannot exceed {max_range.days} days."}
            )

        return attrs


class _BaseBucketHistorySerializer(serializers.Serializer):
    """Shared bucket-timestamp formatting for all historical & chart endpoints."""

    FLOAT_FIELDS: tuple[str, ...] = ()

    @cached_property
    def _tz(self):
        return timezone.get_current_timezone()

    def _bucket(self, obj):
        view = self.context.get("view")
        time_add = getattr(view, "time_add", timedelta())
        return obj["bucket"] + time_add

    def _iso(self, dt):
        if timezone.is_naive(dt):
            dt = timezone.make_aware(dt, self._tz)
        else:
            dt = dt.astimezone(self._tz)
        s = dt.isoformat()
        return s[:-6] + "Z" if s.endswith("+00:00") else s

    def to_representation(self, obj):
        data = {
            "persian_datetime": to_persian_string(self._bucket(obj), self._tz),
        }
        field_names = self.FLOAT_FIELDS or tuple(
            k for k in obj.keys() if k != "bucket"
        )
        for name in field_names:
            if name in obj:
                v = obj[name]
                data[name] = None if v is None else round(float(v), 2)
        return data


class PublicAirConcentrationSerializer(_BaseBucketHistorySerializer):
    """Concentrations-only history serializer (used for Air 3-minute and 1-hour views)."""

    FLOAT_FIELDS = (
        "pm10",
        "pm10_min",
        "pm10_max",
        "pm25",
        "pm25_min",
        "pm25_max",
        "so2",
        "so2_min",
        "so2_max",
        "so2_1h",
        "so2_24h",
        "no2",
        "no2_min",
        "no2_max",
        "o3",
        "o3_min",
        "o3_max",
        "o3_8h",
        "o3_1h",
        "co",
        "co_min",
        "co_max",
        "temperature",
        "temperature_min",
        "temperature_max",
        "humidity",
        "pressure",
        "wind_speed",
        "wind_direction",
        "spl",
        "tvoc",
        "flow",
    )


class PublicAirAQISerializer(AQISerializer1, PublicAirConcentrationSerializer):
    """Concentrations + EPA AQI serializer (strictly for Daily, NowCast 12h, and Rolling 24h)."""

    def to_representation(self, obj):
        data = PublicAirConcentrationSerializer.to_representation(self, obj)
        data.update(self._aqi_data(obj))
        return data


class PublicMeasurementHistorySerializer(_BaseBucketHistorySerializer):
    """
    Generic history/chart serializer for Sound (OSPL/OSPLC1), Stack (OPSGA),
    Weather (SATA2), Water (PHmeter), and Sub-devices (KIT/MULTI_GAS).
    Serializes every annotated measurement key present on the bucket dict.
    """

    FLOAT_FIELDS = ()


# Backward-compatible alias for EPA AQI history serialization
PublicAirSerializer1 = PublicAirAQISerializer
