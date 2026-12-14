from django.db import models
from django.utils.translation import gettext_lazy as _
from slugify import slugify
from timescale.db.models.managers import TimescaleManager

from ...accounts.models import User


class DataStatus(models.IntegerChoices):
    PRODUCTION = 0, _("Production")
    TEST = 1, _("Test")
    SUSPICIOUS = 2, _("Suspicious")


class TemperatureSensor(models.Model):
    humidity = models.FloatField(_("Humidity"))
    temperature = models.FloatField(_("Temperature"))

    class Meta:
        abstract = True


class TemperatureSensorHourly(TemperatureSensor):
    temperature_min = models.FloatField(_("Temperature_min"))
    temperature_max = models.FloatField(_("Temperature_max"))

    class Meta:
        abstract = True


class DeviceStatus(models.IntegerChoices):
    PRODUCTION = 0, "Production"
    TEST = 1, "Test"
    DEACTIVATED = 2, "Deactivated"


class BaseDevice(models.Model):
    status = models.PositiveSmallIntegerField(
        choices=DeviceStatus, default=DeviceStatus.TEST
    )
    forwards_to_municipality = models.BooleanField(default=False)
    interpolate = models.BooleanField(default=True)
    calibration_factors = models.JSONField(
        _("Calibration Factors"),
        null=True,
        blank=True,
    )
    user = models.ManyToManyField(User, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        abstract = True


# class BaseDeviceType(models.Model):
#     name = models.CharField(_("Name"), max_length=150, unique=True)
#     commercial_name = models.CharField(
#         _("Commercial Name"), max_length=150, null=True, blank=True
#     )

#     class Meta:
#         abstract = True

#     def __str__(self):
#         return f"{self.name}"
