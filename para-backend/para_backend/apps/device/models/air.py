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
from .enums import DeviceType


class SAPA(
    BaseMainDeviceReading, ParticleMixin, GasMixin, TemperatureHumidityMixin, FlowMixin
):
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


class SATA(
    BaseMainDeviceReading, ParticleMixin, GasMixin, TemperatureHumidityMixin, FlowMixin
):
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


# ---------------------------------------------------------------------------
# Continuous aggregate & daily EPA concentration models (unmanaged views)
# ---------------------------------------------------------------------------


class SAPAHourly(
    BaseAggregateReading, ParticleAggMixin, GasAggMixin, TemperatureHumidityAggMixin
):
    created_datetime = models.DateTimeField(_("Created Datetime"), db_column="hour")
    pk = models.CompositePrimaryKey("created_datetime", "device_id")

    class Meta:
        managed = False
        db_table = "hourly_sapa"


class SATAHourly(
    BaseAggregateReading, ParticleAggMixin, GasAggMixin, TemperatureHumidityAggMixin
):
    created_datetime = models.DateTimeField(_("Created Datetime"), db_column="hour")
    pressure = models.FloatField(_("Pressure"), null=True, blank=True)
    wind_speed = models.FloatField(_("Wind Speed"), null=True, blank=True)
    wind_direction = models.FloatField(_("Wind Direction"), null=True, blank=True)
    spl = models.FloatField(_("SPL"), null=True, blank=True)
    tvoc = models.FloatField(_("TVOC"), null=True, blank=True)
    pk = models.CompositePrimaryKey("created_datetime", "device_id")

    class Meta:
        managed = False
        db_table = "hourly_sata"


class OSPMHourly(BaseAggregateReading, ParticleAggMixin, TemperatureHumidityAggMixin):
    created_datetime = models.DateTimeField(_("Created Datetime"), db_column="hour")
    pk = models.CompositePrimaryKey("created_datetime", "device_id")

    class Meta:
        managed = False
        db_table = "hourly_ospm"


class ESPSHourly(BaseAggregateReading, ParticleAggMixin, TemperatureHumidityAggMixin):
    created_datetime = models.DateTimeField(_("Created Datetime"), db_column="hour")
    pk = models.CompositePrimaryKey("created_datetime", "device_id")

    class Meta:
        managed = False
        db_table = "hourly_esps"


class _EPAGasParticleConcentrationsMixin(models.Model):
    """EPA 24-hour AQI concentrations (shared by Daily and Rolling 24h views)."""

    pm10 = models.FloatField(_("PM10 (24h)"), null=True, blank=True)
    pm25 = models.FloatField(_("PM2.5 (24h)"), null=True, blank=True)
    so2_24h = models.FloatField(_("SO2 (24h)"), null=True, blank=True)
    so2_1h = models.FloatField(_("SO2 (1h max)"), null=True, blank=True)
    no2 = models.FloatField(_("NO2 (1h max)"), null=True, blank=True)
    co = models.FloatField(_("CO (8h rolling max)"), null=True, blank=True)
    o3_8h = models.FloatField(_("O3 (8h rolling max)"), null=True, blank=True)
    o3_1h = models.FloatField(_("O3 (1h max)"), null=True, blank=True)

    class Meta:
        abstract = True


class _EPAParticle24hConcentrationsMixin(models.Model):
    """EPA 24-hour particle concentrations with valid-hour counts."""

    pm10 = models.FloatField(_("PM10 (24h)"), null=True, blank=True)
    pm10_count = models.IntegerField(_("PM10 Valid Hours"), null=True, blank=True)
    pm25 = models.FloatField(_("PM2.5 (24h)"), null=True, blank=True)
    pm25_count = models.IntegerField(_("PM2.5 Valid Hours"), null=True, blank=True)

    class Meta:
        abstract = True


class SAPADaily(BaseAggregateReading, _EPAGasParticleConcentrationsMixin):
    created_datetime = models.DateTimeField(_("Created Datetime"), db_column="day")
    pk = models.CompositePrimaryKey("created_datetime", "device_id")

    class Meta:
        managed = False
        db_table = "daily_sapa"


class SATADaily(BaseAggregateReading, _EPAGasParticleConcentrationsMixin):
    created_datetime = models.DateTimeField(_("Created Datetime"), db_column="day")
    pk = models.CompositePrimaryKey("created_datetime", "device_id")

    class Meta:
        managed = False
        db_table = "daily_sata"


class OSPMDaily(BaseAggregateReading, _EPAParticle24hConcentrationsMixin):
    created_datetime = models.DateTimeField(_("Created Datetime"), db_column="day")
    pk = models.CompositePrimaryKey("created_datetime", "device_id")

    class Meta:
        managed = False
        db_table = "daily_ospm"


class ESPSDaily(BaseAggregateReading, _EPAParticle24hConcentrationsMixin):
    created_datetime = models.DateTimeField(_("Created Datetime"), db_column="day")
    pk = models.CompositePrimaryKey("created_datetime", "device_id")

    class Meta:
        managed = False
        db_table = "daily_esps"


class _BaseAirRollingHypertable(
    BaseAggregateReading, _EPAGasParticleConcentrationsMixin
):
    """Shared base for unified EPA rolling air hypertables (device_air12 / device_air24)."""

    created_datetime = models.DateTimeField(_("Created Datetime"))
    device_type = models.CharField(
        _("Device Type"),
        max_length=20,
        choices=DeviceType.choices,
    )
    pk = models.CompositePrimaryKey("created_datetime", "device_type", "device_id")

    class Meta:
        abstract = True


class AirNowCast(_BaseAirRollingHypertable):
    """Hourly EPA 12-hour NowCast hypertable across all air devices (device_air12)."""

    class Meta:
        managed = False
        db_table = "device_air12"


class AirRolling24h(_BaseAirRollingHypertable):
    """Hourly EPA 24-hour rolling average hypertable across all air devices (device_air24)."""

    class Meta:
        managed = False
        db_table = "device_air24"
