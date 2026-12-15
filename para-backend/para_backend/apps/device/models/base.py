from django.db import models
from django.utils.translation import gettext_lazy as _
from timescale.db.models.managers import TimescaleManager

from ...accounts.models import User
from ..validators import validate_calibration_factors
from .enums import DataStatus, DeviceStatus, DeviceType


class BaseDevice(models.Model):
    status = models.PositiveSmallIntegerField(
        choices=DeviceStatus.choices,
        default=DeviceStatus.TEST,
    )
    forwards_to_municipality = models.BooleanField(default=False)
    interpolate = models.BooleanField(default=True)
    calibration_factors = models.JSONField(
        _("Calibration Factors"),
        null=True,
        blank=True,
        validators=[validate_calibration_factors],
    )
    user = models.ManyToManyField(User, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        abstract = True


class BaseTimeSeriesReading(models.Model):
    """Common metadata for all raw 3-minute historical hypertables."""

    created_datetime = models.DateTimeField(_("Created Datetime"))
    status = models.PositiveSmallIntegerField(
        _("Status Flag"),
        choices=DataStatus.choices,
        default=DataStatus.PRODUCTION,
    )
    error_code = models.PositiveSmallIntegerField(
        _("Error Code"),
        null=True,
        blank=True,
        default=None,
    )
    is_interpolated = models.BooleanField(_("Is Interpolated"), default=False)

    objects = models.Manager()
    timescale = TimescaleManager()

    class Meta:
        abstract = True


class BaseMainDeviceReading(BaseTimeSeriesReading):
    """Raw historical reading owned by a main device (plain device_id, no FK)."""

    device_id = models.PositiveIntegerField(_("Device ID"))
    pk = models.CompositePrimaryKey(
        "created_datetime", "device_id", verbose_name=_("PK")
    )

    class Meta:
        abstract = True


class BaseSubDeviceReading(BaseTimeSeriesReading):
    """
    Raw historical reading owned by a sub-device.
    Stores plain (parent_device_id, parent_device_type) without a relational FK so
    historical station attribution stays immutable and TimescaleDB compression works cleanly.
    """

    parent_device_id = models.PositiveIntegerField(_("Parent Device ID"))
    parent_device_type = models.CharField(
        _("Parent Device Type"),
        max_length=20,
        choices=DeviceType.choices,
    )
    pk = models.CompositePrimaryKey(
        "created_datetime",
        "parent_device_type",
        "parent_device_id",
        verbose_name=_("PK"),
    )

    class Meta:
        abstract = True


class BaseAggregateReading(models.Model):
    """Base for TimescaleDB continuous aggregate views (no raw status/error_code/is_interpolated)."""

    device_id = models.PositiveIntegerField(_("Device ID"))

    objects = models.Manager()
    timescale = TimescaleManager()

    class Meta:
        abstract = True


class TemperatureHumidityMixin(models.Model):
    humidity = models.FloatField(_("Humidity"), null=True, blank=True)
    temperature = models.FloatField(_("Temperature"), null=True, blank=True)

    class Meta:
        abstract = True


class TemperatureHumidityAggMixin(TemperatureHumidityMixin):
    temperature_min = models.FloatField(_("Temperature Min"), null=True, blank=True)
    temperature_max = models.FloatField(_("Temperature Max"), null=True, blank=True)

    class Meta:
        abstract = True


class FlowMixin(models.Model):
    """Air and stack flow rate sensor field."""

    flow = models.FloatField(_("Flow"), null=True, blank=True)

    class Meta:
        abstract = True


class ParticleMixin(models.Model):
    pm10 = models.FloatField(_("PM10"), null=True, blank=True)
    pm25 = models.FloatField(_("PM2.5"), null=True, blank=True)

    class Meta:
        abstract = True


class ParticleAggMixin(ParticleMixin):
    pm10_min = models.FloatField(_("PM10 Min"), null=True, blank=True)
    pm10_max = models.FloatField(_("PM10 Max"), null=True, blank=True)
    pm25_min = models.FloatField(_("PM2.5 Min"), null=True, blank=True)
    pm25_max = models.FloatField(_("PM2.5 Max"), null=True, blank=True)

    class Meta:
        abstract = True


class GasMixin(models.Model):
    so2 = models.FloatField(_("SO2"), null=True, blank=True)
    no2 = models.FloatField(_("NO2"), null=True, blank=True)
    o3 = models.FloatField(_("O3"), null=True, blank=True)
    co = models.FloatField(_("CO"), null=True, blank=True)

    class Meta:
        abstract = True


class GasAggMixin(GasMixin):
    so2_min = models.FloatField(_("SO2 Min"), null=True, blank=True)
    so2_max = models.FloatField(_("SO2 Max"), null=True, blank=True)
    no2_min = models.FloatField(_("NO2 Min"), null=True, blank=True)
    no2_max = models.FloatField(_("NO2 Max"), null=True, blank=True)
    o3_min = models.FloatField(_("O3 Min"), null=True, blank=True)
    o3_max = models.FloatField(_("O3 Max"), null=True, blank=True)
    co_min = models.FloatField(_("CO Min"), null=True, blank=True)
    co_max = models.FloatField(_("CO Max"), null=True, blank=True)

    class Meta:
        abstract = True


# Backward-compatible aliases
TemperatureSensor = TemperatureHumidityMixin
TemperatureSensorHourly = TemperatureHumidityAggMixin
BaseTimeSeriesModel = BaseMainDeviceReading
BaseSubDeviceTimeSeriesModel = BaseTimeSeriesReading
