from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from .AQICalculator import AQICalculator


class AQISerializer(serializers.Serializer):
    """
    DRF serializer mixin that computes EPA pollutant sub-indices, overall ``aqi``,
    and ``main_pollutant`` from dicts or model instances (supporting both paired
    EPA fields ``so2_1h``/``so2_24h``, ``o3_8h``/``o3_1h`` and single-field rows).
    """

    AQI_LABELS = (
        ("pm10", "PM10"),
        ("pm25", "PM2.5"),
        ("so2", "SO2"),
        ("no2", "NO2"),
        ("o3", "O3"),
        ("co", "CO"),
    )

    def _aqi_standard(self):
        return self.context.get("aqi_standard") if hasattr(self, "context") else None

    def _aqi_data(self, obj):
        return AQICalculator.calculate_all(obj, standard=self._aqi_standard())

    def to_representation(self, instance):
        data = super().to_representation(instance)
        aqi_result = self._aqi_data(instance)
        if aqi_result:
            data.update(aqi_result)
        else:
            data["aqi"] = None
            data["main_pollutant"] = None
        return data


class AQISerializer1(AQISerializer):
    """
    Variant of ``AQISerializer`` that also declares read-only ``*_aqi``, ``aqi``,
    and ``main_pollutant`` fields with localized labels (used by Excel/public APIs).
    """

    def get_fields(self):
        fields = super().get_fields()
        for key, name in self.AQI_LABELS:
            fields[f"{key}_aqi"] = serializers.IntegerField(
                read_only=True,
                required=False,
                label=_("%(name)s AQI") % {"name": name},
            )
        fields["aqi"] = serializers.IntegerField(
            read_only=True, required=False, label=_("AQI")
        )
        fields["main_pollutant"] = serializers.CharField(
            read_only=True, required=False, label=_("Main Pollutant")
        )
        return fields

    def to_representation(self, instance):
        data = super(AQISerializer, self).to_representation(instance)
        data.update(self._aqi_data(instance))
        return data
