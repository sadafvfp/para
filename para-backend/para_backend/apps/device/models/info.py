from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone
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


OFFLINE_ALERT_CONFIG_CACHE_KEY = "offline_device:config"


class OfflineAlertConfig(models.Model):
    """
    Singleton configuration editable from Django Admin so operators can control
    the offline threshold and offline/recovery email notifications live without
    restarting containers.
    """

    singleton_key = models.PositiveSmallIntegerField(
        default=1,
        unique=True,
        editable=False,
    )
    offline_threshold_minutes = models.PositiveIntegerField(
        _("Offline Threshold (Minutes)"),
        default=60,
        validators=[MinValueValidator(1)],
        help_text=_(
            "A monitored device or sub-device is considered offline when no real "
            "(pre-interpolation) reading arrives for more than this duration "
            "(default: 60 minutes)."
        ),
    )
    email_notifications_enabled = models.BooleanField(
        _("Email Notifications Enabled"),
        default=True,
        help_text=_(
            "Check to send email alerts when devices go offline. Unchecking "
            "pauses emails while offline intervals and panel notifications still record."
        ),
    )
    notify_on_recovery = models.BooleanField(
        _("Notify on Recovery"),
        default=True,
        help_text=_(
            "Send one recovery email when an offline device comes back online."
        ),
    )
    notify_device_users = models.BooleanField(
        _("Notify Assigned Device Users"),
        default=False,
        help_text=_(
            "Also email users assigned to the offline device/sub-device (if they have an email)."
        ),
    )
    recipients = models.TextField(
        _("Alert Email Recipients"),
        blank=True,
        default="",
        help_text=_(
            "Comma- or newline-separated recipient emails. Leave empty to fall back "
            "to OFFLINE_ALERT_RECIPIENTS / ADMINS."
        ),
    )
    reminder_interval_hours = models.PositiveIntegerField(
        _("Reminder Interval (Hours)"),
        default=0,
        help_text=_(
            "0 = notify once per outage (no repeated emails while still offline). "
            "Set e.g. 24 to receive at most one reminder every 24 hours."
        ),
    )
    monitor_test_devices = models.BooleanField(
        _("Monitor Test Devices"),
        default=False,
        help_text=_(
            "By default only PRODUCTION devices/sub-devices are monitored for offline status."
        ),
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "device_offline_alert_config"
        verbose_name = _("Offline Device Alert Configuration")
        verbose_name_plural = _("Offline Device Alert Configuration")

    def __str__(self):
        state = "Enabled" if self.email_notifications_enabled else "Disabled"
        return (
            f"Offline Alerts ({state}, threshold={self.offline_threshold_minutes}m)"
        )

    def get_recipient_list(self) -> list[str]:
        if not self.recipients:
            return []
        raw = self.recipients.replace("\n", ",").replace(";", ",")
        seen = set()
        result = []
        for item in raw.split(","):
            email = item.strip()
            if email and email not in seen:
                seen.add(email)
                result.append(email)
        return result

    def save(self, *args, **kwargs):
        self.singleton_key = 1
        super().save(*args, **kwargs)
        try:
            cache.delete(OFFLINE_ALERT_CONFIG_CACHE_KEY)
        except Exception:
            pass


class OfflineDevice(models.Model):
    """
    Tracks offline intervals (strictly pre-interpolation, duration > threshold)
    for either a main ``Device`` OR a ``SubDevice`` (enforced XOR).

    - ``start_date``: timestamp of the last real reading before going offline.
    - ``end_date``: ``NULL`` while currently offline; set to the timestamp of the
      first real reading upon recovery.
    """

    class DetectionSource(models.TextChoices):
        PERIODIC_SCAN = "periodic_scan", _("Periodic LatestData Scan")
        ONLINE_INGESTION = "online_ingestion", _("Online Ingestion (Pre-Interpolation)")
        BATCH_INGESTION = "batch_ingestion", _("Batch Ingestion")
        HISTORY_RECONCILE = "history_reconcile", _("Raw History Audit")
        MANUAL = "manual", _("Manual")

    start_date = models.DateTimeField(
        _("Start Date"),
        null=True,
        blank=True,
        db_index=True,
    )
    end_date = models.DateTimeField(
        _("End Date"),
        null=True,
        blank=True,
        db_index=True,
    )
    device = models.ForeignKey(
        Device,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="offline_events",
        verbose_name=_("Device"),
    )
    sub_device = models.ForeignKey(
        SubDevice,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="offline_events",
        verbose_name=_("Sub Device"),
    )
    notified_admin = models.BooleanField(_("Notified Admin"), default=False)
    notified_at = models.DateTimeField(_("Notified At"), null=True, blank=True)
    recovery_notified = models.BooleanField(_("Recovery Notified"), default=False)
    num_sms = models.SmallIntegerField(_("SMS Sent Count"), default=0)
    detected_via = models.CharField(
        _("Detected Via"),
        max_length=24,
        choices=DetectionSource.choices,
        default=DetectionSource.PERIODIC_SCAN,
    )
    acknowledged_at = models.DateTimeField(
        _("Acknowledged At"),
        null=True,
        blank=True,
        db_index=True,
    )
    acknowledged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="acknowledged_offline_devices",
        verbose_name=_("Acknowledged By"),
    )
    notes = models.TextField(_("Notes"), blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        db_table = "device_offline"
        verbose_name = "Offline Device"
        verbose_name_plural = "Offline Devices"
        ordering = ("-start_date", "-id")
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(device__isnull=False, sub_device__isnull=True)
                    | Q(device__isnull=True, sub_device__isnull=False)
                ),
                name="offline_device_exactly_one_owner",
            ),
            models.CheckConstraint(
                condition=(
                    Q(end_date__isnull=True)
                    | Q(start_date__isnull=True)
                    | Q(end_date__gte=F("start_date"))
                ),
                name="offline_device_end_gte_start",
            ),
            models.UniqueConstraint(
                fields=["device"],
                condition=Q(sub_device__isnull=True, end_date__isnull=True),
                name="unique_open_offline_device",
            ),
            models.UniqueConstraint(
                fields=["sub_device"],
                condition=Q(device__isnull=True, end_date__isnull=True),
                name="unique_open_offline_sub_device",
            ),
        ]
        indexes = [
            models.Index(
                fields=["end_date", "start_date"],
                name="offline_end_start_idx",
            ),
            models.Index(
                fields=["device", "start_date"],
                name="offline_device_start_idx",
            ),
            models.Index(
                fields=["sub_device", "start_date"],
                name="offline_sub_start_idx",
            ),
        ]

    def clean(self):
        super().clean()
        has_device = self.device_id is not None
        has_sub = self.sub_device_id is not None
        if has_device == has_sub:
            raise ValidationError(
                _("Exactly one of 'device' or 'sub_device' must be set.")
            )
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError(
                {"end_date": _("End date cannot be earlier than start date.")}
            )

    @property
    def owner(self):
        return self.sub_device if self.sub_device_id else self.device

    @property
    def owner_type(self) -> str:
        return "sub_device" if self.sub_device_id else "device"

    @property
    def is_ongoing(self) -> bool:
        return self.end_date is None

    @property
    def is_acknowledged(self) -> bool:
        return self.acknowledged_at is not None

    @property
    def duration(self):
        if self.start_date is None:
            return None
        end = self.end_date or timezone.now()
        return max(end - self.start_date, timezone.timedelta(0))

    @property
    def display_label(self) -> str:
        if self.sub_device_id and self.sub_device is not None:
            parent = self.sub_device.parent
            station = f" ({parent.station_name})" if parent.station_name else ""
            return f"{self.sub_device.device_type} on {parent.device_type} #{parent.device_id}{station}"
        if self.device_id and self.device is not None:
            station = f" ({self.device.station_name})" if self.device.station_name else ""
            return f"{self.device.device_type} #{self.device.device_id}{station}"
        return f"OfflineDevice #{self.pk}"

    def __str__(self):
        status = "OFFLINE" if self.is_ongoing else "Recovered"
        return f"[{status}] {self.display_label}"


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
