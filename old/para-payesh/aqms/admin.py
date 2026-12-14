
from django.contrib import admin

from .models import *

class AQMSStationAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "device_id",
        "is_company_owned",
        "station_name",
        "state_name",
        "station_name_en",
        "state_name_en",
        
    ]
    search_fields = [
        "id",
        "device_id",
        "station_name",
        "state_name",
        "station_name_en",
        "state_name_en",
        
    ]
    list_filter = ["is_company_owned"]


admin.site.register(AQMSStation, AQMSStationAdmin)