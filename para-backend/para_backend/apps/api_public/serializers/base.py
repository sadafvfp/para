from django.utils.translation import gettext_lazy as _
from rest_framework import serializers


from para_backend.apps.aqi.serializers import AQISerializer1
from para_backend.apps.custom.serializers.fields import RoundedFloatField
from para_backend.apps.device.models import Device


class TemperatureSerializer(serializers.Serializer):
    temperature = RoundedFloatField(required=False, label=_("Temperature"))
    temperature_min = RoundedFloatField(required=False, label=_("Temperature Min"))
    temperature_max = RoundedFloatField(required=False, label=_("Temperature Max"))
    humidity = RoundedFloatField(required=False, label=_("Humidity"))


class AirDataSerializer(AQISerializer1, TemperatureSerializer):
    pm10 = RoundedFloatField(required=False, label=_("PM10"))
    pm10_min = RoundedFloatField(required=False, label=_("PM10 Min"))
    pm10_max = RoundedFloatField(required=False, label=_("PM10 Max"))
    pm25 = RoundedFloatField(required=False, label=_("PM2.5"))
    pm25_min = RoundedFloatField(required=False, label=_("PM2.5 Min"))
    pm25_max = RoundedFloatField(required=False, label=_("PM2.5 Max"))
    so2 = RoundedFloatField(required=False, label=_("SO2"))
    so2_min = RoundedFloatField(required=False, label=_("SO2 Min"))
    so2_max = RoundedFloatField(required=False, label=_("SO2 Max"))
    no2 = RoundedFloatField(required=False, label=_("NO2"))
    no2_min = RoundedFloatField(required=False, label=_("NO2 Min"))
    no2_max = RoundedFloatField(required=False, label=_("NO2 Max"))
    o3 = RoundedFloatField(required=False, label=_("O3"))
    o3_min = RoundedFloatField(required=False, label=_("O3 Min"))
    o3_max = RoundedFloatField(required=False, label=_("O3 Max"))
    co = RoundedFloatField(required=False, label=_("CO"))
    co_min = RoundedFloatField(required=False, label=_("CO Min"))
    co_max = RoundedFloatField(required=False, label=_("CO Max"))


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
