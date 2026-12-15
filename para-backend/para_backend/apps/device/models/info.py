from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _
from slugify import slugify

from .base import BaseDevice
from .enums import (
    CATEGORY_BY_SUB_TYPE,
    CATEGORY_BY_TYPE,
    TYPES_BY_CATEGORY,
    DataStatus,
    DeviceCategory,
    DeviceStatus,
    DeviceType,
    Granularity,
    SubDeviceType,
)


class Device(BaseDevice):
    device_type = models.CharField(
        _("Device Type"),
        max_length=20,
        choices=DeviceType.choices,
    )
    category = models.CharField(
        _("Category"),
        max_length=20,
        choices=DeviceCategory.choices,
        editable=False,
        db_index=True,
    )
    slug = models.SlugField(
        max_length=255,
        allow_unicode=True,
        blank=True,
        editable=False,
        db_index=False,
    )
    device_id = models.PositiveIntegerField(
        _("Device ID"),
        validators=[MinValueValidator(1)],
    )
    is_opm = models.BooleanField(default=False)
    province = models.CharField(_("Province"), max_length=100, null=True, blank=True)
    city = models.CharField(_("City"), max_length=100, null=True, blank=True)
    station_name = models.CharField(
        _("Station Name"), max_length=150, null=True, blank=True
    )
    latitude = models.FloatField(
        _("Latitude"),
        null=True,
        blank=True,
        validators=[MinValueValidator(-90.0), MaxValueValidator(90.0)],
    )
    longitude = models.FloatField(
        _("Longitude"),
        null=True,
        blank=True,
        validators=[MinValueValidator(-180.0), MaxValueValidator(180.0)],
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["device_id", "device_type"],
                name="unique_device_type_id",
            ),
            models.UniqueConstraint(
                fields=["category", "slug"],
                name="unique_category_slug",
            ),
        ]
        db_table = "device"
        verbose_name = "Device"
        verbose_name_plural = "Devices"

    def _resolve_category(self):
        category = CATEGORY_BY_TYPE.get(self.device_type)
        if category is None:
            raise ValidationError({"device_type": f"Unknown device type: {self.device_type}"})
        return category.value if hasattr(category, "value") else category

    def _build_slug(self):
        if self.status == DeviceStatus.PRODUCTION:
            parts = [self.station_name, self.city, self.province]
            if not all(parts):
                raise ValidationError(
                    "Production devices need station name, city and province."
                )
            return slugify(" ".join(parts), allow_unicode=True)
        return slugify(f"{self.device_type}-{self.device_id}")

    def clean(self):
        super().clean()
        if not self.device_type:
            return
        self.category = self._resolve_category()
        self.slug = self._build_slug()
        duplicate = (
            Device.objects.filter(
                slug=self.slug,
                category=self.category,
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
        self.category = self._resolve_category()
        self.slug = self._build_slug()
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = list(set(update_fields) | {"category", "slug"})
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.device_type},{self.device_id}"


class SubDevice(BaseDevice):
    device_type = models.CharField(
        _("Sub Device Type"),
        max_length=20,
        choices=SubDeviceType.choices,
    )
    category = models.CharField(
        _("Category"),
        max_length=20,
        choices=DeviceCategory.choices,
        editable=False,
        db_index=True,
    )
    parent = models.ForeignKey(
        Device,
        on_delete=models.PROTECT,
        related_name="sub_devices",
        verbose_name=_("Parent Device"),
    )

    class Meta:
        db_table = "device_sub"
        verbose_name = "Sub Device"
        verbose_name_plural = "Sub Devices"
        constraints = [
            models.UniqueConstraint(
                fields=["parent", "device_type"],
                name="unique_subdevice_parent_type",
            ),
        ]

    def _resolve_category(self):
        category = CATEGORY_BY_SUB_TYPE.get(self.device_type)
        if category is None:
            raise ValidationError(
                {"device_type": f"Unknown sub-device type: {self.device_type}"}
            )
        return category.value if hasattr(category, "value") else category

    def clean(self):
        super().clean()
        if self.device_type:
            self.category = self._resolve_category()

    def save(self, *args, **kwargs):
        self.category = self._resolve_category()
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = list(set(update_fields) | {"category"})
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.device_type} ({self.parent})"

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


class LatestData(models.Model):
    """
    Stores the latest reading per (owner, status, granularity).
    ``device`` always points to the main/parent Device so map and station views
    can fetch a station together with its attached sub-devices in a single query.
    - Main device rows have ``sub_device = NULL`` (unique on device, status, granularity).
    - Sub-device rows have ``sub_device != NULL`` and ``device = sub_device.parent``
      (unique on sub_device, status, granularity).
    """

    created_datetime = models.DateTimeField(null=True)
    device = models.ForeignKey(
        Device,
        on_delete=models.CASCADE,
        related_name="latest_data",
    )
    sub_device = models.ForeignKey(
        SubDevice,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="latest_data",
    )
    status = models.PositiveSmallIntegerField(
        choices=DataStatus.choices,
        default=DataStatus.PRODUCTION,
    )
    granularity = models.PositiveSmallIntegerField(
        _("Granularity"),
        choices=Granularity.choices,
    )
    data = models.JSONField()

    class Meta:
        db_table = "device_latestdata"
        verbose_name = "Device Latest Data"
        verbose_name_plural = "Device Latest Data"
        constraints = [
            models.UniqueConstraint(
                fields=["device", "status", "granularity"],
                condition=Q(sub_device__isnull=True),
                name="unique_latest_device",
            ),
            models.UniqueConstraint(
                fields=["sub_device", "status", "granularity"],
                condition=Q(sub_device__isnull=False),
                name="unique_latest_sub_device",
            ),
        ]
