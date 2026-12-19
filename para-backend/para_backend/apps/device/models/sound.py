from django.db import models
from django.utils.translation import gettext_lazy as _

from .base import (
    BaseAggregateReading,
    BaseMainDeviceReading,
    TemperatureHumidityAggMixin,
    TemperatureHumidityMixin,
)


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


# ---------------------------------------------------------------------------
# Sound continuous aggregate & daily Ldn models (unmanaged views)
# ---------------------------------------------------------------------------


class OSPLThirtyMin(BaseAggregateReading, TemperatureHumidityAggMixin):
    """30-minute online sound index (LAeq,30min)."""

    created_datetime = models.DateTimeField(_("Bucket"), db_column="bucket")
    leq = models.FloatField(_("LEQ (30m)"), null=True, blank=True)
    leq_count = models.IntegerField(_("LEQ Count"), null=True, blank=True)
    leq_min = models.FloatField(_("LEQ Min"), null=True, blank=True)
    leq_max = models.FloatField(_("LEQ Max"), null=True, blank=True)
    pressure = models.FloatField(_("Pressure"), null=True, blank=True)
    pk = models.CompositePrimaryKey("created_datetime", "device_id")

    class Meta:
        managed = False
        db_table = "thirty_min_ospl"


class OSPLHourly(BaseAggregateReading, TemperatureHumidityAggMixin):
    """1-hour OSPL sound aggregate (hierarchical on top of thirty_min_ospl)."""

    created_datetime = models.DateTimeField(_("Hour"), db_column="hour")
    leq = models.FloatField(_("LEQ (1h)"), null=True, blank=True)
    leq_min = models.FloatField(_("LEQ Min"), null=True, blank=True)
    leq_max = models.FloatField(_("LEQ Max"), null=True, blank=True)
    pressure = models.FloatField(_("Pressure"), null=True, blank=True)
    pk = models.CompositePrimaryKey("created_datetime", "device_id")

    class Meta:
        managed = False
        db_table = "hourly_ospl"


class _OSPLPeriodBase(BaseAggregateReading):
    created_datetime = models.DateTimeField(_("Day"), db_column="day")
    leq = models.FloatField(_("LEQ"), null=True, blank=True)
    leq_min = models.FloatField(_("LEQ Min"), null=True, blank=True)
    leq_max = models.FloatField(_("LEQ Max"), null=True, blank=True)
    leq_count = models.IntegerField(_("LEQ Count"), null=True, blank=True)
    humidity = models.FloatField(_("Humidity Sum"), null=True, blank=True)
    humidity_count = models.IntegerField(_("Humidity Count"), null=True, blank=True)
    pressure = models.FloatField(_("Pressure Sum"), null=True, blank=True)
    pressure_count = models.IntegerField(_("Pressure Count"), null=True, blank=True)
    temperature_min = models.FloatField(_("Minimum Temperature"), null=True, blank=True)
    temperature_max = models.FloatField(_("Maximum Temperature"), null=True, blank=True)

    class Meta:
        abstract = True


class OSPLDaytime(_OSPLPeriodBase):
    """Daytime (07:00 -> 22:00) sound aggregate labeled at 00:00+03:30."""

    pk = models.CompositePrimaryKey("created_datetime", "device_id")

    class Meta:
        managed = False
        db_table = "daytime_leq"


class OSPLNighttime(_OSPLPeriodBase):
    """Nighttime (22:00 -> 07:00) sound aggregate labeled at 22:00+03:30."""

    pk = models.CompositePrimaryKey("created_datetime", "device_id")

    class Meta:
        managed = False
        db_table = "nighttime_leq"


class OSPLDaily(BaseAggregateReading):
    """Daily Day-Night Sound Level (Ldn) combining daytime (15h) and nighttime (9h + 10 dB)."""

    created_datetime = models.DateTimeField(_("Day"), db_column="day")
    leq = models.FloatField(_("Daily Ldn"), null=True, blank=True)
    daytime_leq = models.FloatField(_("Daytime LEQ"), null=True, blank=True)
    nighttime_leq = models.FloatField(_("Nighttime LEQ"), null=True, blank=True)
    leq_min = models.FloatField(_("LEQ Min"), null=True, blank=True)
    leq_max = models.FloatField(_("LEQ Max"), null=True, blank=True)
    humidity = models.FloatField(_("Humidity"), null=True, blank=True)
    pressure = models.FloatField(_("Pressure"), null=True, blank=True)
    temperature_min = models.FloatField(_("Minimum Temperature"), null=True, blank=True)
    temperature_max = models.FloatField(_("Maximum Temperature"), null=True, blank=True)
    pk = models.CompositePrimaryKey("created_datetime", "device_id")

    class Meta:
        managed = False
        db_table = "daily_leq"
