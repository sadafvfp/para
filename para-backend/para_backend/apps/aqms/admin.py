from django.contrib import admin

# Register your models here.
from .models import *

admin.site.register(Info)
admin.site.register(Credential)
admin.site.register(HourlyQueue)
admin.site.register(AuthLog)
admin.site.register(InsertLog)


class AQMSStationAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "device_id",
        "station_name",
        "state_name",
        "station_name_en",
        "state_name_en",
    ]


admin.site.register(AQMSStation, AQMSStationAdmin)
