from io import BytesIO

import xlsxwriter
from django import forms
from django.contrib import admin
from django.http import HttpResponse
from django.template.response import TemplateResponse

from .models import Device, OfflineDevice, SubDevice


def export_as_excel(modeladmin, request, queryset):
    model = modeladmin.model
    if "apply" in request.POST:
        selected_fields = request.POST.getlist("columns")
        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        worksheet = workbook.add_worksheet()

        header_format = workbook.add_format({"bold": True, "bg_color": "#D9E1F2"})
        field_labels = {f.name: str(f.verbose_name) for f in model._meta.fields}

        for col_idx, field in enumerate(selected_fields):
            label = field_labels.get(field, field)
            worksheet.write(0, col_idx, label, header_format)

        for row_idx, obj in enumerate(queryset, start=1):
            for col_idx, field in enumerate(selected_fields):
                value = getattr(obj, field, "")
                worksheet.write(row_idx, col_idx, str(value))

        workbook.close()
        output.seek(0)

        response = HttpResponse(
            output.read(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = 'attachment; filename="export.xlsx"'
        return response

    all_fields = [f.name for f in modeladmin.model._meta.fields]
    return TemplateResponse(
        request,
        "admin/export_columns.html",
        {
            "queryset": queryset,
            "fields": all_fields,
            "action_name": "export_as_excel",
            "opts": modeladmin.model._meta,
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


class OfflineDeviceAdmin(admin.ModelAdmin):
    list_display = ("id", "device", "sub_device", "start_date", "end_date", "notified_admin", "num_sms")
    list_filter = ("notified_admin",)


admin.site.register(Device, DeviceModelAdmin)
admin.site.register(SubDevice, SubDeviceModelAdmin)
admin.site.register(OfflineDevice, OfflineDeviceAdmin)
