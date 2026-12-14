from django.db import models
from django.db.models import Q
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _
from slugify import slugify

from .base import DataStatus, BaseDevice, DeviceStatus


class DeviceCategory(models.TextChoices):
    # string values: they match your URLs (/stations/air/...) and the CharField
    AIR = "air", _("Air")
    SOUND = "sound", _("Sound")
    STACK = "stack", _("Stack")
    WEATHER = "weather", _("Weather")


class DeviceType(models.TextChoices):
    SAPA = "SAPA", "SAPA"
    OSPM = "OSPM", "OSPM"
    ESPS = "ESPS", "ESPS"
    SATA = "SATA", "SATA"
    OSPL = "OSPL", "OSPL"
    OSPLC1 = "OSPLC1", "OSPLC1"
    OPSGA = "OPSGA", "OPSGA"
    SATA2 = "SATA2", "SATA2"


class SubDeviceType(models.TextChoices):
    KIT = "KIT", "KIT"
    MULTI_GAS = "MULTI_GAS", "MULTI_GAS"


# Single source of truth: type -> category
CATEGORY_BY_TYPE = {
    DeviceType.SAPA: DeviceCategory.AIR,
    DeviceType.OSPM: DeviceCategory.AIR,
    DeviceType.ESPS: DeviceCategory.AIR,
    DeviceType.SATA: DeviceCategory.AIR,
    DeviceType.OSPL: DeviceCategory.SOUND,
    DeviceType.OSPLC1: DeviceCategory.SOUND,
    DeviceType.OPSGA: DeviceCategory.STACK,
    DeviceType.SATA2: DeviceCategory.WEATHER,
}
assert set(CATEGORY_BY_TYPE) == set(DeviceType), "Every DeviceType needs a category"

TYPES_BY_CATEGORY = {c: [] for c in DeviceCategory}
for _type, _cat in CATEGORY_BY_TYPE.items():
    TYPES_BY_CATEGORY[_cat].append(_type.value)

CATEGORY_BY_SUB_TYPE = {
    SubDeviceType.KIT: DeviceCategory.AIR,
    SubDeviceType.MULTI_GAS: DeviceCategory.AIR,
}
assert set(CATEGORY_BY_SUB_TYPE) == set(
    SubDeviceType
), "Every Sub DeviceType needs a category"


class Device(BaseDevice):
    device_type = models.CharField(
        _("Device Type"),
        max_length=20,
        choices=DeviceType.choices,
    )
    slug = models.SlugField(
        max_length=255,
        allow_unicode=True,  # required for Persian
        blank=True,
        editable=False,
        db_index=False,
    )
    device_id = models.IntegerField(_("Device ID"))
    is_opm = models.BooleanField(default=False)
    province = models.CharField(_("Province"), max_length=100, null=True, blank=True)
    city = models.CharField(_("City"), max_length=100, null=True, blank=True)
    station_name = models.CharField(
        _("Station Name"), max_length=150, null=True, blank=True
    )
    latitude = models.FloatField(_("Latitude"), null=True, blank=True)
    longitude = models.FloatField(_("Longitude"), null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["device_id", "device_type"],
                name="unique_device_type_id",
            )
        ]
        db_table = "device"
        verbose_name = "Device "
        verbose_name_plural = "Device"

    def _build_slug(self):
        if self.status == DeviceStatus.PRODUCTION:
            parts = [self.station_name, self.city, self.province]
            if not all(parts):
                raise ValidationError(
                    "Production devices need station name, city and province."
                )
            return slugify(" ".join(parts), allow_unicode=True)
        return slugify(f"{self.device_type}-{self.device_id}")

    @property
    def category(self):
        return CATEGORY_BY_TYPE.get(self.device_type)

    def clean(self):
        super().clean()
        if not self.device_type:
            return
        self.slug = (
            self._build_slug()
        )  # raises ValidationError for incomplete production devices
        duplicate = (
            Device.objects.filter(
                slug=self.slug,
                device_type__in=TYPES_BY_CATEGORY[self.category],
            )
            .exclude(pk=self.pk)
            .exists()
        )
        if duplicate:
            raise ValidationError(
                "A device with the same station name, city and province "
                "already exists in this category."
            )

    def save(self, *args, **kwargs):
        self.slug = self._build_slug()
        super().save(*args, **kwargs)

    def __str__(self):
        device_type = self.device_type
        device_id = self.device_id
        return device_type + "," + str(device_id)


class SubDevice(BaseDevice):
    device_type = models.CharField(
        _("Sub Device Type"),
        max_length=20,
        choices=SubDeviceType.choices,
    )
    parent = models.ForeignKey(
        Device,
        on_delete=models.PROTECT,
        related_name="sub_devices",
        verbose_name=_("Parent Device"),
    )

    class Meta:

        db_table = "device_sub"
        verbose_name = "Device Sub Info"
        verbose_name_plural = "Device Sub Info"

    def __str__(self):
        return self.device_type + self.pk

    @property
    def slug(self):
        return self.parent.slug


class OfflineDevice(models.Model):
    start_date = models.DateTimeField(null=True)
    end_date = models.DateTimeField(null=True)
    device = models.ForeignKey(Device, on_delete=models.CASCADE, null=True)
    sub_device = models.ForeignKey(SubDevice, on_delete=models.CASCADE, null=True)
    notified_admin = models.BooleanField(default=False)
    num_sms = models.SmallIntegerField(default=0)

    class Meta:
        db_table = "device_offline"
        verbose_name = "Offline Device"
        verbose_name_plural = "Offline Devices"
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(device__isnull=False, sub_device__isnull=True)
                    | Q(device__isnull=True, sub_device__isnull=False)
                ),
                name="offline_device_exactly_one_owner",
            ),
        ]


class Granularity(models.IntegerChoices):
    THREE_MINUTE = 0, _("Online")
    HOURLY = 1, _("Hourly")
    DAILY = 2, _("Daily")
    TWELVE_HOURS = 12, _("12 Hours")
    TWENTY_FOUR_HOURS = 24, _("24 Hours")
    DAILY_TEMPERATURE = 20, _("Daily Temperature")


class LatestData(models.Model):
    created_datetime = models.DateTimeField(null=True)
    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="+")
    sub_device = models.ForeignKey(
        SubDevice,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="+",
    )
    status = models.PositiveSmallIntegerField(choices=DataStatus.choices, null=True)
    granularity = models.PositiveSmallIntegerField(
        _("Granularity"), choices=Granularity.choices
    )

    data = models.JSONField()

    class Meta:
        db_table = "device_latestdata"
        verbose_name = "Device Latest Data"
        verbose_name_plural = "Device Latest Data"
        constraints = [
            models.UniqueConstraint(
                fields=["device", "status", "granularity"],
                condition=Q(device__isnull=False),
                name="unique_latest_device",
            ),
            models.UniqueConstraint(
                fields=["sub_device", "status", "granularity"],
                condition=Q(sub_device__isnull=False),
                name="unique_latest_sub_device",
            ),
            # models.CheckConstraint(
            #     condition=(
            #         Q(device__isnull=False, sub_device__isnull=True)
            #         | Q(device__isnull=True, sub_device__isnull=False)
            #     ),
            #     name="latestdata_exactly_one_owner",
            # ),
        ]
