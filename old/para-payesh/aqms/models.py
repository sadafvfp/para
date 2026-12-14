from django.db import models


class AQMSStation(models.Model):
    station_name = models.CharField(max_length=500)
    state_name = models.CharField(max_length=500)
    station_name_en = models.CharField(max_length=500)
    state_name_en = models.CharField(max_length=500)
    device_id = models.IntegerField(null=True, default=10000)
    is_company_owned = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["station_name", "state_name"], name="unique_station_state"
            )
        ]
        db_table = "aqms_station"
        


class AQMSBaseMeasurement(models.Model):
    pk = models.CompositePrimaryKey("created_datetime", "station")
    created_datetime = models.DateTimeField()
    station = models.ForeignKey(AQMSStation, on_delete=models.PROTECT)
    pm10_aqi = models.FloatField(null=True, blank=True)
    pm25_aqi = models.FloatField(null=True, blank=True)
    so2_aqi = models.FloatField(null=True, blank=True)
    no2_aqi = models.FloatField(null=True, blank=True)
    o3_aqi = models.FloatField(null=True, blank=True)
    co_aqi = models.FloatField(null=True, blank=True)
    aqi =models.FloatField(null=True, blank=True) 
    pollutant = models.CharField(max_length=500,blank=True)

    class Meta:
        abstract = True


class Measurement12h(AQMSBaseMeasurement):
    class Meta:
        managed = False
        db_table = "device_aqms12"


class Measurement24h(AQMSBaseMeasurement):
    class Meta:
        managed = False
        db_table = "device_aqms24"
