from django.db import models
from django.utils.translation import gettext_lazy as _
from .base import TemperatureSensor, TemperatureSensorHourly
from .kit import BaseSubDeviceTimeSeriesModel


class BaseTimeSeriesModel(BaseSubDeviceTimeSeriesModel):
    """
    fields:
    created_datetime
    status
    is_interpolated
    objects
    timescale
    """

    device_id = models.PositiveIntegerField(_("Device ID"))
    pk = models.CompositePrimaryKey(
        "created_datetime", "device_id", verbose_name=_("PK")
    )

    class Meta:
        abstract = True


# 3 minutes
class ParticleSensorModel(BaseTimeSeriesModel):
    pm10 = models.FloatField(_("PM10"))
    pm25 = models.FloatField(_("PM2.5"))

    class Meta:
        abstract = True


class GasAndParticleSensorModel(ParticleSensorModel):
    so2 = models.FloatField(_("SO2"))
    no2 = models.FloatField(_("NO2"))
    o3 = models.FloatField(_("O3"))
    co = models.FloatField(_("CO"))

    class Meta:
        abstract = True


# hourly
class ParticleSensorHourlyModel(ParticleSensorModel):
    pm10_min = models.FloatField(_("PM10_min"))
    pm10_max = models.FloatField(_("PM10_max"))
    pm25_min = models.FloatField(_("PM2.5_min"))
    pm25_max = models.FloatField(_("PM2.5_max"))

    class Meta:
        abstract = True


class GasAndParticleSensorHourlyModel(ParticleSensorModel):
    so2_min = models.FloatField(_("SO2_min"))
    so2_max = models.FloatField(_("SO2_max"))
    no2_min = models.FloatField(_("NO2_min"))
    no2_max = models.FloatField(_("NO2_max"))
    o3_min = models.FloatField(_("O3_min"))
    o3_max = models.FloatField(_("O3_max"))
    co_min = models.FloatField(_("CO_min"))
    co_max = models.FloatField(_("CO_max"))

    class Meta:
        abstract = True


class SAPA(GasAndParticleSensorModel, TemperatureSensor):

    class Meta:
        managed = False
        db_table = "device_sapa_tz"


class ESPS(ParticleSensorModel, TemperatureSensor):
    class Meta:
        managed = False
        db_table = "device_esps_tz"


class OSPM(ParticleSensorModel, TemperatureSensor):
    class Meta:
        managed = False
        db_table = "device_ospm_tz"


class SAPAHourly(GasAndParticleSensorHourlyModel, TemperatureSensorHourly):
    created_datetime = models.DateTimeField(_("Created Datetime"), db_column="hour")

    class Meta:
        managed = False
        db_table = "hourly_sapa_tz"


class SAPADaily(GasAndParticleSensorHourlyModel):
    created_datetime = models.DateTimeField(_("Created Datetime"), db_column="day")

    class Meta:
        managed = False
        db_table = "daily_sapa_tz"


class OSPMHourly(ParticleSensorHourlyModel, TemperatureSensorHourly):
    created_datetime = models.DateTimeField(_("Created Datetime"), db_column="hour")

    class Meta:
        managed = False
        db_table = "hourly_ospm_tz"


class OSPMDaily(ParticleSensorHourlyModel):
    created_datetime = models.DateTimeField(_("Created Datetime"), db_column="day")

    class Meta:
        managed = False
        db_table = "daily_particle_ospm_tz"


class ESPSHourly(ParticleSensorHourlyModel, TemperatureSensorHourly):
    created_datetime = models.DateTimeField(_("Created Datetime"), db_column="hour")

    class Meta:
        managed = False
        db_table = "hourly_esps_tz"


class ESPSDaily(ParticleSensorHourlyModel):
    created_datetime = models.DateTimeField(_("Created Datetime"), db_column="day")

    class Meta:
        managed = False
        db_table = "daily_particle_esps_tz"


class SATA2(BaseTimeSeriesModel, TemperatureSensor):
    solar_radiation = models.FloatField(_("Solar Radiation"))
    rain = models.FloatField(_("Rain"))
    snow = models.FloatField(_("Snow"))
    evaporation = models.FloatField(_("Evaporation"))
    wind_speed = models.FloatField(_("Wind Speed"))
    wind_direction = models.FloatField(_("Wind Direction"))
    soil_temperature = models.FloatField(_("Soil Temperature"))
    soil_moisture = models.FloatField(_("Soil Moisture"))

    class Meta:
        managed = False
        db_table = "device_sata2_tz"
        constraints = [
            models.UniqueConstraint(
                fields=["created_datetime", "device_id"], name="combination_sata2_pks"
            )
        ]


class SATA(GasAndParticleSensorModel, TemperatureSensor):
    pressure = models.FloatField(_("Pressure"))
    wind_speed = models.FloatField(_("Wind Speed"))
    wind_direction = models.FloatField(_("Wind Direction"))
    spl = models.FloatField(_("SPL"))
    tvoc = models.FloatField(_("TVOC"))

    class Meta:
        managed = False
        db_table = "device_sata_tz"
        constraints = [
            models.UniqueConstraint(
                fields=["created_datetime", "device_id"], name="combination_sata_pks"
            )
        ]


# class OSPM24h()
