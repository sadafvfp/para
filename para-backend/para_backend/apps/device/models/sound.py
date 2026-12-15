from django.db import models
from django.utils.translation import gettext_lazy as _

from .base import BaseMainDeviceReading, TemperatureHumidityMixin


class OSPL(BaseMainDeviceReading, TemperatureHumidityMixin):
    leq = models.FloatField(_("LEQ"), null=True, blank=True)
    spl = models.FloatField(_("SPL"), null=True, blank=True)
    spl_min = models.FloatField(_("SPL Min"), null=True, blank=True)
    spl_max = models.FloatField(_("SPL Max"), null=True, blank=True)
    pressure = models.FloatField(_("Pressure"), null=True, blank=True)

    class Meta:
        managed = False
        db_table = "device_ospl"


class OSPLC1(BaseMainDeviceReading):
    rh = models.FloatField(null=True, blank=True, verbose_name=_("Relative Humidity"))
    laf = models.FloatField(null=True, blank=True, verbose_name=_("LAF"))
    las = models.FloatField(null=True, blank=True, verbose_name=_("LAS"))
    lcf = models.FloatField(null=True, blank=True, verbose_name=_("LCF"))
    lcs = models.FloatField(null=True, blank=True, verbose_name=_("LCS"))
    lzf = models.FloatField(null=True, blank=True, verbose_name=_("LZF"))
    lzs = models.FloatField(null=True, blank=True, verbose_name=_("LZS"))
    power = models.FloatField(null=True, blank=True, verbose_name=_("Power"))
    temp_inside = models.FloatField(
        null=True, blank=True, verbose_name=_("Inside Temperature")
    )
    temp_outside = models.FloatField(
        null=True, blank=True, verbose_name=_("Outside Temperature")
    )
    fleq_8h = models.FloatField(null=True, blank=True, verbose_name=_("FLEQ 8 hours"))
    laf_max = models.FloatField(null=True, blank=True, verbose_name=_("LAF Max"))
    laf_min = models.FloatField(null=True, blank=True, verbose_name=_("LAF Min"))
    las_max = models.FloatField(null=True, blank=True, verbose_name=_("LAS Max"))
    las_min = models.FloatField(null=True, blank=True, verbose_name=_("LAS Min"))
    laeq_t = models.FloatField(null=True, blank=True, verbose_name=_("LAEQ t"))
    la_peak = models.FloatField(null=True, blank=True, verbose_name=_("LA Peak"))
    lcf_max = models.FloatField(null=True, blank=True, verbose_name=_("LCF Max"))
    lcf_min = models.FloatField(null=True, blank=True, verbose_name=_("LCF Min"))
    lcs_max = models.FloatField(null=True, blank=True, verbose_name=_("LCS Max"))
    lcs_min = models.FloatField(null=True, blank=True, verbose_name=_("LCS Min"))
    lceq_t = models.FloatField(null=True, blank=True, verbose_name=_("LCEQ t"))
    lc_peak = models.FloatField(null=True, blank=True, verbose_name=_("LC Peak"))
    lzf_max = models.FloatField(null=True, blank=True, verbose_name=_("LZF Max"))
    lzf_min = models.FloatField(null=True, blank=True, verbose_name=_("LZF Min"))
    lzeq_t = models.FloatField(null=True, blank=True, verbose_name=_("LZEQ t"))
    lz_peak = models.FloatField(null=True, blank=True, verbose_name=_("LZ Peak"))
    lzs_min = models.FloatField(null=True, blank=True, verbose_name=_("LZS Min"))
    lzs_max = models.FloatField(null=True, blank=True, verbose_name=_("LZS Max"))
    rleq_8h = models.FloatField(null=True, blank=True, verbose_name=_("RLEQ 8 hours"))
    current = models.FloatField(null=True, blank=True, verbose_name=_("Current"))
    fleq_24h = models.FloatField(null=True, blank=True, verbose_name=_("FLEQ 24 hours"))
    rleq_24h = models.FloatField(null=True, blank=True, verbose_name=_("RLEQ 24 hours"))
    voltage = models.FloatField(null=True, blank=True, verbose_name=_("Voltage"))
    daily_idx = models.FloatField(null=True, blank=True, verbose_name=_("Daily Index"))
    night_idx = models.FloatField(null=True, blank=True, verbose_name=_("Night Index"))
    online_idx = models.FloatField(null=True, blank=True, verbose_name=_("Online Index"))
    pressure = models.FloatField(null=True, blank=True, verbose_name=_("Pressure"))

    class Meta:
        managed = False
        db_table = "device_osplc1"
