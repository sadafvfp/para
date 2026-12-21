from rest_framework import serializers

from para_backend.apps.device.models import LatestData
from para_backend.apps.custom.serializers.fields import PersianDateTimeField

from .base import DeviceSerializer, serialize_latest_air_data


class LatestBaseSerializer(serializers.ModelSerializer):
    device = DeviceSerializer()
    created_datetime = PersianDateTimeField()

    class Meta:
        model = LatestData
        fields = ["data", "device", "created_datetime", "status"]


class AirLatestSerializer(LatestBaseSerializer):
    data = serializers.SerializerMethodField()

    def get_data(self, obj):
        return serialize_latest_air_data(obj, context=self.context)
