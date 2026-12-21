from rest_framework import serializers

from .base import serialize_latest_air_data
from para_backend.apps.device.models import LatestData
from para_backend.apps.custom.serializers.fields import PersianDateTimeField


class StationSerializer(serializers.ModelSerializer):
    data = serializers.SerializerMethodField()
    created_datetime = PersianDateTimeField()

    class Meta:
        model = LatestData
        fields = ["data", "created_datetime", "granularity"]

    def get_data(self, obj):
        return serialize_latest_air_data(obj, context=self.context)
