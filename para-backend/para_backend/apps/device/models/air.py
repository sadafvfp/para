from django.db import models
from django.utils.translation import gettext_lazy as _

from .base import (
    BaseAggregateReading,
    BaseMainDeviceReading,
    FlowMixin,
    GasAggMixin,
    GasMixin,
    ParticleAggMixin,
    ParticleMixin,
    TemperatureHumidityAggMixin,
    TemperatureHumidityMixin,
)


class SAPA(BaseMainDeviceReading, ParticleMixin, GasMixin, TemperatureHumidityMixin, FlowMixin):
    class Meta:
        managed = False
        db_table = "device_sapa"


class ESPS(BaseMainDeviceReading, ParticleMixin, TemperatureHumidityMixin, FlowMixin):
    class Meta:
        managed = False
        db_table = "device_esps"


class OSPM(BaseMainDeviceReading, ParticleMixin, TemperatureHumidityMixin, FlowMixin):
    class Meta:
        managed = False
        db_table = "device_ospm"


class SATA(BaseMainDeviceReading, ParticleMixin, GasMixin, TemperatureHumidityMixin, FlowMixin):
    pressure = models.FloatField(_("Pressure"), null=True, blank=True)
    wind_speed = models.FloatField(_("Wind Speed"), null=True, blank=True)
    wind_direction = models.FloatField(_("Wind Direction"), null=True, blank=True)
    spl = models.FloatField(_("SPL"), null=True, blank=True)
    tvoc = models.FloatField(_("TVOC"), null=True, blank=True)

    class Meta:
        managed = False
        db_table = "device_sata"


class SATA2(BaseMainDeviceReading, TemperatureHumidityMixin):
    solar_radiation = models.FloatField(_("Solar Radiation"), null=True, blank=True)
    rain = models.FloatField(_("Rain"), null=True, blank=True)
    snow = models.FloatField(_("Snow"), null=True, blank=True)
    evaporation = models.FloatField(_("Evaporation"), null=True, blank=True)
    wind_speed = models.FloatField(_("Wind Speed"), null=True, blank=True)
    wind_direction = models.FloatField(_("Wind Direction"), null=True, blank=True)
    soil_temperature = models.FloatField(_("Soil Temperature"), null=True, blank=True)
    soil_moisture = models.FloatField(_("Soil Moisture"), null=True, blank=True)

    class Meta:
        managed = False
        db_table = "device_sata2"


# Continuous aggregate models (no status / error_code / is_interpolated columns)
class SAPAHourly(
    BaseAggregateReading, ParticleAggMixin, GasAggMixin, TemperatureHumidityAggMixin
):
    created_datetime = models.DateTimeField(_("Created Datetime"), db_column="hour")
    pk = models.CompositePrimaryKey("created_datetime", "device_id")

    class Meta:
        managed = False
        db_table = "hourly_sapa"


class SAPADaily(BaseAggregateReading, ParticleAggMixin, GasAggMixin):
    created_datetime = models.DateTimeField(_("Created Datetime"), db_column="day")
    pk = models.CompositePrimaryKey("created_datetime", "device_id")

    class Meta:
        managed = False
        db_table = "daily_sapa"


class OSPMHourly(BaseAggregateReading, ParticleAggMixin, TemperatureHumidityAggMixin):
    created_datetime = models.DateTimeField(_("Created Datetime"), db_column="hour")
    pk = models.CompositePrimaryKey("created_datetime", "device_id")

    class Meta:
        managed = False
        db_table = "hourly_ospm"


class OSPMDaily(BaseAggregateReading, ParticleAggMixin):
    created_datetime = models.DateTimeField(_("Created Datetime"), db_column="day")
    pk = models.CompositePrimaryKey("created_datetime", "device_id")

    class Meta:
        managed = False
        db_table = "daily_ospm"


class ESPSHourly(BaseAggregateReading, ParticleAggMixin, TemperatureHumidityAggMixin):
    created_datetime = models.DateTimeField(_("Created Datetime"), db_column="hour")
    pk = models.CompositePrimaryKey("created_datetime", "device_id")

    class Meta:
        managed = False
        db_table = "hourly_esps"


class ESPSDaily(BaseAggregateReading, ParticleAggMixin):
    created_datetime = models.DateTimeField(_("Created Datetime"), db_column="day")
    pk = models.CompositePrimaryKey("created_datetime", "device_id")

    class Meta:
        managed = False
        db_table = "daily_esps"
