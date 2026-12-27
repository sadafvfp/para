import django_filters
from django.db.models import Exists, OuterRef, Q, Subquery
from django.utils import timezone

from para_backend.apps.device.models import (
    AccessScope,
    DeviceCategory,
    StationAccessGrant,
)
from .models import User


class UserFilter(django_filters.FilterSet):
    is_active = django_filters.BooleanFilter()
    is_superuser = django_filters.BooleanFilter()
    group = django_filters.NumberFilter(field_name="groups__id", distinct=True)
    all_stations = django_filters.BooleanFilter(method="filter_all_stations")
    category = django_filters.ChoiceFilter(
        choices=DeviceCategory.choices,
        method="filter_category",
    )
    device_id = django_filters.NumberFilter(method="filter_device_id")

    class Meta:
        model = User
        fields = ["is_active", "is_superuser", "group"]

    @staticmethod
    def _active_grant_base():
        now = timezone.now()
        return StationAccessGrant.objects.filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=now)
        )

    def filter_all_stations(self, queryset, name, value):
        user_groups = User.groups.through.objects.filter(
            user_id=OuterRef(OuterRef("pk"))
        ).values("group_id")
        has_all = Exists(
            self._active_grant_base().filter(
                Q(user_id=OuterRef("pk")) | Q(group_id__in=Subquery(user_groups)),
                scope=AccessScope.ALL,
            )
        )
        if value:
            return queryset.filter(Q(is_superuser=True) | has_all)
        return queryset.filter(is_superuser=False).exclude(has_all)

    def filter_category(self, queryset, name, value):
        if not value:
            return queryset
        user_groups = User.groups.through.objects.filter(
            user_id=OuterRef(OuterRef("pk"))
        ).values("group_id")
        has_cat = Exists(
            self._active_grant_base().filter(
                Q(user_id=OuterRef("pk")) | Q(group_id__in=Subquery(user_groups)),
                Q(scope=AccessScope.ALL)
                | Q(scope=AccessScope.CATEGORY, category=value),
            )
        )
        return queryset.filter(Q(is_superuser=True) | has_cat)

    def filter_device_id(self, queryset, name, value):
        if value is None:
            return queryset
        user_groups = User.groups.through.objects.filter(
            user_id=OuterRef(OuterRef("pk"))
        ).values("group_id")
        has_dev = Exists(
            self._active_grant_base().filter(
                Q(user_id=OuterRef("pk")) | Q(group_id__in=Subquery(user_groups)),
                scope=AccessScope.DEVICE,
                device_id=value,
            )
        )
        return queryset.filter(has_dev)
