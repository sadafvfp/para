from django.db import models
from django.utils.translation import gettext_lazy as _
from . import BaseTimeSeriesModel


class OPSGA(BaseTimeSeriesModel):
    co = models.FloatField(_("CO"), null=True)
    no = models.FloatField(_("NO"), null=True)
    no2 = models.FloatField(_("NO2"), null=True)
    so2 = models.FloatField(_("SO2"), null=True)
    flow = models.FloatField(_("Flow"), null=True)
    o2 = models.FloatField(_("O2"), null=True)
    h2s = models.FloatField(_("H2S"), null=True)
    dust = models.FloatField(_("Dust"), null=True)
    temperature = models.FloatField(_("Temperature"), null=True)
    pressure = models.FloatField(_("Ambient Pressure"), null=True)

    class Meta:
        managed = False
        db_table = "device_opsga"
        constraints = [
            models.UniqueConstraint(
                fields=["created_datetime", "device_id"], name="combination_opsga_pks"
            )
        ]
