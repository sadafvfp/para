from django.contrib import admin

# Register your models here.
from django.contrib import admin
from .models import *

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
class DeviceInfoAdmin(admin.ModelAdmin):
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
        "interpolate",
        "is_aqms",
        "aqms_id",
        "aqms_credentails",
        "user",
    )
    search_fields = ('device', 'device_id', 'stationName', 'is_opm','province','city','aqms_id',)
    list_filter = ('is_opm','interpolate','is_aqms',"aqms_credentails",'is_test','is_kit','device',)

class TrackAQMSAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "aqms_id",
        "lst",
        "datetime"

    )
    search_fields = ('aqms_id',"lst")

    
admin.site.register(DeviceInfo,DeviceInfoAdmin)
admin.site.register(Profile,ProfileAdmin)
admin.site.register(TrackAQMS,TrackAQMSAdmin)
