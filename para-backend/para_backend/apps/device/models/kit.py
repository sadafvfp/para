from django.db import models
from django.utils.translation import gettext_lazy as _
from timescale.db.models.managers import TimescaleManager


from .info import SubDevice
from .base import DataStatus


class BaseSubDeviceTimeSeriesModel(models.Model):
    created_datetime = models.DateTimeField(_("Created Datetime"))

    status = models.PositiveSmallIntegerField(
        _("Status Flag"), choices=DataStatus.choices
    )
    is_interpolated = models.BooleanField(default=False)

    objects = models.Manager()
    timescale = TimescaleManager()

    class Meta:
        abstract = True


class BaseSensorCluster(BaseSubDeviceTimeSeriesModel):
    device = models.ForeignKey(
        SubDevice, on_delete=models.PROTECT, verbose_name=_("Sub Device ID")
    )
    pk = models.CompositePrimaryKey("created_datetime", "device", verbose_name=_("PK"))

    class Meta:
        abstract = True


class MultiGas(BaseSensorCluster):
    nh3 = models.FloatField(_("NH3"), null=True)
    voc = models.FloatField(_("VOC"), null=True)

    class Meta:
        db_table = "device_multigas"
        managed = False


class Kit(BaseSensorCluster):
    spl = models.FloatField(_("SPL"), null=True)
    voc = models.FloatField(_("VOC"), null=True)
    pressure = models.FloatField(_("Pressure"), null=True)

    class Meta:
        db_table = "device_kit"
        managed = False


# class Estesna(models.Model):
#     created_datetime = models.DateTimeField(primary_key=True,auto_now_add= True)
#     voc= models.FloatField(null=True, blank=True)
#     alcohol= models.FloatField(null=True, blank=True)
#     pressure= models.FloatField(null=True, blank=True)
