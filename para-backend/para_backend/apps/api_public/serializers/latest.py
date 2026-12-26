from rest_framework import serializers

from para_backend.apps.device.models import LatestData
from .base import (
    DeviceSerializer,
    format_latest_persian_datetime,
    serialize_latest_air_data,
    serialize_latest_data,
)


class LatestBaseSerializer(serializers.ModelSerializer):
    device = DeviceSerializer()
    created_datetime = serializers.SerializerMethodField()
    data = serializers.SerializerMethodField()
    sub_device_type = serializers.SerializerMethodField()

    class Meta:
        model = LatestData
        fields = [
            "data",
            "device",
            "sub_device_type",
            "granularity",
            "created_datetime",
            "status",
        ]

    def get_created_datetime(self, obj):
        return format_latest_persian_datetime(obj)

    def get_sub_device_type(self, obj):
        if obj.sub_device_id and obj.sub_device is not None:
            return obj.sub_device.device_type
        return None

    def get_data(self, obj):
        return serialize_latest_data(obj, context=self.context)


class AirLatestSerializer(LatestBaseSerializer):
    def get_data(self, obj):
        if obj.sub_device_id:
            return serialize_latest_data(obj, context=self.context)
        return serialize_latest_air_data(obj, context=self.context)


class SoundLatestSerializer(LatestBaseSerializer):
    pass


class StackLatestSerializer(LatestBaseSerializer):
    pass


class WeatherLatestSerializer(LatestBaseSerializer):
    pass


class WaterLatestSerializer(LatestBaseSerializer):
    pass
