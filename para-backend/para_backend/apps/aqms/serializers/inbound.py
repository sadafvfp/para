"""DRF serializers for the AQMS inbound stations, measurements, and comparison APIs."""

from __future__ import annotations

from rest_framework import serializers

from ..models import (
    AQMSLatestMeasurement,
    AQMSMeasurementGranularity,
    AQMSScrapeLog,
    AQMSStation,
)
from .outbound import InternalDeviceCompactSerializer


class AQMSStationSerializer(serializers.ModelSerializer):
    linked_device_detail = InternalDeviceCompactSerializer(
        source="linked_device", read_only=True
    )

    class Meta:
        model = AQMSStation
        fields = [
            "id",
            "station_name",
            "state_name",
            "station_name_en",
            "state_name_en",
            "region_name",
            "linked_device",
            "linked_device_detail",
            "is_company_owned",
            "is_active",
            "first_seen_at",
            "last_seen_at",
            "updated_at",
        ]
        read_only_fields = [
            "station_name",
            "state_name",
            "first_seen_at",
            "last_seen_at",
            "updated_at",
        ]


class AQMSLatestMeasurementSerializer(serializers.ModelSerializer):
    station = AQMSStationSerializer(read_only=True)

    class Meta:
        model = AQMSLatestMeasurement
        fields = [
            "id",
            "station",
            "granularity",
            "measured_at",
            "pm10_aqi",
            "pm25_aqi",
            "so2_aqi",
            "no2_aqi",
            "o3_aqi",
            "co_aqi",
            "aqi",
            "pollutant",
            "scraped_at",
        ]


class AQMSScrapeLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AQMSScrapeLog
        fields = [
            "id",
            "granularity",
            "created_at",
            "window_start",
            "window_end",
            "outcome",
            "hours_requested",
            "hours_succeeded",
            "stations_fetched",
            "records_upserted",
            "new_stations_created",
            "failure_stage",
            "error_category",
            "error_code",
            "exception_class",
            "http_status",
            "duration_ms",
            "sanitized_response",
            "error_message",
        ]


class TriggerScrapeSerializer(serializers.Serializer):
    start_hour = serializers.DateTimeField(required=False)
    end_hour = serializers.DateTimeField(required=False)
    lookback_hours = serializers.IntegerField(min_value=1, max_value=168, required=False)
    force = serializers.BooleanField(required=False, default=True)
    sync = serializers.BooleanField(required=False, default=False)

    def validate(self, attrs):
        start = attrs.get("start_hour")
        end = attrs.get("end_hour")
        if start and end and start > end:
            raise serializers.ValidationError(
                {"end_hour": "end_hour must be greater than or equal to start_hour."}
            )
        return attrs


class AQMSHistoryQuerySerializer(serializers.Serializer):
    station_id = serializers.IntegerField(min_value=1)
    granularity = serializers.ChoiceField(
        choices=AQMSMeasurementGranularity.choices,
        default=AQMSMeasurementGranularity.TWELVE_HOURS,
    )
    start_date = serializers.DateTimeField()
    end_date = serializers.DateTimeField()

    def validate(self, attrs):
        if attrs["start_date"] > attrs["end_date"]:
            raise serializers.ValidationError(
                {"end_date": "end_date must be greater than or equal to start_date."}
            )
        return attrs
