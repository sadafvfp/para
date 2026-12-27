from io import BytesIO

import xlsxwriter
from django import forms
from django.contrib import admin
from django.core.cache import cache
from django.http import HttpResponse
from django.template.response import TemplateResponse
from django.utils import timezone

from .models import (
    Device,
    LatestData,
    MunicipalityAlertConfig,
    MunicipalityAlertState,
    OfflineAlertConfig,
    OfflineDevice,
    StationAccessGrant,
    SubDevice,
)
from .models.municipality import MUNICIPALITY_ALERT_OPEN_CACHE_KEY
from .offline_monitoring import OfflineDeviceService, _format_duration


def export_as_excel(modeladmin, request, queryset):
    model = modeladmin.model
    field_labels = {f.name: str(f.verbose_name) for f in model._meta.fields}
    allowed_fields = set(field_labels.keys())

    if "apply" in request.POST:
        selected_fields = [
            f for f in request.POST.getlist("columns") if f in allowed_fields
        ]
        if not selected_fields:
            selected_fields = list(field_labels.keys())

        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        worksheet = workbook.add_worksheet(model._meta.model_name[:31])

        header_format = workbook.add_format({"bold": True, "bg_color": "#D9E1F2"})
        for col_idx, field in enumerate(selected_fields):
            worksheet.write(0, col_idx, field_labels.get(field, field), header_format)

        for row_idx, obj in enumerate(queryset, start=1):
            for col_idx, field in enumerate(selected_fields):
                value = getattr(obj, field, "")
                worksheet.write(row_idx, col_idx, "" if value is None else str(value))

        worksheet.freeze_panes(1, 0)
        if selected_fields:
            worksheet.autofilter(0, 0, queryset.count(), len(selected_fields) - 1)

        workbook.close()
        output.seek(0)

        response = HttpResponse(
            output.read(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = (
            f'attachment; filename="{model._meta.model_name}_export.xlsx"'
        )
        return response

    field_choices = [(f.name, str(f.verbose_name)) for f in model._meta.fields]
    default_fields = getattr(
        modeladmin, "export_default_fields", [f.name for f in model._meta.fields]
    )
    selected_ids = request.POST.getlist(admin.helpers.ACTION_CHECKBOX_NAME)
    return TemplateResponse(
        request,
        "admin/export_columns.html",
        {
            **modeladmin.admin_site.each_context(request),
            "queryset": queryset,
            "fields": [f[0] for f in field_choices],
            "field_choices": field_choices,
            "default_fields": set(default_fields),
            "selected_ids": selected_ids,
            "action_name": "export_as_excel",
            "opts": model._meta,
        },
    )


export_as_excel.short_description = "Export selected as Excel"


class DeviceAdminForm(forms.ModelForm):
    class Meta:
        model = Device
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["calibration_factors"].help_text = """Acceptable formats:
        1. Single parameter:
           {"pm10": {"operation": "/", "value": 3, "range": [400, 500]}}
        2. Multiple parameters:
           {"pm10": {"operation": "*", "value": 3, "range": [400, 500]},
            "pm25": {"operation": "*", "value": 2}}
        3. Single parameter with multiple ranges (min <= val < max):
           {"pm10": [{"operation": "*", "value": 3, "range": [300, 400]},
                     {"operation": "*", "value": 2, "range": [400, 500]}]}
        """


class DeviceModelAdmin(admin.ModelAdmin):
    form = DeviceAdminForm
    actions = [export_as_excel]
    list_display = (
        "id",
        "device_type",
        "category",
        "get_sub_device_types",
        "device_id",
        "station_name",
        "province",
        "city",
        "longitude",
        "latitude",
        "calibration_factors",
        "status",
        "interpolate",
        "forwards_to_municipality",
        "slug",
    )
    search_fields = (
        "device_type",
        "device_id",
        "station_name",
        "province",
        "city",
    )
    list_filter = (
        "is_opm",
        "status",
        "interpolate",
        "forwards_to_municipality",
        "category",
        "device_type",
    )

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("sub_devices")

    @admin.display(description="Sub Devices")
    def get_sub_device_types(self, obj):
        return ", ".join(str(sub) for sub in obj.sub_devices.all())


class SubDeviceModelAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "device_type",
        "category",
        "parent",
        "calibration_factors",
        "status",
        "interpolate",
        "forwards_to_municipality",
        "slug",
    )
    search_fields = (
        "device_type",
        "parent__device_id",
        "parent__device_type",
        "parent__station_name",
    )
    list_filter = (
        "status",
        "interpolate",
        "category",
        "device_type",
    )

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("parent")


class OfflineStatusListFilter(admin.SimpleListFilter):
    title = "offline status"
    parameter_name = "offline_status"

    def lookups(self, request, model_admin):
        return (
            ("ongoing", "Currently Offline"),
            ("resolved", "Recovered"),
        )

    def queryset(self, request, queryset):
        if self.value() == "ongoing":
            return queryset.filter(end_date__isnull=True)
        if self.value() == "resolved":
            return queryset.filter(end_date__isnull=False)
        return queryset


class OfflineOwnerTypeListFilter(admin.SimpleListFilter):
    title = "owner type"
    parameter_name = "owner_type"

    def lookups(self, request, model_admin):
        return (
            ("device", "Main Device"),
            ("sub_device", "Sub Device"),
        )

    def queryset(self, request, queryset):
        if self.value() == "device":
            return queryset.filter(device__isnull=False, sub_device__isnull=True)
        if self.value() == "sub_device":
            return queryset.filter(sub_device__isnull=False, device__isnull=True)
        return queryset


class OfflineAcknowledgedListFilter(admin.SimpleListFilter):
    title = "acknowledged"
    parameter_name = "acknowledged"

    def lookups(self, request, model_admin):
        return (
            ("no", "Unacknowledged"),
            ("yes", "Acknowledged"),
        )

    def queryset(self, request, queryset):
        if self.value() == "no":
            return queryset.filter(acknowledged_at__isnull=True)
        if self.value() == "yes":
            return queryset.filter(acknowledged_at__isnull=False)
        return queryset


class OfflineAlertConfigAdmin(admin.ModelAdmin):
    list_display = (
        "__str__",
        "offline_threshold_minutes",
        "email_notifications_enabled",
        "notify_on_recovery",
        "reminder_interval_hours",
        "monitor_test_devices",
        "updated_at",
    )
    list_editable = (
        "email_notifications_enabled",
        "notify_on_recovery",
    )

    def has_add_permission(self, request):
        return not OfflineAlertConfig.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


class OfflineDeviceAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "owner_display",
        "owner_type_display",
        "station_display",
        "is_ongoing_display",
        "start_date",
        "end_date",
        "duration_display",
        "detected_via",
        "notified_admin",
        "recovery_notified",
        "acknowledged_at",
        "num_sms",
    )
    list_filter = (
        OfflineStatusListFilter,
        OfflineOwnerTypeListFilter,
        OfflineAcknowledgedListFilter,
        "detected_via",
        "notified_admin",
        "recovery_notified",
    )
    search_fields = (
        "device__device_type",
        "device__device_id",
        "device__station_name",
        "sub_device__device_type",
        "sub_device__parent__device_type",
        "sub_device__parent__device_id",
        "sub_device__parent__station_name",
        "notes",
    )
    readonly_fields = (
        "notified_at",
        "acknowledged_at",
        "acknowledged_by",
        "created_at",
        "updated_at",
    )
    actions = ["acknowledge_selected", "run_offline_scan_now", export_as_excel]

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related("device", "sub_device__parent", "acknowledged_by")
        )

    @admin.display(description="Owner")
    def owner_display(self, obj):
        return obj.display_label

    @admin.display(description="Type")
    def owner_type_display(self, obj):
        return "Sub-Device" if obj.sub_device_id else "Main Device"

    @admin.display(description="Station")
    def station_display(self, obj):
        target = obj.sub_device.parent if obj.sub_device_id and obj.sub_device else obj.device
        return getattr(target, "station_name", None) or "-"

    @admin.display(description="Currently Offline", boolean=True)
    def is_ongoing_display(self, obj):
        return obj.is_ongoing

    @admin.display(description="Duration")
    def duration_display(self, obj):
        return _format_duration(obj.duration)

    @admin.action(description="Acknowledge selected offline notifications")
    def acknowledge_selected(self, request, queryset):
        updated = queryset.filter(acknowledged_at__isnull=True).update(
            acknowledged_at=timezone.now(),
            acknowledged_by=request.user,
        )
        self.message_user(request, f"Acknowledged {updated} offline event(s).")

    @admin.action(description="Run live LatestData offline scan now")
    def run_offline_scan_now(self, request, queryset):
        summary = OfflineDeviceService.scan_latest_data(send_notifications=True)
        self.message_user(
            request,
            (
                f"Offline scan finished: opened={summary['opened']}, "
                f"still_offline={summary['still_offline']}, "
                f"closed={summary['closed']}, notified={summary['notified']}, "
                f"recovery_notified={summary['recovery_notified']}."
            ),
        )


class MunicipalityAlertConfigAdmin(admin.ModelAdmin):
    list_display = (
        "__str__",
        "email_notifications_enabled",
        "notify_on_recovery",
        "reminder_interval_hours",
        "recipients",
        "updated_at",
    )
    list_editable = ("email_notifications_enabled", "notify_on_recovery")

    def has_add_permission(self, request):
        return not MunicipalityAlertConfig.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


class MunicipalityAlertStateAdmin(admin.ModelAdmin):
    list_display = (
        "fingerprint",
        "status",
        "stage",
        "category",
        "status_code",
        "device_type",
        "last_device_id",
        "occurrence_count",
        "suppressed_count",
        "email_sent_count",
        "mute_email",
        "first_seen_at",
        "last_seen_at",
        "last_notified_at",
        "resolved_at",
    )
    list_filter = ("status", "stage", "category", "mute_email", "scope_device_type")
    list_editable = ("mute_email",)
    search_fields = (
        "fingerprint",
        "endpoint_url",
        "last_error_message",
        "last_response_excerpt",
    )
    readonly_fields = (
        "fingerprint",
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
    )
    actions = ["mark_resolved", "mute_selected_alerts", "unmute_selected_alerts"]

    def has_add_permission(self, request):
        return False

    @admin.action(description="Mark selected municipality alerts as resolved")
    def mark_resolved(self, request, queryset):
        now = timezone.now()
        queryset.filter(status=MunicipalityAlertState.Status.OPEN).update(
            status=MunicipalityAlertState.Status.RESOLVED,
            resolved_at=now,
        )
        try:
            cache.delete(MUNICIPALITY_ALERT_OPEN_CACHE_KEY)
        except Exception:
            pass

    @admin.action(description="Mute email notifications for selected errors")
    def mute_selected_alerts(self, request, queryset):
        queryset.update(mute_email=True)

    @admin.action(description="Unmute email notifications for selected errors")
    def unmute_selected_alerts(self, request, queryset):
        queryset.update(mute_email=False)


class StationAccessGrantAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "group",
        "scope",
        "category",
        "device",
        "sub_device",
        "access_level",
        "expires_at",
        "granted_by",
        "created_at",
    )
    list_filter = ("scope", "category", "access_level")
    search_fields = (
        "user__username",
        "user__mobile_number",
        "group__name",
        "device__station_name",
        "device__slug",
        "device__device_id",
        "sub_device__device_type",
        "notes",
    )
    raw_id_fields = ("user", "device", "sub_device", "granted_by")
    readonly_fields = ("created_at",)

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related("user", "group", "device", "sub_device__parent", "granted_by")
        )

    def save_model(self, request, obj, form, change):
        if not obj.granted_by_id and getattr(request.user, "is_authenticated", False):
            obj.granted_by = request.user
        super().save_model(request, obj, form, change)


class LatestDataAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "device",
        "sub_device",
        "status",
        "granularity",
        "created_datetime",
    )
    list_filter = ("status", "granularity", "device__category", "device__device_type")
    search_fields = (
        "device__device_type",
        "device__device_id",
        "device__station_name",
        "sub_device__device_type",
    )
    raw_id_fields = ("device", "sub_device")
    readonly_fields = ("created_datetime", "data")

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("device", "sub_device")


admin.site.register(Device, DeviceModelAdmin)
admin.site.register(SubDevice, SubDeviceModelAdmin)
admin.site.register(LatestData, LatestDataAdmin)
admin.site.register(StationAccessGrant, StationAccessGrantAdmin)
admin.site.register(OfflineDevice, OfflineDeviceAdmin)
admin.site.register(OfflineAlertConfig, OfflineAlertConfigAdmin)
admin.site.register(MunicipalityAlertConfig, MunicipalityAlertConfigAdmin)
admin.site.register(MunicipalityAlertState, MunicipalityAlertStateAdmin)
