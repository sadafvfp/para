"""Panel serializers for Groups, Group Station Access Grants, Audit Logs, and Permissions."""

from __future__ import annotations

from datetime import timedelta

from django.contrib.auth.models import Group, Permission
from django.db import transaction
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from para_backend.apps.custom.serializers.fields import PersianDateTimeField
from para_backend.apps.device.access_control import StationAccessService
from para_backend.apps.device.models import (
    Device,
    DeviceCategory,
    HistoricalAccessLevel,
    SubDevice,
)
from ..models import AuditLog, User
from ..services import UserService


class GroupAccessInputSerializer(serializers.Serializer):
    access_level = serializers.ChoiceField(
        choices=HistoricalAccessLevel.choices,
        default=HistoricalAccessLevel.HISTORY_READ,
        required=False,
    )
    all_stations = serializers.BooleanField(default=False, required=False)
    categories = serializers.ListField(
        child=serializers.ChoiceField(choices=DeviceCategory.choices),
        required=False,
        default=list,
    )
    device_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        default=list,
    )
    sub_device_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        default=list,
    )
    expires_at = serializers.DateTimeField(required=False, allow_null=True, default=None)

    def validate_device_ids(self, value):
        unique_ids = sorted(set(value))
        if not unique_ids:
            return []
        found = set(Device.objects.filter(pk__in=unique_ids).values_list("pk", flat=True))
        missing = sorted(set(unique_ids) - found)
        if missing:
            raise serializers.ValidationError(_(f"Unknown device ID(s): {missing}"))
        return unique_ids

    def validate_sub_device_ids(self, value):
        unique_ids = sorted(set(value))
        if not unique_ids:
            return []
        found = set(SubDevice.objects.filter(pk__in=unique_ids).values_list("pk", flat=True))
        missing = sorted(set(unique_ids) - found)
        if missing:
            raise serializers.ValidationError(_(f"Unknown sub-device ID(s): {missing}"))
        return unique_ids


class GroupSerializer(serializers.ModelSerializer):
    """Superuser CRUD for ``auth.Group`` including members and station access grants."""

    member_uuids = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
        write_only=True,
    )
    permission_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        write_only=True,
    )
    access = GroupAccessInputSerializer(required=False, write_only=True)
    members_count = serializers.IntegerField(read_only=True, default=0)
    members = serializers.SerializerMethodField()
    permissions = serializers.SerializerMethodField()
    access_summary = serializers.SerializerMethodField()

    class Meta:
        model = Group
        fields = [
            "id",
            "name",
            "members_count",
            "members",
            "member_uuids",
            "permissions",
            "permission_ids",
            "access",
            "access_summary",
        ]

    def validate_member_uuids(self, value):
        unique = list(dict.fromkeys(value))
        if not unique:
            return []
        found = set(User.objects.filter(uuid__in=unique).values_list("uuid", flat=True))
        missing = [str(u) for u in unique if u not in found]
        if missing:
            raise serializers.ValidationError(_(f"Unknown user UUID(s): {missing}"))
        return unique

    def validate_permission_ids(self, value):
        unique = sorted(set(value))
        if not unique:
            return []
        found = set(Permission.objects.filter(pk__in=unique).values_list("pk", flat=True))
        missing = sorted(set(unique) - found)
        if missing:
            raise serializers.ValidationError(_(f"Unknown permission ID(s): {missing}"))
        return unique

    def get_members(self, obj: Group) -> list[dict]:
        return [
            {
                "uuid": str(u.uuid),
                "username": u.username,
                "first_name": u.first_name,
                "last_name": u.last_name,
                "is_active": u.is_active,
            }
            for u in obj.user_set.all()
        ]

    def get_permissions(self, obj: Group) -> list[dict]:
        return [
            {
                "id": p.pk,
                "codename": p.codename,
                "name": p.name,
                "app_label": p.content_type.app_label,
                "model": p.content_type.model,
            }
            for p in obj.permissions.all()
        ]

    def get_access_summary(self, obj: Group) -> dict:
        return StationAccessService.get_group_access_summary(obj)

    @transaction.atomic
    def create(self, validated_data):
        member_uuids = validated_data.pop("member_uuids", None)
        permission_ids = validated_data.pop("permission_ids", None)
        access_data = validated_data.pop("access", None)

        group = Group.objects.create(**validated_data)
        if member_uuids is not None:
            group.user_set.set(list(User.objects.filter(uuid__in=member_uuids)))
        if permission_ids is not None:
            group.permissions.set(list(Permission.objects.filter(pk__in=permission_ids)))

        request = self.context.get("request")
        actor = getattr(request, "user", None)
        if access_data is not None:
            StationAccessService.set_group_access(
                group,
                all_stations=access_data.get("all_stations", False),
                categories=access_data.get("categories", ()),
                device_ids=access_data.get("device_ids", ()),
                sub_device_ids=access_data.get("sub_device_ids", ()),
                level=access_data.get("access_level", HistoricalAccessLevel.HISTORY_READ),
                granted_by=actor,
                expires_at=access_data.get("expires_at"),
            )

        UserService.record_audit(
            actor,
            "CREATE",
            group,
            changes={"name": group.name},
        )
        return group

    @transaction.atomic
    def update(self, instance: Group, validated_data):
        member_uuids = validated_data.pop("member_uuids", None)
        permission_ids = validated_data.pop("permission_ids", None)
        access_data = validated_data.pop("access", None)

        instance.name = validated_data.get("name", instance.name)
        instance.save()

        if member_uuids is not None:
            instance.user_set.set(list(User.objects.filter(uuid__in=member_uuids)))
        if permission_ids is not None:
            instance.permissions.set(list(Permission.objects.filter(pk__in=permission_ids)))

        request = self.context.get("request")
        actor = getattr(request, "user", None)
        if access_data is not None:
            StationAccessService.set_group_access(
                instance,
                all_stations=access_data.get("all_stations", False),
                categories=access_data.get("categories", ()),
                device_ids=access_data.get("device_ids", ()),
                sub_device_ids=access_data.get("sub_device_ids", ()),
                level=access_data.get("access_level", HistoricalAccessLevel.HISTORY_READ),
                granted_by=actor,
                expires_at=access_data.get("expires_at"),
            )

        UserService.record_audit(
            actor,
            "UPDATE",
            instance,
            changes={
                "name": instance.name,
                "members_updated": member_uuids is not None,
                "permissions_updated": permission_ids is not None,
                "access_updated": access_data is not None,
            },
        )
        return instance


class AuditLogSerializer(serializers.ModelSerializer):
    user_uuid = serializers.UUIDField(source="user.uuid", read_only=True, default=None)
    username = serializers.CharField(source="user.username", read_only=True, default=None)
    persian_created_at = PersianDateTimeField(
        source="created_at", interval=timedelta(minutes=1), read_only=True
    )

    class Meta:
        model = AuditLog
        fields = [
            "id",
            "user_uuid",
            "username",
            "action",
            "model_name",
            "object_id",
            "changes",
            "created_at",
            "persian_created_at",
        ]


class PermissionSerializer(serializers.ModelSerializer):
    app_label = serializers.CharField(source="content_type.app_label", read_only=True)
    model = serializers.CharField(source="content_type.model", read_only=True)

    class Meta:
        model = Permission
        fields = ["id", "codename", "name", "app_label", "model"]
