from rest_framework import serializers

from .base import AirDataSerializer
from para_backend.apps.device.models import LatestData
from para_backend.apps.custom.serializers.fields import PersianDateTimeField


class StationSerializer(serializers.ModelSerializer):
    data = AirDataSerializer()
    created_datetime = PersianDateTimeField()

    class Meta:
        model = LatestData
        fields = ["data", "created_datetime", "granularity"]
