from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from .enums import AccessScope, DeviceCategory, HistoricalAccessLevel
from .info import Device, SubDevice


class StationAccessGrant(models.Model):
    """
    Hybrid historical-data access grant for monitoring stations.

    Grants either a specific ``User`` OR a reusable Django ``auth.Group``
    access to historical monitoring data across one of four scopes:

    - ``all``: every station across all categories (1 row, auto-covers new stations)
    - ``category``: every station in a ``DeviceCategory`` (1 row, auto-covers new stations)
    - ``device``: one specific ``Device`` (also inherits access to its sub-devices)
    - ``sub_device``: one specific ``SubDevice``

    Strictly decoupled from Django admin/staff management permissions and from
    internal monitoring-team outage notifications.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="station_access_grants",
        verbose_name=_("User"),
    )
    group = models.ForeignKey(
        "auth.Group",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="station_access_grants",
        verbose_name=_("Group"),
    )
    scope = models.CharField(
        _("Scope"),
        max_length=20,
        choices=AccessScope.choices,
        db_index=True,
    )
    category = models.CharField(
        _("Category"),
        max_length=20,
        choices=DeviceCategory.choices,
        null=True,
        blank=True,
        db_index=True,
    )
    device = models.ForeignKey(
        Device,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="access_grants",
        verbose_name=_("Station / Device"),
    )
    sub_device = models.ForeignKey(
        SubDevice,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="access_grants",
        verbose_name=_("Sub-Device"),
    )
    access_level = models.CharField(
        _("Access Level"),
        max_length=24,
        choices=HistoricalAccessLevel.choices,
        default=HistoricalAccessLevel.HISTORY_READ,
    )
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="granted_station_accesses",
        verbose_name=_("Granted By"),
    )
    expires_at = models.DateTimeField(
        _("Expires At"),
        null=True,
        blank=True,
        db_index=True,
    )
    notes = models.CharField(
        _("Notes"),
        max_length=255,
        blank=True,
        default="",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "device_station_access_grant"
        verbose_name = _("Station Access Grant")
        verbose_name_plural = _("Station Access Grants")
        ordering = ("-created_at", "-id")
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(user__isnull=False, group__isnull=True)
                    | Q(user__isnull=True, group__isnull=False)
                ),
                name="access_grant_exactly_one_grantee",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        scope=AccessScope.ALL,
                        category__isnull=True,
                        device__isnull=True,
                        sub_device__isnull=True,
                    )
                    | Q(
                        scope=AccessScope.CATEGORY,
                        category__isnull=False,
                        device__isnull=True,
                        sub_device__isnull=True,
                    )
                    | Q(
                        scope=AccessScope.DEVICE,
                        device__isnull=False,
                        category__isnull=True,
                        sub_device__isnull=True,
                    )
                    | Q(
                        scope=AccessScope.SUB_DEVICE,
                        sub_device__isnull=False,
                        category__isnull=True,
                        device__isnull=True,
                    )
                ),
                name="access_grant_scope_target_valid",
            ),
            models.UniqueConstraint(
                fields=["user", "access_level"],
                condition=Q(user__isnull=False, scope=AccessScope.ALL),
                name="unique_user_all_station_grant",
            ),
            models.UniqueConstraint(
                fields=["group", "access_level"],
                condition=Q(group__isnull=False, scope=AccessScope.ALL),
                name="unique_group_all_station_grant",
            ),
            models.UniqueConstraint(
                fields=["user", "category", "access_level"],
                condition=Q(user__isnull=False, scope=AccessScope.CATEGORY),
                name="unique_user_category_grant",
            ),
            models.UniqueConstraint(
                fields=["group", "category", "access_level"],
                condition=Q(group__isnull=False, scope=AccessScope.CATEGORY),
                name="unique_group_category_grant",
            ),
            models.UniqueConstraint(
                fields=["user", "device", "access_level"],
                condition=Q(user__isnull=False, scope=AccessScope.DEVICE),
                name="unique_user_device_grant",
            ),
            models.UniqueConstraint(
                fields=["group", "device", "access_level"],
                condition=Q(group__isnull=False, scope=AccessScope.DEVICE),
                name="unique_group_device_grant",
            ),
            models.UniqueConstraint(
                fields=["user", "sub_device", "access_level"],
                condition=Q(user__isnull=False, scope=AccessScope.SUB_DEVICE),
                name="unique_user_sub_device_grant",
            ),
            models.UniqueConstraint(
                fields=["group", "sub_device", "access_level"],
                condition=Q(group__isnull=False, scope=AccessScope.SUB_DEVICE),
                name="unique_group_sub_device_grant",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "access_level", "scope"],
                name="grant_user_level_scope_idx",
            ),
            models.Index(
                fields=["group", "access_level", "scope"],
                name="grant_group_level_scope_idx",
            ),
            models.Index(
                fields=["user", "device", "access_level"],
                condition=Q(user__isnull=False, device__isnull=False),
                name="grant_user_device_lvl_idx",
            ),
            models.Index(
                fields=["group", "device", "access_level"],
                condition=Q(group__isnull=False, device__isnull=False),
                name="grant_group_device_lvl_idx",
            ),
            models.Index(
                fields=["user", "sub_device", "access_level"],
                condition=Q(user__isnull=False, sub_device__isnull=False),
                name="grant_user_subdev_lvl_idx",
            ),
            models.Index(
                fields=["group", "sub_device", "access_level"],
                condition=Q(group__isnull=False, sub_device__isnull=False),
                name="grant_group_subdev_lvl_idx",
            ),
        ]

    def clean(self):
        super().clean()
        if self.category == "":
            self.category = None

        has_user = self.user_id is not None
        has_group = self.group_id is not None
        if has_user == has_group:
            raise ValidationError(
                _("Exactly one of 'user' or 'group' must be specified.")
            )

        if self.scope == AccessScope.ALL:
            if self.category is not None or self.device_id is not None or self.sub_device_id is not None:
                raise ValidationError(
                    _("Scope 'all' must not specify category, device, or sub_device.")
                )
        elif self.scope == AccessScope.CATEGORY:
            if not self.category or self.device_id is not None or self.sub_device_id is not None:
                raise ValidationError(
                    _("Scope 'category' requires 'category' and must not set device or sub_device.")
                )
        elif self.scope == AccessScope.DEVICE:
            if self.device_id is None or self.category is not None or self.sub_device_id is not None:
                raise ValidationError(
                    _("Scope 'device' requires 'device' and must not set category or sub_device.")
                )
        elif self.scope == AccessScope.SUB_DEVICE:
            if self.sub_device_id is None or self.category is not None or self.device_id is not None:
                raise ValidationError(
                    _("Scope 'sub_device' requires 'sub_device' and must not set category or device.")
                )

    def save(self, *args, **kwargs):
        if self.category == "":
            self.category = None
        super().save(*args, **kwargs)

    @property
    def grantee_label(self) -> str:
        if self.user_id and self.user is not None:
            return f"user:{self.user.username}"
        if self.group_id and self.group is not None:
            return f"group:{self.group.name}"
        return "unknown"

    @property
    def target_label(self) -> str:
        if self.scope == AccessScope.ALL:
            return "all stations"
        if self.scope == AccessScope.CATEGORY:
            return f"category:{self.category}"
        if self.scope == AccessScope.DEVICE and self.device_id:
            return f"device:{self.device}"
        if self.scope == AccessScope.SUB_DEVICE and self.sub_device_id:
            return f"sub_device:{self.sub_device}"
        return self.scope

    def __str__(self) -> str:
        return f"{self.grantee_label} -> {self.target_label} ({self.access_level})"
