from django.contrib import admin
from django.http import HttpResponse
from django.template.response import TemplateResponse
import xlsxwriter
from io import BytesIO
# Register your models here.

from .models import *

def get_field_value(obj, field_path):
    """Resolve a value, supporting dotted paths like 'author__name'."""
    value = obj
    for part in field_path.split('__'):
        if value is None:
            return ''
        value = getattr(value, part, '')
    return '' if value is None else str(value)


def get_verbose_name(model, field_path):
    """Resolve a human-readable label for a (possibly dotted) field path."""
    parts = field_path.split('__')
    current_model = model
    labels = []
    for part in parts:
        try:
            field = current_model._meta.get_field(part)
        except Exception:
            labels.append(part)
            continue
        labels.append(str(field.verbose_name))
        if field.is_relation and field.related_model:
            current_model = field.related_model
    return " → ".join(labels)


class ExcelExportMixin:
    """
    Mixin for ModelAdmin that adds an 'Export selected as Excel' action
    with a column-selection step.

    Optional attributes on the ModelAdmin:
      - export_fields: list of field names/paths to offer (defaults to model fields)
      - export_default_fields: list of field names checked by default (defaults to all offered)
      - export_exclude_fields: list of field names to hide entirely
    """

    actions = ["export_as_excel"]

    def export_as_excel(self, request, queryset):
        model = self.model

        if 'apply' in request.POST:
            selected_fields = request.POST.getlist('columns')
            if not selected_fields:
                self.message_user(request, "No columns were selected.", level='error')
                return None

            output = BytesIO()
            workbook = xlsxwriter.Workbook(output, {'in_memory': True})
            worksheet = workbook.add_worksheet()

            header_format = workbook.add_format({
                'bold': True,
                'bg_color': '#D9E1F2',
                'border': 1,
            })
            cell_format = workbook.add_format({'border': 1})

            # Headers
            for col_idx, field in enumerate(selected_fields):
                label = get_verbose_name(model, field)
                worksheet.write(0, col_idx, label, header_format)
                worksheet.set_column(col_idx, col_idx, max(15, len(label) + 5))

            # Rows
            for row_idx, obj in enumerate(queryset, start=1):
                for col_idx, field in enumerate(selected_fields):
                    value = get_field_value(obj, field)
                    worksheet.write(row_idx, col_idx, value, cell_format)

            worksheet.freeze_panes(1, 0)
            worksheet.autofilter(0, 0, len(queryset), len(selected_fields) - 1)

            workbook.close()
            output.seek(0)

            response = HttpResponse(
                output.read(),
                content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            )
            filename = f"{model._meta.verbose_name_plural}_export.xlsx".replace(" ", "_")
            response['Content-Disposition'] = f'attachment; filename="{filename}"'
            return response

        # --- Intermediate column-selection page ---
        export_fields = getattr(
            self, 'export_fields',
            [f.name for f in model._meta.fields]
        )
        exclude_fields = getattr(self, 'export_exclude_fields', [])
        export_fields = [f for f in export_fields if f not in exclude_fields]

        default_fields = getattr(self, 'export_default_fields', export_fields)

        fields_with_labels = [
            (field, get_verbose_name(model, field)) for field in export_fields
        ]

        selected_ids = request.POST.getlist('_selected_action')

        return TemplateResponse(
            request,
            "admin/export_columns.html",
            {
                "fields": fields_with_labels,
                "default_fields": default_fields,
                "action_name": "export_as_excel",
                "selected_ids": selected_ids,
                "opts": model._meta,
                "title": f"Export {model._meta.verbose_name_plural}",
            },
        )
    export_as_excel.short_description = "Export selected as Excel"
# export_as_excel.short_description = "Export selected as Excel"
# Register your models here.
class ProfileAdmin(admin.ModelAdmin):
    list_display=(
        "id",
        "is_company_member",
        "user",
        "get_devices"
    )

class SAPADataAdmin(admin.ModelAdmin):
    list_display = (
        "idStation",
        "province",
        "city",
        "device",
        "stationName",
        "created_datetime",
        "AQI",
        "aqi",
        "no2",
        "so2",
        "o3",
        "co",
        "pm10",
        "pm25",
        "mainPollutant",
        "humidity",
        "temperature",
        "COAQI",
        "O3AQI",
        "NO2AQI",
        "SO2AQI",
        "PM25AQI",
        "PM10AQI",
        "longitude",
        "latitude",
        "routeUrl",
    )


class ESPSDataAdmin(admin.ModelAdmin):
    list_display = (
        "idStation",
        "province",
        "city",
        "device",
        "stationName",
        "created_datetime",
        "AQI",
        "aqi",
        "pm10",
        "pm25",
        "mainPollutant",
        "pressure",
        "humidity",
        "temperature",
        "PM25AQI",
        "PM10AQI",
        "longitude",
        "latitude",
        "routeUrl",
    )


class OSPMDataAdmin(admin.ModelAdmin):
    list_display = (
        "idStation",
        "province",
        "city",
        "device",
        "stationName",
        "created_datetime",
        "AQI",
        "aqi",
        "pm10",
        "pm25",
        "mainPollutant",
        "humidity",
        "temperature",
        "PM25AQI",
        "PM10AQI",
        "longitude",
        "latitude",
        "routeUrl",
    )

class SATADataAdmin(admin.ModelAdmin):
    list_display = (
        "idStation",
        "province",
        "city",
        "device",
        "stationName",
        "created_datetime",
        "display_datetime",
        "AQI",
        "aqi",
        "no2",
        "so2",
        "o3",
        "co",
        "pm10",
        "pm25",
        "mainPollutant",
        "humidity",
        "temperature",
        "windDirection",
        "windSpeed",
        "tvoc",
        "noise",
        "pressure",
        "COAQI",
        "O3AQI",
        "NO2AQI",
        "SO2AQI",
        "PM25AQI",
        "PM10AQI",
        "longitude",
        "latitude",
        "routeUrl",
    )

class OPSGADataAdmin(admin.ModelAdmin):
    list_display = (
        "idStation",
        "province",
        "city",
        "stationName",
        "created_datetime",
        "display_datetime",
        "co",
        "no",
        "no2",
        "so2",
        "flow",
        "device",
        "longitude",
        "latitude",
        "routeUrl",
    )
class DeviceInfoAdmin(ExcelExportMixin,admin.ModelAdmin):
    # actions = [export_as_excel]
    list_display = (
        "device",
        "device_id",
        "stationName",
        "province",
        "city",
        "longitude",
        "latitude",
        "slug",
        "is_test",
        "is_kit",
        "is_opm",
        "is_aqms",
        "is_aqms_pending",
        "is_active",
        "interpolate",
        "aqms_id",
        "aqms_credentails",
        "user",
        
    )
    search_fields = ('device', 'device_id', 'stationName', 'is_opm','province','city','aqms_id',)
    list_filter = ('is_opm','interpolate','is_aqms',"is_aqms_pending","aqms_credentails",'is_test','is_kit','device',"is_active")
    export_default_fields = ['province', 'city', 'stationName','latitude','longitude']


class TrackAQMSAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "aqms_id",
        "lst",
        "datetime"

    )
    search_fields = ('aqms_id',"lst")

class WeightingFactorsAdmin(admin.ModelAdmin):
    list_display = (
        "device",
        "pm10",
        "pm25",
        "so2",
        "no2",
        "o3",
        "co",
       
    )
    autocomplete_fields = ['device']
    search_fields = ('device',  'pm10', 'pm25', 'so2','no2','o3','co',)
    

    
admin.site.register(DeviceInfo,DeviceInfoAdmin)
admin.site.register(Profile,ProfileAdmin)
admin.site.register(TrackAQMS,TrackAQMSAdmin)
admin.site.register(WeightingFactors,WeightingFactorsAdmin)
