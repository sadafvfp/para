from django.db import models
from django.utils.translation import gettext_lazy as _

from .base import BaseMainDeviceReading, FlowMixin


class OPSGA(BaseMainDeviceReading, FlowMixin):
    co = models.FloatField(_("CO"), null=True, blank=True)
    no = models.FloatField(_("NO"), null=True, blank=True)
    no2 = models.FloatField(_("NO2"), null=True, blank=True)
    so2 = models.FloatField(_("SO2"), null=True, blank=True)
    o2 = models.FloatField(_("O2"), null=True, blank=True)
    h2s = models.FloatField(_("H2S"), null=True, blank=True)
    dust = models.FloatField(_("Dust"), null=True, blank=True)
    temperature = models.FloatField(_("Temperature"), null=True, blank=True)
    pressure = models.FloatField(_("Ambient Pressure"), null=True, blank=True)

    class Meta:
        managed = False
        db_table = "device_opsga"
