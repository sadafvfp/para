from datetime import timedelta
import re

from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers
from rest_framework.validators import UniqueTogetherValidator

from para_backend.apps.device.models import Device
from para_backend.apps.custom.serializers.fields import PersianDateTimeField

_HTML_TAG_RE = re.compile(r"<[^>]+>")


class DeviceInfoSerializer(serializers.ModelSerializer):
    created_at = PersianDateTimeField(interval=timedelta(minutes=1), read_only=True)
    updated_at = PersianDateTimeField(interval=timedelta(minutes=1), read_only=True)

    class Meta:
        model = Device
        fields = [
            "id",
            "device_type",
            "category",
            "status",
            "created_at",
            "updated_at",
            "province",
            "city",
            "station_name",
            "slug",
            "device_id",
        ]
        read_only_fields = [
            "id",
            "category",
            "slug",
            "created_at",
            "updated_at",
        ]
        validators = [
            UniqueTogetherValidator(
                queryset=Device.objects.all(),
                fields=["device_id", "device_type"],
                message=_("ایستگاه با این شناسه و نوع دستگاه از قبل موجود می‌باشد."),
            )
        ]

    def _reject_html(self, value):
        value = value.strip()
        if _HTML_TAG_RE.search(value):
            raise serializers.ValidationError("HTML is not allowed.")
        return value

    def validate_station_name(self, value):
        return self._reject_html(value)

    def validate_province(self, value):
        return self._reject_html(value)

    def validate_city(self, value):
        return self._reject_html(value)

    @staticmethod
    def _raise_django_validation_error(exc):
        if getattr(exc, "message_dict", None):
            raise serializers.ValidationError(exc.message_dict)
        raise serializers.ValidationError(list(exc.messages))

    def create(self, validated_data):
        try:
            return super().create(validated_data)
        except DjangoValidationError as exc:
            self._raise_django_validation_error(exc)

    def update(self, instance, validated_data):
        try:
            return super().update(instance, validated_data)
        except DjangoValidationError as exc:
            self._raise_django_validation_error(exc)
