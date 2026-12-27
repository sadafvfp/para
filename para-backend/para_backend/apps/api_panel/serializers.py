"""DRF serializers for the superuser management Panel API (devices, alerts, latest data, ops)."""

from __future__ import annotations

from datetime import timedelta
import re

from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from para_backend.apps.custom.serializers.fields import PersianDateTimeField
from para_backend.apps.device.validators import validate_calibration_factors
from para_backend.apps.device.models import (
    Device,
    DeviceType,
    LatestData,
    MunicipalityAlertConfig,
    MunicipalityAlertState,
    OfflineAlertConfig,
    OfflineDevice,
    SubDevice,
)
from para_backend.apps.device.offline_monitoring import OfflineDeviceService

_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _reject_html(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if _HTML_TAG_RE.search(cleaned):
        raise serializers.ValidationError(_("HTML tags are not allowed."))
    return cleaned


def _raise_django_validation(exc: DjangoValidationError):
    if getattr(exc, "message_dict", None):
        raise serializers.ValidationError(exc.message_dict)
    raise serializers.ValidationError(list(exc.messages))


class PanelSubDeviceCompactSerializer(serializers.ModelSerializer):
    class Meta:
        model = SubDevice
        fields = [
            "id",
            "device_type",
            "category",
            "status",
            "interpolate",
            "forwards_to_municipality",
            "calibration_factors",
        ]


class PanelDeviceSerializer(serializers.ModelSerializer):
    created_at_persian = PersianDateTimeField(
        source="created_at", interval=timedelta(minutes=1), read_only=True
    )
    updated_at_persian = PersianDateTimeField(
        source="updated_at", interval=timedelta(minutes=1), read_only=True
    )
    sub_devices = PanelSubDeviceCompactSerializer(many=True, read_only=True)

    class Meta:
        model = Device
        fields = [
            "id",
            "device_type",
            "category",
            "device_id",
            "slug",
            "station_name",
            "province",
            "city",
            "latitude",
            "longitude",
            "is_opm",
            "status",
            "interpolate",
            "forwards_to_municipality",
            "calibration_factors",
            "sub_devices",
            "created_at",
            "created_at_persian",
            "updated_at",
            "updated_at_persian",
        ]
        read_only_fields = [
            "id",
            "category",
            "slug",
            "sub_devices",
            "created_at",
            "created_at_persian",
            "updated_at",
            "updated_at_persian",
        ]

    def validate_station_name(self, value):
        return _reject_html(value)

    def validate_province(self, value):
        return _reject_html(value)

    def validate_city(self, value):
        return _reject_html(value)

    def validate_calibration_factors(self, value):
        if value is not None:
            try:
                validate_calibration_factors(value)
            except DjangoValidationError as exc:
                _raise_django_validation(exc)
        return value

    def create(self, validated_data):
        instance = Device(**validated_data)
        try:
            instance.full_clean()
            instance.save()
        except DjangoValidationError as exc:
            _raise_django_validation(exc)
        return instance

    def update(self, instance: Device, validated_data):
        for attr, val in validated_data.items():
            setattr(instance, attr, val)
        try:
            instance.full_clean()
            instance.save()
        except DjangoValidationError as exc:
            _raise_django_validation(exc)
        return instance


class PanelSubDeviceSerializer(serializers.ModelSerializer):
    parent_device_type = serializers.CharField(source="parent.device_type", read_only=True)
    parent_device_id = serializers.IntegerField(source="parent.device_id", read_only=True)
    parent_station_name = serializers.CharField(
        source="parent.station_name", read_only=True
    )
    parent_slug = serializers.CharField(source="parent.slug", read_only=True)

    class Meta:
        model = SubDevice
        fields = [
            "id",
            "device_type",
            "category",
            "parent",
            "parent_device_type",
            "parent_device_id",
            "parent_station_name",
            "parent_slug",
            "status",
            "interpolate",
            "forwards_to_municipality",
            "calibration_factors",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "category",
            "parent_device_type",
            "parent_device_id",
            "parent_station_name",
            "parent_slug",
            "created_at",
            "updated_at",
        ]

    def validate_calibration_factors(self, value):
        if value is not None:
            try:
                validate_calibration_factors(value)
            except DjangoValidationError as exc:
                _raise_django_validation(exc)
        return value

    def create(self, validated_data):
        instance = SubDevice(**validated_data)
        try:
            instance.full_clean()
            instance.save()
        except DjangoValidationError as exc:
            _raise_django_validation(exc)
        return instance

    def update(self, instance: SubDevice, validated_data):
        for attr, val in validated_data.items():
            setattr(instance, attr, val)
        try:
            instance.full_clean()
            instance.save()
        except DjangoValidationError as exc:
            _raise_django_validation(exc)
        return instance


class PanelOfflineAlertConfigSerializer(serializers.ModelSerializer):
    recipient_list = serializers.ListField(
        source="get_recipient_list", read_only=True
    )

    class Meta:
        model = OfflineAlertConfig
        fields = [
            "offline_threshold_minutes",
            "email_notifications_enabled",
            "notify_on_recovery",
            "recipients",
            "recipient_list",
            "reminder_interval_hours",
            "monitor_test_devices",
            "updated_at",
        ]
        read_only_fields = ["recipient_list", "updated_at"]


class PanelOfflineDeviceSerializer(serializers.ModelSerializer):
    """Read/update serializer for ``OfflineDevice`` matching ``OfflineDeviceService`` schema."""

    class Meta:
        model = OfflineDevice
        fields = [
            "id",
            "start_date",
            "end_date",
            "device",
            "sub_device",
            "notified_admin",
            "notified_at",
            "recovery_notified",
            "num_sms",
            "detected_via",
            "acknowledged_at",
            "acknowledged_by",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "device",
            "sub_device",
            "notified_admin",
            "notified_at",
            "recovery_notified",
            "detected_via",
            "acknowledged_at",
            "acknowledged_by",
            "created_at",
            "updated_at",
        ]

    def to_representation(self, instance: OfflineDevice):
        return OfflineDeviceService.serialize_event(instance)

    def update(self, instance: OfflineDevice, validated_data):
        for attr in ("start_date", "end_date", "num_sms", "notes"):
            if attr in validated_data:
                setattr(instance, attr, validated_data[attr])
        try:
            instance.full_clean()
            instance.save()
        except DjangoValidationError as exc:
            _raise_django_validation(exc)
        return instance


class OfflineAcknowledgeSerializer(serializers.Serializer):
    notes = serializers.CharField(required=False, allow_blank=True, default=None, allow_null=True)


class OfflineBulkAcknowledgeSerializer(serializers.Serializer):
    ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        min_length=1,
    )
    notes = serializers.CharField(required=False, allow_blank=True, default=None, allow_null=True)


class OfflineScanInputSerializer(serializers.Serializer):
    send_notifications = serializers.BooleanField(required=False, default=True)


class OfflineReconcileInputSerializer(serializers.Serializer):
    lookback_hours = serializers.IntegerField(
        required=False, min_value=1, max_value=720, default=24
    )


class PanelMunicipalityAlertConfigSerializer(serializers.ModelSerializer):
    recipient_list = serializers.ListField(
        source="get_recipient_list", read_only=True
    )

    class Meta:
        model = MunicipalityAlertConfig
        fields = [
            "email_notifications_enabled",
            "notify_on_recovery",
            "recipients",
            "recipient_list",
            "reminder_interval_hours",
            "updated_at",
        ]
        read_only_fields = ["recipient_list", "updated_at"]


class PanelMunicipalityAlertStateSerializer(serializers.ModelSerializer):
    class Meta:
        model = MunicipalityAlertState
        fields = [
            "id",
            "fingerprint",
            "status",
            "stage",
            "category",
            "status_code",
            "scope_device_type",
            "device_type",
            "last_device_id",
            "endpoint_url",
            "first_seen_at",
            "last_seen_at",
            "last_notified_at",
            "resolved_at",
            "occurrence_count",
            "suppressed_count",
            "email_sent_count",
            "mute_email",
            "last_error_message",
            "last_response_excerpt",
        ]
        read_only_fields = [
            "id",
            "fingerprint",
            "status",
            "stage",
            "category",
            "status_code",
            "scope_device_type",
            "device_type",
            "last_device_id",
            "endpoint_url",
            "first_seen_at",
            "last_seen_at",
            "last_notified_at",
            "resolved_at",
            "occurrence_count",
            "suppressed_count",
            "email_sent_count",
            "last_error_message",
            "last_response_excerpt",
        ]


class PanelLatestDataSerializer(serializers.ModelSerializer):
    device_type = serializers.CharField(source="device.device_type", read_only=True)
    device_code_id = serializers.IntegerField(source="device.device_id", read_only=True)
    category = serializers.CharField(source="device.category", read_only=True)
    station_name = serializers.CharField(source="device.station_name", read_only=True)
    city = serializers.CharField(source="device.city", read_only=True)
    province = serializers.CharField(source="device.province", read_only=True)
    sub_device_type = serializers.CharField(
        source="sub_device.device_type", read_only=True, default=None
    )
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    granularity_label = serializers.CharField(
        source="get_granularity_display", read_only=True
    )

    class Meta:
        model = LatestData
        fields = [
            "id",
            "device",
            "device_type",
            "device_code_id",
            "category",
            "station_name",
            "city",
            "province",
            "sub_device",
            "sub_device_type",
            "status",
            "status_label",
            "granularity",
            "granularity_label",
            "created_datetime",
            "data",
        ]


class PanelResyncAggregatesSerializer(serializers.Serializer):
    device_type = serializers.ChoiceField(
        choices=[
            DeviceType.SAPA,
            DeviceType.SATA,
            DeviceType.OSPM,
            DeviceType.ESPS,
            DeviceType.OSPL,
        ],
        required=False,
    )
    start_datetime = serializers.DateTimeField(required=False)
    end_datetime = serializers.DateTimeField(required=False)
    sync = serializers.BooleanField(required=False, default=False)

    def validate(self, attrs):
        start = attrs.get("start_datetime")
        end = attrs.get("end_datetime")
        if (start is None) != (end is None):
            raise serializers.ValidationError(
                _("Provide both start_datetime and end_datetime together.")
            )
        if start and end and start > end:
            raise serializers.ValidationError(
                {"end_datetime": _("end_datetime must be >= start_datetime.")}
            )
        return attrs
