from __future__ import annotations

from django import forms
from django.contrib import admin, messages
from django.utils.translation import gettext_lazy as _

from .crypto import validate_aes_iv_b64, validate_aes_key_b64
from .models import (
    AQMSAuthLog,
    AQMSConfig,
    AQMSCredential,
    AQMSCredentialAssignmentHistory,
    AQMSDeviceConnection,
    AQMSLatestMeasurement,
    AQMSPendingHour,
    AQMSScrapeLog,
    AQMSStation,
    AQMSSubmissionLog,
    PendingHourStatus,
)
from .services import AQMSAuthService, AQMSCredentialAssignmentService


class AQMSCredentialAdminForm(forms.ModelForm):
    """
    Write-only secret entry form: existing encrypted secrets are NEVER rendered
    into HTML inputs, logs, or admin pages. Leaving a secret input blank keeps
    the existing ciphertext intact.
    """

    new_password = forms.CharField(
        label=_("Password (write-only)"),
        required=False,
        widget=forms.PasswordInput(render_value=False),
        help_text=_("Leave blank to keep the existing encrypted password."),
    )
    new_aes_key = forms.CharField(
        label=_("AES-256 Key (Base64, write-only)"),
        required=False,
        widget=forms.PasswordInput(render_value=False),
        help_text=_("32-byte key encoded as Base64. Leave blank to keep existing key."),
    )
    new_aes_iv = forms.CharField(
        label=_("AES IV (Base64, write-only)"),
        required=False,
        widget=forms.PasswordInput(render_value=False),
        help_text=_("16-byte IV encoded as Base64. Leave blank to keep existing IV."),
    )

    class Meta:
        model = AQMSCredential
        fields = [
            "label",
            "username",
            "new_password",
            "new_aes_key",
            "new_aes_iv",
            "expiration_date",
            "is_active",
            "notes",
        ]

    def clean(self):
        cleaned = super().clean()
        is_new = self.instance.pk is None
        pwd = cleaned.get("new_password") or ""
        key_b64 = cleaned.get("new_aes_key") or ""
        iv_b64 = cleaned.get("new_aes_iv") or ""

        if is_new:
            if not pwd:
                self.add_error("new_password", _("Password is required for a new credential."))
            if not key_b64:
                self.add_error("new_aes_key", _("AES key is required for a new credential."))
            if not iv_b64:
                self.add_error("new_aes_iv", _("AES IV is required for a new credential."))

        if key_b64:
            try:
                validate_aes_key_b64(key_b64)
            except ValueError as exc:
                self.add_error("new_aes_key", str(exc))
        if iv_b64:
            try:
                validate_aes_iv_b64(iv_b64)
            except ValueError as exc:
                self.add_error("new_aes_iv", str(exc))
        return cleaned

    def save(self, commit=True):
        obj: AQMSCredential = super().save(commit=False)
        secrets_changed = False
        if self.cleaned_data.get("new_password"):
            obj.set_password(self.cleaned_data["new_password"])
            secrets_changed = True
        if self.cleaned_data.get("new_aes_key"):
            obj.set_aes_key(self.cleaned_data["new_aes_key"])
            secrets_changed = True
        if self.cleaned_data.get("new_aes_iv"):
            obj.set_aes_iv(self.cleaned_data["new_aes_iv"])
            secrets_changed = True

        expiry_renewed = (
            "expiration_date" in self.changed_data
            and not obj.is_date_expired()
            and obj.auth_status == "expired"
        )
        if secrets_changed or expiry_renewed:
            obj.reset_auth_state_after_secret_change()
        if commit:
            obj.save()
            if obj.pk and (secrets_changed or expiry_renewed):
                AQMSAuthService.evict_token(obj.pk)
                if not obj.is_submission_blocked():
                    AQMSAuthService.unpause_devices_for_credential(obj)
        return obj


@admin.register(AQMSConfig)
class AQMSConfigAdmin(admin.ModelAdmin):
    list_display = (
        "outbound_enabled",
        "inbound_scraping_enabled",
        "expiry_warning_days",
        "default_batch_size",
        "auth_recheck_interval_minutes",
        "auth_log_retention_days",
        "submission_log_retention_days",
        "updated_at",
    )

    def has_add_permission(self, request):
        return not AQMSConfig.objects.exists()


@admin.register(AQMSCredential)
class AQMSCredentialAdmin(admin.ModelAdmin):
    form = AQMSCredentialAdminForm
    list_display = (
        "id",
        "label",
        "username",
        "is_active",
        "auth_status",
        "expiration_date",
        "expiry_status_col",
        "has_complete_secrets",
        "last_auth_success_at",
        "last_error_category",
    )
    list_filter = ("is_active", "auth_status", "last_error_category")
    search_fields = ("label", "username")
    readonly_fields = (
        "encryption_key_version",
        "has_password",
        "has_aes_key",
        "has_aes_iv",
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
    )
    actions = ("test_authentication",)

    @admin.display(description=_("Expiry Status"))
    def expiry_status_col(self, obj: AQMSCredential) -> str:
        status = obj.get_expiry_status()
        days = obj.days_until_expiration()
        if days is None:
            return status
        return f"{status} ({days}d)"

    @admin.action(description=_("Test live AQMS authentication for selected credentials"))
    def test_authentication(self, request, queryset):
        ok = 0
        failed = 0
        for cred in queryset:
            res = AQMSAuthService.test_credential(cred)
            if res["success"]:
                ok += 1
            else:
                failed += 1
        messages.info(
            request,
            f"AQMS auth test finished: {ok} succeeded, {failed} failed.",
        )


@admin.register(AQMSDeviceConnection)
class AQMSDeviceConnectionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "aqms_id",
        "aqms_name",
        "device",
        "credential",
        "data_source",
        "is_active",
        "connection_health",
        "last_data_sent",
        "last_error_category",
    )
    list_filter = ("is_active", "connection_health", "data_source", "credential")
    search_fields = ("aqms_id", "aqms_name", "external_station_name", "device__station_name")
    raw_id_fields = ("device",)
    readonly_fields = (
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
    )

    def save_model(self, request, obj, form, change):
        from django.utils import timezone

        if not change:
            if obj.credential_id and obj.credential_assigned_at is None:
                obj.credential_assigned_at = timezone.now()
            super().save_model(request, obj, form, change)
            if obj.credential_id:
                AQMSCredentialAssignmentHistory.objects.create(
                    connection=obj,
                    device=obj.device,
                    previous_credential=None,
                    new_credential=obj.credential,
                    assigned_by=request.user if request.user.is_authenticated else None,
                    reason="Assigned via Django Admin",
                )
            return

        if "credential" in form.changed_data:
            new_cred = obj.credential
            prev_cred_id = (
                AQMSDeviceConnection.objects.filter(pk=obj.pk)
                .values_list("credential_id", flat=True)
                .first()
            )
            obj.credential_id = prev_cred_id
            super().save_model(request, obj, form, change)
            result = AQMSCredentialAssignmentService.reassign_credential(
                obj.pk,
                new_cred,
                assigned_by=request.user if request.user.is_authenticated else None,
                reason="Reassigned via Django Admin",
            )
            obj.refresh_from_db()
            if result.unpaused_hours_count:
                messages.info(
                    request,
                    f"Reassigned credential and unpaused {result.unpaused_hours_count} pending hour(s).",
                )
            return

        super().save_model(request, obj, form, change)


class _ReadOnlyAdminMixin:
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(AQMSCredentialAssignmentHistory)
class AQMSCredentialAssignmentHistoryAdmin(_ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = (
        "id",
        "connection",
        "previous_credential",
        "new_credential",
        "assigned_by",
        "assigned_at",
        "unassigned_at",
    )
    list_filter = ("new_credential", "previous_credential")
    search_fields = ("connection__aqms_id", "connection__aqms_name", "reason")


@admin.register(AQMSPendingHour)
class AQMSPendingHourAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "connection",
        "measurement_hour",
        "status",
        "source_reason",
        "attempt_count",
        "next_retry_at",
        "last_error_category",
    )
    list_filter = ("status", "source_reason", "last_error_category")
    search_fields = ("connection__aqms_id", "connection__aqms_name")
    actions = ("mark_pending_for_retry",)

    @admin.action(description=_("Re-queue selected pending hours immediately"))
    def mark_pending_for_retry(self, request, queryset):
        updated = queryset.exclude(status=PendingHourStatus.IN_FLIGHT).update(
            status=PendingHourStatus.PENDING,
            next_retry_at=None,
            locked_at=None,
        )
        messages.success(request, f"Re-queued {updated} pending hour(s).")


@admin.register(AQMSAuthLog)
class AQMSAuthLogAdmin(_ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = (
        "id",
        "credential",
        "created_at",
        "outcome",
        "trigger",
        "failure_stage",
        "error_category",
        "http_status",
        "duration_ms",
    )
    list_filter = ("outcome", "trigger", "failure_stage", "error_category", "credential")
    date_hierarchy = "created_at"


@admin.register(AQMSSubmissionLog)
class AQMSSubmissionLogAdmin(_ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = (
        "id",
        "aqms_id_snapshot",
        "credential",
        "created_at",
        "outcome",
        "accepted_count",
        "record_count",
        "is_backfill",
        "failure_stage",
        "error_category",
        "http_status",
        "duration_ms",
    )
    list_filter = (
        "outcome",
        "is_backfill",
        "failure_stage",
        "error_category",
        "credential",
    )
    search_fields = ("aqms_id_snapshot", "error_message")
    date_hierarchy = "created_at"


@admin.register(AQMSStation)
class AQMSStationAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "state_name",
        "station_name",
        "station_name_en",
        "linked_device",
        "is_company_owned",
        "is_active",
        "last_seen_at",
    )
    list_filter = ("is_company_owned", "is_active", "state_name")
    search_fields = ("station_name", "state_name", "station_name_en", "state_name_en")
    raw_id_fields = ("linked_device",)


@admin.register(AQMSLatestMeasurement)
class AQMSLatestMeasurementAdmin(_ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = (
        "id",
        "station",
        "granularity",
        "measured_at",
        "aqi",
        "pollutant",
        "pm25_aqi",
        "pm10_aqi",
        "scraped_at",
    )
    list_filter = ("granularity", "station__is_company_owned", "station__state_name")
    search_fields = ("station__station_name", "station__state_name")


@admin.register(AQMSScrapeLog)
class AQMSScrapeLogAdmin(_ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = (
        "id",
        "granularity",
        "created_at",
        "outcome",
        "hours_succeeded",
        "hours_requested",
        "records_upserted",
        "new_stations_created",
        "http_status",
        "duration_ms",
    )
    list_filter = ("granularity", "outcome", "error_category")
    date_hierarchy = "created_at"
