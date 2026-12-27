"""DRF serializers for the AQMS outbound management panel API."""

from __future__ import annotations

from datetime import timedelta

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from para_backend.apps.device.models import Device
from para_backend.apps.device.utils import ensure_aware_datetime
from ..constants import AQMS_POLLUTANT_SPECS
from ..crypto import validate_aes_iv_b64, validate_aes_key_b64
from ..models import (
    AQMSAuthLog,
    AQMSConfig,
    AQMSCredential,
    AQMSCredentialAssignmentHistory,
    AQMSDeviceConnection,
    AQMSPendingHour,
    AQMSSubmissionLog,
    CredentialAuthStatus,
    PendingHourStatus,
)
from ..services import AQMSAuthService, AQMSCredentialAssignmentService, AQMSRecoveryService
from ..services.outbound.aggregation_service import (
    format_aqms_date_label,
    normalize_hour_bucket,
)


class AQMSConfigSerializer(serializers.ModelSerializer):
    class Meta:
        model = AQMSConfig
        fields = [
            "expiry_warning_days",
            "default_batch_size",
            "max_batches_per_run",
            "auth_recheck_interval_minutes",
            "auth_log_retention_days",
            "submission_log_retention_days",
            "scrape_log_retention_days",
            "scrape_lookback_hours",
            "outbound_enabled",
            "inbound_scraping_enabled",
            "updated_at",
        ]
        read_only_fields = ["updated_at"]


class AQMSCredentialCompactSerializer(serializers.ModelSerializer):
    """Lightweight credential summary embedded in connection and log responses."""

    class Meta:
        model = AQMSCredential
        fields = [
            "id",
            "label",
            "username",
            "is_active",
            "auth_status",
            "expiration_date",
        ]


class AQMSCredentialSerializer(serializers.ModelSerializer):
    """
    Full management-panel serializer for ``AQMSCredential``.
    Secrets (``password``, ``aes_key``, ``aes_iv``) are strictly ``write_only``
    and NEVER returned in API responses.
    """

    password = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=False,
        style={"input_type": "password"},
    )
    aes_key = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=False,
        style={"input_type": "password"},
    )
    aes_iv = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=False,
        style={"input_type": "password"},
    )

    has_password = serializers.BooleanField(read_only=True)
    has_aes_key = serializers.BooleanField(read_only=True)
    has_aes_iv = serializers.BooleanField(read_only=True)
    has_complete_secrets = serializers.BooleanField(read_only=True)
    days_until_expiration = serializers.SerializerMethodField()
    expiry_status = serializers.SerializerMethodField()
    requires_attention = serializers.SerializerMethodField()
    connected_devices_count = serializers.IntegerField(read_only=True, default=0)
    total_devices_count = serializers.IntegerField(read_only=True, default=0)
    pending_hours_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = AQMSCredential
        fields = [
            "id",
            "label",
            "username",
            "password",
            "aes_key",
            "aes_iv",
            "has_password",
            "has_aes_key",
            "has_aes_iv",
            "has_complete_secrets",
            "encryption_key_version",
            "expiration_date",
            "days_until_expiration",
            "expiry_status",
            "requires_attention",
            "is_active",
            "auth_status",
            "last_auth_attempt_at",
            "last_auth_success_at",
            "last_connection_success_at",
            "last_failure_at",
            "last_failure_stage",
            "last_error_category",
            "last_http_status",
            "last_error_message",
            "consecutive_auth_failures",
            "next_auth_recheck_at",
            "connected_devices_count",
            "total_devices_count",
            "pending_hours_count",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "encryption_key_version",
            "auth_status",
            "last_auth_attempt_at",
            "last_auth_success_at",
            "last_connection_success_at",
            "last_failure_at",
            "last_failure_stage",
            "last_error_category",
            "last_http_status",
            "last_error_message",
            "consecutive_auth_failures",
            "next_auth_recheck_at",
            "created_at",
            "updated_at",
        ]

    def _warning_days(self) -> int | None:
        return self.context.get("warning_days")

    def get_days_until_expiration(self, obj: AQMSCredential) -> int | None:
        return obj.days_until_expiration()

    def get_expiry_status(self, obj: AQMSCredential) -> str:
        return obj.get_expiry_status(warning_days=self._warning_days())

    def get_requires_attention(self, obj: AQMSCredential) -> bool:
        return obj.requires_attention(warning_days=self._warning_days())

    def validate_aes_key(self, value: str) -> str:
        try:
            validate_aes_key_b64(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc
        return value.strip()

    def validate_aes_iv(self, value: str) -> str:
        try:
            validate_aes_iv_b64(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc
        return value.strip()

    def validate(self, attrs):
        if self.instance is None:
            missing = {}
            for key in ("password", "aes_key", "aes_iv"):
                if not attrs.get(key):
                    missing[key] = "This field is required when creating a credential."
            if missing:
                raise serializers.ValidationError(missing)
        return attrs

    def create(self, validated_data):
        password = validated_data.pop("password")
        aes_key = validated_data.pop("aes_key")
        aes_iv = validated_data.pop("aes_iv")
        instance = AQMSCredential(**validated_data)
        instance.set_password(password)
        instance.set_aes_key(aes_key)
        instance.set_aes_iv(aes_iv)
        instance.save()
        return instance

    def update(self, instance: AQMSCredential, validated_data):
        password = validated_data.pop("password", None)
        aes_key = validated_data.pop("aes_key", None)
        aes_iv = validated_data.pop("aes_iv", None)
        prev_exp = instance.expiration_date

        secrets_changed = False
        for attr, val in validated_data.items():
            setattr(instance, attr, val)

        if password is not None:
            instance.set_password(password)
            secrets_changed = True
        if aes_key is not None:
            instance.set_aes_key(aes_key)
            secrets_changed = True
        if aes_iv is not None:
            instance.set_aes_iv(aes_iv)
            secrets_changed = True

        expiry_renewed = (
            instance.expiration_date != prev_exp
            and not instance.is_date_expired()
            and instance.auth_status == CredentialAuthStatus.EXPIRED
        )
        if secrets_changed or expiry_renewed:
            instance.reset_auth_state_after_secret_change()

        instance.save()
        if secrets_changed or expiry_renewed:
            AQMSAuthService.evict_token(instance.pk)
            if not instance.is_submission_blocked():
                AQMSAuthService.unpause_devices_for_credential(instance)
        return instance


class InternalDeviceCompactSerializer(serializers.ModelSerializer):
    class Meta:
        model = Device
        fields = [
            "id",
            "device_type",
            "device_id",
            "category",
            "status",
            "province",
            "city",
            "station_name",
        ]


class AQMSDeviceConnectionSerializer(serializers.ModelSerializer):
    device_detail = InternalDeviceCompactSerializer(source="device", read_only=True)
    credential_detail = AQMSCredentialCompactSerializer(
        source="credential", read_only=True
    )
    pending_hours_count = serializers.IntegerField(read_only=True, default=0)
    failed_permanent_count = serializers.IntegerField(read_only=True, default=0)
    paused_auth_count = serializers.IntegerField(read_only=True, default=0)
    unknown_outcome_count = serializers.IntegerField(read_only=True, default=0)
    last_submitted_aqms_hour = serializers.SerializerMethodField()
    last_submitted_aqms_label = serializers.SerializerMethodField()
    requires_attention = serializers.SerializerMethodField()

    class Meta:
        model = AQMSDeviceConnection
        fields = [
            "id",
            "device",
            "device_detail",
            "credential",
            "credential_detail",
            "aqms_id",
            "aqms_name",
            "data_source",
            "external_source_id",
            "external_station_name",
            "enabled_pollutants",
            "is_active",
            "connected_at",
            "first_data_sent",
            "last_data_sent",
            "last_submitted_hour",
            "last_submitted_aqms_hour",
            "last_submitted_aqms_label",
            "last_discovered_hour",
            "last_attempt_at",
            "connection_health",
            "last_failure_at",
            "last_failure_stage",
            "last_error_category",
            "last_http_status",
            "last_error_message",
            "consecutive_failures",
            "next_retry_at",
            "credential_assigned_at",
            "pending_hours_count",
            "failed_permanent_count",
            "paused_auth_count",
            "unknown_outcome_count",
            "requires_attention",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "first_data_sent",
            "last_data_sent",
            "last_submitted_hour",
            "last_discovered_hour",
            "last_attempt_at",
            "connection_health",
            "last_failure_at",
            "last_failure_stage",
            "last_error_category",
            "last_http_status",
            "last_error_message",
            "consecutive_failures",
            "next_retry_at",
            "credential_assigned_at",
            "created_at",
            "updated_at",
        ]

    def get_last_submitted_aqms_hour(self, obj: AQMSDeviceConnection):
        if obj.last_submitted_hour is None:
            return None
        return timezone.localtime(ensure_aware_datetime(obj.last_submitted_hour)) + timedelta(
            hours=1
        )

    def get_last_submitted_aqms_label(self, obj: AQMSDeviceConnection) -> str | None:
        if obj.last_submitted_hour is None:
            return None
        return format_aqms_date_label(obj.last_submitted_hour)

    def get_requires_attention(self, obj: AQMSDeviceConnection) -> bool:
        if not obj.is_active:
            return False
        if obj.connection_health in ("auth_blocked", "error"):
            return True
        if getattr(obj, "failed_permanent_count", 0) > 0:
            return True
        if obj.credential_id and obj.credential is not None:
            return obj.credential.requires_attention(
                warning_days=self.context.get("warning_days")
            )
        return True

    def validate_enabled_pollutants(self, value):
        if not isinstance(value, list) or not value:
            raise serializers.ValidationError("Must be a non-empty list of pollutant codes.")
        invalid = [p for p in value if p not in AQMS_POLLUTANT_SPECS]
        if invalid:
            raise serializers.ValidationError(
                f"Unsupported pollutant code(s): {', '.join(map(str, invalid))}."
            )
        return list(dict.fromkeys(value))

    def create(self, validated_data):
        request = self.context.get("request")
        user = request.user if request and request.user.is_authenticated else None
        try:
            return AQMSCredentialAssignmentService.create_connection(
                device=validated_data.get("device"),
                credential=validated_data.get("credential"),
                aqms_id=validated_data["aqms_id"],
                aqms_name=validated_data.get("aqms_name", ""),
                data_source=validated_data.get("data_source", "internal_db"),
                external_source_id=validated_data.get("external_source_id", ""),
                external_station_name=validated_data.get("external_station_name", ""),
                enabled_pollutants=validated_data.get("enabled_pollutants"),
                is_active=validated_data.get("is_active", True),
                connected_at=validated_data.get("connected_at"),
                assigned_by=user,
            )
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message_dict or exc.messages) from exc

    def update(self, instance: AQMSDeviceConnection, validated_data):
        request = self.context.get("request")
        user = request.user if request and request.user.is_authenticated else None
        new_cred = validated_data.pop("credential", serializers.empty)

        for attr, val in validated_data.items():
            setattr(instance, attr, val)

        try:
            with transaction.atomic():
                if new_cred is not serializers.empty and new_cred != instance.credential:
                    # Persist non-credential fields first, then run atomic reassignment
                    instance.full_clean()
                    instance.save()
                    result = AQMSCredentialAssignmentService.reassign_credential(
                        instance.pk,
                        new_cred,
                        assigned_by=user,
                        reason="Updated via connection edit",
                    )
                    return result.connection
                instance.full_clean()
                instance.save()
                return instance
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message_dict or exc.messages) from exc


class ReassignCredentialSerializer(serializers.Serializer):
    credential_id = serializers.PrimaryKeyRelatedField(
        queryset=AQMSCredential.objects.all(),
        source="credential",
    )
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    dispatch_immediately = serializers.BooleanField(required=False, default=True)


class AQMSCredentialAssignmentHistorySerializer(serializers.ModelSerializer):
    previous_credential = AQMSCredentialCompactSerializer(read_only=True)
    new_credential = AQMSCredentialCompactSerializer(read_only=True)
    assigned_by_username = serializers.CharField(
        source="assigned_by.username", read_only=True, default=None
    )

    class Meta:
        model = AQMSCredentialAssignmentHistory
        fields = [
            "id",
            "connection",
            "device",
            "previous_credential",
            "new_credential",
            "assigned_by_username",
            "reason",
            "assigned_at",
            "unassigned_at",
        ]


class BackfillRangeSerializer(serializers.Serializer):
    """
    Manual backfill input serializer.

    By default (``timestamp_convention="aqms_end_of_hour"``), ``start_hour`` and
    ``end_hour`` represent the **end-of-bucket** timestamps shown on AQMS and
    in the management panel (e.g. ``08:00`` = the ``[07:00, 08:00)`` hourly
    average, stored internally under CAGG bucket start ``07:00``). Pass
    ``timestamp_convention="bucket_start"`` to specify raw TimescaleDB bucket
    start timestamps directly.
    """

    TIMESTAMP_CONVENTIONS = (
        ("aqms_end_of_hour", "AQMS end-of-hour label (+1h)"),
        ("bucket_start", "Internal CAGG bucket start"),
    )

    start_hour = serializers.DateTimeField()
    end_hour = serializers.DateTimeField()
    timestamp_convention = serializers.ChoiceField(
        choices=TIMESTAMP_CONVENTIONS,
        required=False,
        default="aqms_end_of_hour",
    )
    reset_existing = serializers.BooleanField(required=False, default=True)
    dispatch_immediately = serializers.BooleanField(required=False, default=True)

    def validate(self, attrs):
        start_norm = normalize_hour_bucket(attrs["start_hour"])
        end_norm = normalize_hour_bucket(attrs["end_hour"])
        if start_norm > end_norm:
            raise serializers.ValidationError(
                {"end_hour": "end_hour must be greater than or equal to start_hour."}
            )

        if attrs.get("timestamp_convention", "aqms_end_of_hour") == "aqms_end_of_hour":
            bucket_start = start_norm - timedelta(hours=1)
            bucket_end = end_norm - timedelta(hours=1)
        else:
            bucket_start = start_norm
            bucket_end = end_norm

        latest_closed = AQMSRecoveryService.latest_closed_hour()
        if bucket_end > latest_closed:
            latest_aqms_label = format_aqms_date_label(latest_closed)
            raise serializers.ValidationError(
                {
                    "end_hour": (
                        "Cannot backfill an unclosed or future hour. "
                        f"Latest closed AQMS hour is '{latest_aqms_label}'."
                    )
                }
            )

        attrs["bucket_start"] = bucket_start
        attrs["bucket_end"] = bucket_end
        return attrs


class RetryPendingSerializer(serializers.Serializer):
    statuses = serializers.ListField(
        child=serializers.ChoiceField(choices=PendingHourStatus.choices),
        required=False,
    )
    pending_hour_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
    )
    dispatch_immediately = serializers.BooleanField(required=False, default=True)


class AQMSPendingHourSerializer(serializers.ModelSerializer):
    aqms_id = serializers.IntegerField(source="connection.aqms_id", read_only=True)
    aqms_name = serializers.CharField(source="connection.display_station_name", read_only=True)
    active_credential_id = serializers.IntegerField(
        source="connection.credential_id", read_only=True
    )
    aqms_hour = serializers.SerializerMethodField()
    aqms_date_label = serializers.SerializerMethodField()

    class Meta:
        model = AQMSPendingHour
        fields = [
            "id",
            "connection",
            "aqms_id",
            "aqms_name",
            "active_credential_id",
            "measurement_hour",
            "aqms_hour",
            "aqms_date_label",
            "status",
            "source_reason",
            "attempt_count",
            "first_enqueued_at",
            "last_attempt_at",
            "next_retry_at",
            "locked_at",
            "last_failure_stage",
            "last_error_category",
            "last_http_status",
            "last_error_message",
            "updated_at",
        ]

    def get_aqms_hour(self, obj: AQMSPendingHour):
        return timezone.localtime(ensure_aware_datetime(obj.measurement_hour)) + timedelta(
            hours=1
        )

    def get_aqms_date_label(self, obj: AQMSPendingHour) -> str:
        return format_aqms_date_label(obj.measurement_hour)


class AQMSAuthLogSerializer(serializers.ModelSerializer):
    credential_label = serializers.CharField(source="credential.label", read_only=True)
    credential_username = serializers.CharField(
        source="credential.username", read_only=True
    )

    class Meta:
        model = AQMSAuthLog
        fields = [
            "id",
            "credential",
            "credential_label",
            "credential_username",
            "created_at",
            "outcome",
            "trigger",
            "failure_stage",
            "error_category",
            "error_code",
            "exception_class",
            "is_transient",
            "http_status",
            "request_path",
            "duration_ms",
            "token_expires_in",
            "sanitized_response",
            "error_message",
        ]


class AQMSSubmissionLogSerializer(serializers.ModelSerializer):
    aqms_name = serializers.CharField(
        source="connection.display_station_name", read_only=True
    )
    credential_label = serializers.CharField(
        source="credential.label", read_only=True, default=None
    )
    device_type = serializers.CharField(
        source="device.device_type", read_only=True, default=None
    )
    device_code_id = serializers.IntegerField(
        source="device.device_id", read_only=True, default=None
    )
    aqms_period_start = serializers.SerializerMethodField()
    aqms_period_end = serializers.SerializerMethodField()

    class Meta:
        model = AQMSSubmissionLog
        fields = [
            "id",
            "connection",
            "device",
            "device_type",
            "device_code_id",
            "credential",
            "credential_label",
            "aqms_id_snapshot",
            "aqms_name",
            "created_at",
            "outcome",
            "period_start",
            "period_end",
            "aqms_period_start",
            "aqms_period_end",
            "record_count",
            "accepted_count",
            "is_backfill",
            "retry_attempt",
            "failure_stage",
            "error_category",
            "error_code",
            "exception_class",
            "is_transient",
            "http_status",
            "request_path",
            "duration_ms",
            "sanitized_response",
            "error_message",
            "submitted_hours_summary",
        ]

    def get_aqms_period_start(self, obj: AQMSSubmissionLog):
        if obj.period_start is None:
            return None
        return timezone.localtime(ensure_aware_datetime(obj.period_start)) + timedelta(
            hours=1
        )

    def get_aqms_period_end(self, obj: AQMSSubmissionLog):
        if obj.period_end is None:
            return None
        return timezone.localtime(ensure_aware_datetime(obj.period_end)) + timedelta(
            hours=1
        )
