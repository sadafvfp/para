from django.db import models
from django.utils.translation import gettext_lazy as _

from .base import BaseSubDeviceReading


class MultiGas(BaseSubDeviceReading):
    nh3 = models.FloatField(_("NH3"), null=True, blank=True)
    voc = models.FloatField(_("VOC"), null=True, blank=True)

    class Meta:
        db_table = "device_multigas"
        managed = False


class Kit(BaseSubDeviceReading):
    spl = models.FloatField(_("SPL"), null=True, blank=True)
    voc = models.FloatField(_("VOC"), null=True, blank=True)
    pressure = models.FloatField(_("Pressure"), null=True, blank=True)

    class Meta:
        db_table = "device_kit"
        managed = False
