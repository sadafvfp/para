from rest_framework import serializers

from para_backend.apps.device.models import LatestData
from .base import (
    format_latest_persian_datetime,
    serialize_latest_data,
)


class StationSerializer(serializers.ModelSerializer):
    data = serializers.SerializerMethodField()
    created_datetime = serializers.SerializerMethodField()
    granularity_label = serializers.CharField(
        source="get_granularity_display", read_only=True
    )

    class Meta:
        model = LatestData
        fields = ["granularity", "granularity_label", "created_datetime", "data"]

    def get_created_datetime(self, obj):
        return format_latest_persian_datetime(obj)

    def get_data(self, obj):
        return serialize_latest_data(obj, context=self.context)
