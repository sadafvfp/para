from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable

from django.contrib.auth.models import Group
from django.db import transaction
from django.db.models import Exists, OuterRef, Q, QuerySet, Subquery
from django.utils import timezone

from .models import (
    AccessScope,
    Device,
    DeviceCategory,
    HistoricalAccessLevel,
    StationAccessGrant,
    SubDevice,
)


def _is_active_user(user: Any) -> bool:
    return bool(
        user is not None
        and getattr(user, "is_authenticated", False)
        and getattr(user, "is_active", False)
    )


def _is_not_expired(expires_at: datetime | None, now: datetime) -> bool:
    return expires_at is None or expires_at > now


class StationAccessService:
    """
    Single source of truth for station historical-data authorization.

    Enforces access at both single-station (O(1) indexed EXISTS) and
    multi-station queryset levels (SQL EXISTS semi-join with zero device IDs
    loaded into Python memory).
    """

    @staticmethod
    def _active_grants_for_user(
        user: Any,
        *,
        level: str = HistoricalAccessLevel.HISTORY_READ,
        now: datetime | None = None,
    ) -> QuerySet[StationAccessGrant]:
        now = now or timezone.now()
        user_group_ids = user.groups.values("pk")
        return StationAccessGrant.objects.filter(
            Q(user=user) | Q(group_id__in=Subquery(user_group_ids)),
            access_level=level,
        ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))

    @classmethod
    def can_access_device(
        cls,
        user: Any,
        device_info: Device | SubDevice | None,
        *,
        level: str = HistoricalAccessLevel.HISTORY_READ,
    ) -> bool:
        if device_info is None:
            return False
        if not _is_active_user(user):
            return False
        if getattr(user, "is_superuser", False):
            return True

        if isinstance(device_info, SubDevice):
            parent_category = (
                device_info.parent.category
                if getattr(device_info, "parent", None) is not None
                else None
            )
            target_q = (
                Q(scope=AccessScope.ALL)
                | Q(scope=AccessScope.CATEGORY, category=device_info.category)
                | Q(scope=AccessScope.DEVICE, device_id=device_info.parent_id)
                | Q(scope=AccessScope.SUB_DEVICE, sub_device_id=device_info.pk)
            )
            if parent_category and parent_category != device_info.category:
                target_q |= Q(scope=AccessScope.CATEGORY, category=parent_category)
        else:
            target_q = (
                Q(scope=AccessScope.ALL)
                | Q(scope=AccessScope.CATEGORY, category=device_info.category)
                | Q(scope=AccessScope.DEVICE, device_id=device_info.pk)
            )

        return (
            cls._active_grants_for_user(user, level=level).filter(target_q).exists()
        )

    @classmethod
    def filter_accessible_devices(
        cls,
        user: Any,
        queryset: QuerySet[Device] | None = None,
        *,
        level: str = HistoricalAccessLevel.HISTORY_READ,
    ) -> QuerySet[Device]:
        """
        Filter ``Device`` queryset to stations the user may access historically.

        Uses SQL ``EXISTS`` semi-joins — never pulls device IDs into memory and
        never multiplies rows with ``JOIN`` + ``DISTINCT``.
        """
        qs = queryset if queryset is not None else Device.objects.all()
        if not _is_active_user(user):
            return qs.none()
        if getattr(user, "is_superuser", False):
            return qs

        grants = cls._active_grants_for_user(user, level=level)
        if grants.filter(scope=AccessScope.ALL).exists():
            return qs

        matching_grant = grants.filter(
            Q(scope=AccessScope.CATEGORY, category=OuterRef("category"))
            | Q(scope=AccessScope.DEVICE, device_id=OuterRef("pk"))
        )
        return qs.filter(Exists(matching_grant))

    @classmethod
    def filter_accessible_sub_devices(
        cls,
        user: Any,
        queryset: QuerySet[SubDevice] | None = None,
        *,
        level: str = HistoricalAccessLevel.HISTORY_READ,
    ) -> QuerySet[SubDevice]:
        """
        Filter ``SubDevice`` queryset to sub-devices the user may access
        (directly, via parent station, via category, or via all-station grant).
        """
        qs = queryset if queryset is not None else SubDevice.objects.all()
        if not _is_active_user(user):
            return qs.none()
        if getattr(user, "is_superuser", False):
            return qs

        grants = cls._active_grants_for_user(user, level=level)
        if grants.filter(scope=AccessScope.ALL).exists():
            return qs

        matching_grant = grants.filter(
            Q(scope=AccessScope.CATEGORY, category=OuterRef("category"))
            | Q(scope=AccessScope.CATEGORY, category=OuterRef("parent__category"))
            | Q(scope=AccessScope.DEVICE, device_id=OuterRef("parent_id"))
            | Q(scope=AccessScope.SUB_DEVICE, sub_device_id=OuterRef("pk"))
        )
        return qs.filter(Exists(matching_grant))

    # ------------------------------------------------------------------
    # Mutation helpers (safe, idempotent, isolated per user/group)
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_grantee(user: Any, group: Group | None) -> dict[str, Any]:
        if (user is None) == (group is None):
            raise ValueError("Specify exactly one of 'user' or 'group'.")
        if user is not None:
            return {"user": user, "group": None}
        return {"user": None, "group": group}

    @classmethod
    def _upsert_grant(
        cls,
        *,
        user: Any = None,
        group: Group | None = None,
        scope: str,
        category: str | None = None,
        device: Device | None = None,
        sub_device: SubDevice | None = None,
        level: str = HistoricalAccessLevel.HISTORY_READ,
        granted_by: Any = None,
        expires_at: datetime | None = None,
        notes: str = "",
    ) -> tuple[StationAccessGrant, bool]:
        grantee = cls._validate_grantee(user, group)
        lookup = {
            **grantee,
            "scope": scope,
            "category": category,
            "device": device,
            "sub_device": sub_device,
            "access_level": level,
        }
        defaults = {
            "granted_by": granted_by
            if getattr(granted_by, "is_authenticated", False)
            else None,
            "expires_at": expires_at,
            "notes": notes or "",
        }
        grant, created = StationAccessGrant.objects.get_or_create(
            **lookup,
            defaults=defaults,
        )
        if not created:
            changed = []
            if expires_at is not None and grant.expires_at != expires_at:
                grant.expires_at = expires_at
                changed.append("expires_at")
            if notes and grant.notes != notes:
                grant.notes = notes
                changed.append("notes")
            if changed:
                grant.save(update_fields=changed)
        return grant, created

    @classmethod
    def grant_all(
        cls,
        *,
        user: Any = None,
        group: Group | None = None,
        level: str = HistoricalAccessLevel.HISTORY_READ,
        granted_by: Any = None,
        expires_at: datetime | None = None,
        notes: str = "",
    ) -> StationAccessGrant:
        grant, _ = cls._upsert_grant(
            user=user,
            group=group,
            scope=AccessScope.ALL,
            level=level,
            granted_by=granted_by,
            expires_at=expires_at,
            notes=notes,
        )
        return grant

    @classmethod
    def grant_category(
        cls,
        category: str | DeviceCategory,
        *,
        user: Any = None,
        group: Group | None = None,
        level: str = HistoricalAccessLevel.HISTORY_READ,
        granted_by: Any = None,
        expires_at: datetime | None = None,
        notes: str = "",
    ) -> StationAccessGrant:
        cat_value = category.value if isinstance(category, DeviceCategory) else str(category)
        if cat_value not in DeviceCategory.values:
            raise ValueError(f"Unknown device category: '{cat_value}'")
        grant, _ = cls._upsert_grant(
            user=user,
            group=group,
            scope=AccessScope.CATEGORY,
            category=cat_value,
            level=level,
            granted_by=granted_by,
            expires_at=expires_at,
            notes=notes,
        )
        return grant

    @classmethod
    def grant_device(
        cls,
        device: Device,
        *,
        user: Any = None,
        group: Group | None = None,
        level: str = HistoricalAccessLevel.HISTORY_READ,
        granted_by: Any = None,
        expires_at: datetime | None = None,
        notes: str = "",
    ) -> StationAccessGrant:
        grant, _ = cls._upsert_grant(
            user=user,
            group=group,
            scope=AccessScope.DEVICE,
            device=device,
            level=level,
            granted_by=granted_by,
            expires_at=expires_at,
            notes=notes,
        )
        return grant

    @classmethod
    def grant_sub_device(
        cls,
        sub_device: SubDevice,
        *,
        user: Any = None,
        group: Group | None = None,
        level: str = HistoricalAccessLevel.HISTORY_READ,
        granted_by: Any = None,
        expires_at: datetime | None = None,
        notes: str = "",
    ) -> StationAccessGrant:
        grant, _ = cls._upsert_grant(
            user=user,
            group=group,
            scope=AccessScope.SUB_DEVICE,
            sub_device=sub_device,
            level=level,
            granted_by=granted_by,
            expires_at=expires_at,
            notes=notes,
        )
        return grant

    @staticmethod
    def revoke_grant(grant: StationAccessGrant) -> None:
        grant.delete()

    @classmethod
    @transaction.atomic
    def set_user_access(
        cls,
        user: Any,
        *,
        all_stations: bool = False,
        categories: Iterable[str] = (),
        device_ids: Iterable[int] = (),
        sub_device_ids: Iterable[int] = (),
        group_ids: Iterable[int] | None = None,
        level: str = HistoricalAccessLevel.HISTORY_READ,
        granted_by: Any = None,
        expires_at: datetime | None = None,
    ) -> dict[str, Any]:
        """
        Atomically replace a single user's direct grants for ``level`` (and
        optionally their group memberships) without affecting any other user.
        """
        desired_categories = sorted(set(categories))
        desired_device_ids = sorted(set(device_ids))
        desired_sub_device_ids = sorted(set(sub_device_ids))

        existing = list(
            StationAccessGrant.objects.filter(user=user, access_level=level)
        )
        existing_keys: dict[tuple[str, Any], StationAccessGrant] = {}
        for g in existing:
            if g.scope == AccessScope.ALL:
                existing_keys[(AccessScope.ALL, None)] = g
            elif g.scope == AccessScope.CATEGORY:
                existing_keys[(AccessScope.CATEGORY, g.category)] = g
            elif g.scope == AccessScope.DEVICE:
                existing_keys[(AccessScope.DEVICE, g.device_id)] = g
            elif g.scope == AccessScope.SUB_DEVICE:
                existing_keys[(AccessScope.SUB_DEVICE, g.sub_device_id)] = g

        desired_keys: set[tuple[str, Any]] = set()
        if all_stations:
            desired_keys.add((AccessScope.ALL, None))
        for cat in desired_categories:
            desired_keys.add((AccessScope.CATEGORY, cat))
        for dev_id in desired_device_ids:
            desired_keys.add((AccessScope.DEVICE, dev_id))
        for sub_id in desired_sub_device_ids:
            desired_keys.add((AccessScope.SUB_DEVICE, sub_id))

        to_delete_ids = [
            g.pk for key, g in existing_keys.items() if key not in desired_keys
        ]
        if to_delete_ids:
            StationAccessGrant.objects.filter(pk__in=to_delete_ids).delete()

        actor = (
            granted_by if getattr(granted_by, "is_authenticated", False) else None
        )
        to_create: list[StationAccessGrant] = []
        for scope, target in sorted(desired_keys - set(existing_keys.keys()), key=str):
            kwargs: dict[str, Any] = {
                "user": user,
                "scope": scope,
                "access_level": level,
                "granted_by": actor,
                "expires_at": expires_at,
            }
            if scope == AccessScope.CATEGORY:
                kwargs["category"] = target
            elif scope == AccessScope.DEVICE:
                kwargs["device_id"] = target
            elif scope == AccessScope.SUB_DEVICE:
                kwargs["sub_device_id"] = target
            to_create.append(StationAccessGrant(**kwargs))

        if to_create:
            StationAccessGrant.objects.bulk_create(to_create, ignore_conflicts=True)

        if group_ids is not None:
            user.groups.set(list(Group.objects.filter(pk__in=set(group_ids))))

        # Clear prefetched caches on the user instance so subsequent reads stay fresh
        if hasattr(user, "_prefetched_objects_cache"):
            user._prefetched_objects_cache.pop("station_access_grants", None)
            user._prefetched_objects_cache.pop("groups", None)

        return cls.get_user_access_summary(user, level=level)

    @classmethod
    @transaction.atomic
    def set_group_access(
        cls,
        group: Group,
        *,
        all_stations: bool = False,
        categories: Iterable[str] = (),
        device_ids: Iterable[int] = (),
        sub_device_ids: Iterable[int] = (),
        level: str = HistoricalAccessLevel.HISTORY_READ,
        granted_by: Any = None,
        expires_at: datetime | None = None,
    ) -> dict[str, Any]:
        """Atomically replace a group's station access grants for ``level``."""
        desired_categories = sorted(set(categories))
        desired_device_ids = sorted(set(device_ids))
        desired_sub_device_ids = sorted(set(sub_device_ids))

        existing = list(
            StationAccessGrant.objects.filter(group=group, access_level=level)
        )
        existing_keys: dict[tuple[str, Any], StationAccessGrant] = {}
        for g in existing:
            if g.scope == AccessScope.ALL:
                existing_keys[(AccessScope.ALL, None)] = g
            elif g.scope == AccessScope.CATEGORY:
                existing_keys[(AccessScope.CATEGORY, g.category)] = g
            elif g.scope == AccessScope.DEVICE:
                existing_keys[(AccessScope.DEVICE, g.device_id)] = g
            elif g.scope == AccessScope.SUB_DEVICE:
                existing_keys[(AccessScope.SUB_DEVICE, g.sub_device_id)] = g

        desired_keys: set[tuple[str, Any]] = set()
        if all_stations:
            desired_keys.add((AccessScope.ALL, None))
        for cat in desired_categories:
            desired_keys.add((AccessScope.CATEGORY, cat))
        for dev_id in desired_device_ids:
            desired_keys.add((AccessScope.DEVICE, dev_id))
        for sub_id in desired_sub_device_ids:
            desired_keys.add((AccessScope.SUB_DEVICE, sub_id))

        to_delete_ids = [
            g.pk for key, g in existing_keys.items() if key not in desired_keys
        ]
        if to_delete_ids:
            StationAccessGrant.objects.filter(pk__in=to_delete_ids).delete()

        actor = (
            granted_by if getattr(granted_by, "is_authenticated", False) else None
        )
        to_create: list[StationAccessGrant] = []
        for scope, target in sorted(desired_keys - set(existing_keys.keys()), key=str):
            kwargs: dict[str, Any] = {
                "group": group,
                "scope": scope,
                "access_level": level,
                "granted_by": actor,
                "expires_at": expires_at,
            }
            if scope == AccessScope.CATEGORY:
                kwargs["category"] = target
            elif scope == AccessScope.DEVICE:
                kwargs["device_id"] = target
            elif scope == AccessScope.SUB_DEVICE:
                kwargs["sub_device_id"] = target
            to_create.append(StationAccessGrant(**kwargs))

        if to_create:
            StationAccessGrant.objects.bulk_create(to_create, ignore_conflicts=True)

        if hasattr(group, "_prefetched_objects_cache"):
            group._prefetched_objects_cache.pop("station_access_grants", None)

        return cls.get_group_access_summary(group, level=level)

    @classmethod
    def get_group_access_summary(
        cls,
        group: Group,
        *,
        level: str = HistoricalAccessLevel.HISTORY_READ,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        now = now or timezone.now()
        prefetch_cache = getattr(group, "_prefetched_objects_cache", {})
        if "station_access_grants" in prefetch_cache:
            grants = [
                g
                for g in group.station_access_grants.all()
                if g.access_level == level and _is_not_expired(g.expires_at, now)
            ]
        else:
            grants = list(
                StationAccessGrant.objects.filter(
                    group=group,
                    access_level=level,
                ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
            )

        return {
            "access_level": level,
            "all_stations": any(g.scope == AccessScope.ALL for g in grants),
            "categories": sorted(
                {g.category for g in grants if g.scope == AccessScope.CATEGORY and g.category}
            ),
            "device_ids": sorted(
                {g.device_id for g in grants if g.scope == AccessScope.DEVICE and g.device_id}
            ),
            "sub_device_ids": sorted(
                {
                    g.sub_device_id
                    for g in grants
                    if g.scope == AccessScope.SUB_DEVICE and g.sub_device_id
                }
            ),
            "grants": [
                {
                    "id": g.pk,
                    "scope": g.scope,
                    "category": g.category,
                    "device_id": g.device_id,
                    "sub_device_id": g.sub_device_id,
                    "access_level": g.access_level,
                    "expires_at": g.expires_at.isoformat() if g.expires_at else None,
                    "notes": g.notes,
                    "created_at": g.created_at.isoformat() if g.created_at else None,
                }
                for g in grants
            ],
        }

    @classmethod
    def get_user_access_summary(
        cls,
        user: Any,
        *,
        level: str = HistoricalAccessLevel.HISTORY_READ,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """
        Build a structured summary of a user's direct and group-inherited grants.
        Uses prefetched relations automatically when present (0 extra queries in list views).
        """
        now = now or timezone.now()

        prefetch_cache = getattr(user, "_prefetched_objects_cache", {})
        if "station_access_grants" in prefetch_cache:
            direct_grants = [
                g
                for g in user.station_access_grants.all()
                if g.access_level == level and _is_not_expired(g.expires_at, now)
            ]
        else:
            direct_grants = list(
                StationAccessGrant.objects.filter(
                    user=user,
                    access_level=level,
                ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
            )

        if "groups" in prefetch_cache:
            groups = list(user.groups.all())
        else:
            groups = list(user.groups.prefetch_related("station_access_grants").all())

        group_grants: list[StationAccessGrant] = []
        for grp in groups:
            grp_cache = getattr(grp, "_prefetched_objects_cache", {})
            if "station_access_grants" in grp_cache:
                grp_list = grp.station_access_grants.all()
            else:
                grp_list = StationAccessGrant.objects.filter(group=grp)
            for g in grp_list:
                if g.access_level == level and _is_not_expired(g.expires_at, now):
                    group_grants.append(g)

        all_stations = any(g.scope == AccessScope.ALL for g in direct_grants)
        categories = sorted(
            {g.category for g in direct_grants if g.scope == AccessScope.CATEGORY and g.category}
        )
        device_ids = sorted(
            {g.device_id for g in direct_grants if g.scope == AccessScope.DEVICE and g.device_id}
        )
        sub_device_ids = sorted(
            {
                g.sub_device_id
                for g in direct_grants
                if g.scope == AccessScope.SUB_DEVICE and g.sub_device_id
            }
        )

        combined = direct_grants + group_grants
        effective_all = bool(getattr(user, "is_superuser", False)) or any(
            g.scope == AccessScope.ALL for g in combined
        )
        effective_categories = sorted(
            {g.category for g in combined if g.scope == AccessScope.CATEGORY and g.category}
        )
        effective_device_ids = sorted(
            {g.device_id for g in combined if g.scope == AccessScope.DEVICE and g.device_id}
        )
        effective_sub_device_ids = sorted(
            {
                g.sub_device_id
                for g in combined
                if g.scope == AccessScope.SUB_DEVICE and g.sub_device_id
            }
        )

        return {
            "access_level": level,
            "all_stations": all_stations,
            "categories": categories,
            "device_ids": device_ids,
            "sub_device_ids": sub_device_ids,
            "groups": [{"id": grp.pk, "name": grp.name} for grp in groups],
            "effective": {
                "all_stations": effective_all,
                "categories": effective_categories,
                "device_ids": effective_device_ids,
                "sub_device_ids": effective_sub_device_ids,
            },
            "grants": [
                {
                    "id": g.pk,
                    "scope": g.scope,
                    "category": g.category,
                    "device_id": g.device_id,
                    "sub_device_id": g.sub_device_id,
                    "access_level": g.access_level,
                    "expires_at": g.expires_at.isoformat() if g.expires_at else None,
                    "notes": g.notes,
                    "created_at": g.created_at.isoformat() if g.created_at else None,
                }
                for g in direct_grants
            ],
        }
