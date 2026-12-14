from django.db import models
from django.utils.translation import gettext_lazy as _
from device.models import Device as DeviceInfo
from django.core.validators import MinValueValidator

MISSING = 1
PENDING = 2
FAILED = 3

STATUS_FLAG_CHOICES = [
    (MISSING, _("Missing")),
    (PENDING, _("Pending")),
    (FAILED, _("Failed")),
]


class Credential(models.Model):
    expiration_date = models.DateField(_("Expiration Date"), null=True, blank=True)
    credential_id = models.PositiveSmallIntegerField(_("Credential ID"), unique=True)

    def __str__(self):
        return str(self.credential_id)


class Info(models.Model):
    device_info = models.OneToOneField(
        DeviceInfo, on_delete=models.PROTECT, verbose_name=_("Device ID")
    )
    aqms_id = models.PositiveBigIntegerField(
        _("AQMS ID"), validators=[MinValueValidator(1)], unique=True
    )
    connection_date = models.DateField(_("Connection Date"), null=True, blank=True)
    credential = models.ForeignKey(
        Credential,
        on_delete=models.DO_NOTHING,
        to_field="credential_id",
        null=True,
        verbose_name=_("Credential ID"),
    )
    is_active = models.BooleanField(_("active"), default=True)
    is_gas = models.BooleanField(_("Gas"), default=False)
    latest_data_date = models.DateTimeField(
        _("Latest Sent Data"), null=True, blank=True
    )

    def __str__(self):
        return str(self.credential)


class HourlyQueue(models.Model):
    payload = models.JSONField(verbose_name=_("Payload"))
    aqms = models.ForeignKey(
        Info, on_delete=models.CASCADE, to_field="aqms_id", verbose_name=_("AQMS ID")
    )
    credential = models.ForeignKey(
        Credential,
        on_delete=models.CASCADE,
        to_field="credential_id",
        verbose_name=_("Credential ID"),
        null=True,
    )
    hour = models.DateTimeField(_("DateTime"))

    # class Meta:
    #     indexes = [
    #         models.Index(fields=["status"]),
    #         models.Index(fields=["status", "hour"]),
    #     ]


class AuthLog(models.Model):
    credential = models.ForeignKey(
        Credential,
        on_delete=models.CASCADE,
        to_field="credential_id",
        null=True,
        verbose_name=_("Credential ID"),
    )
    send_datetime = models.DateTimeField(auto_now_add=True, db_index=True)
    status = models.IntegerField(
        null=True,
        blank=True,
    )
    response = models.TextField(null=True, blank=True)


class InsertLog(models.Model):
    aqms = models.ForeignKey(
        Info, on_delete=models.CASCADE, to_field="aqms_id", verbose_name=_("AQMS ID")
    )
    data = models.JSONField(null=True, blank=True)
    hour = models.DateTimeField(auto_now_add=True, db_index=True)
    response = models.CharField(max_length=300, null=True, blank=True)


class AQMSStation(models.Model):
    station_name = models.CharField(max_length=500)
    state_name = models.CharField(max_length=500)
    station_name_en = models.CharField(max_length=500)
    state_name_en = models.CharField(max_length=500)
    device_id = models.IntegerField(null=True, default=10000)
    is_company_owned = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["station_name", "state_name"], name="unique_station_state"
            )
        ]
        db_table = "aqms_station"

    @property
    def source_key(self):
        return f"{self.state_name}|{self.station_name}"


class AQMSBaseMeasurement(models.Model):
    pk = models.CompositePrimaryKey("created_datetime", "station")
    created_datetime = models.DateTimeField()
    station = models.ForeignKey(AQMSStation, on_delete=models.PROTECT)
    pm10_aqi = models.FloatField(null=True, blank=True)
    pm25_aqi = models.FloatField(null=True, blank=True)
    so2_aqi = models.FloatField(null=True, blank=True)
    no2_aqi = models.FloatField(null=True, blank=True)
    o3_aqi = models.FloatField(null=True, blank=True)
    co_aqi = models.FloatField(null=True, blank=True)

    class Meta:
        abstract = True


class Measurement12h(AQMSBaseMeasurement):
    class Meta:
        managed = False
        db_table = "device_aqms12"


class Measurement24h(AQMSBaseMeasurement):
    class Meta:
        managed = False
        db_table = "device_aqms24"
