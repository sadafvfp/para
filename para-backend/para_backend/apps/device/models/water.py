from django.db import models
from django.utils.translation import gettext_lazy as _

from .base import BaseMainDeviceReading


class PHmeter(BaseMainDeviceReading):
    ph = models.FloatField(_("pH"), null=True, blank=True)
    ph_min = models.FloatField(_("pH Min"), null=True, blank=True)
    ph_max = models.FloatField(_("pH Max"), null=True, blank=True)
    ph_avg = models.FloatField(_("pH Avg"), null=True, blank=True)
    temperature = models.FloatField(_("Temperature"), null=True, blank=True)
    temperature_avg = models.FloatField(_("Temperature Avg"), null=True, blank=True)
    temperature_min = models.FloatField(_("Temperature Min"), null=True, blank=True)
    temperature_max = models.FloatField(_("Temperature Max"), null=True, blank=True)

    class Meta:
        managed = False
        db_table = "device_phmeter"
