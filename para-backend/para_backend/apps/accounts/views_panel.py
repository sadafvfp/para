"""Superuser Panel API views for Groups, Group Station Access, Audit Logs, and Permissions."""

from __future__ import annotations

from django.contrib.auth.models import Group, Permission
from django.db.models import Count
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_datetime
from django.utils.translation import gettext_lazy as _
from rest_framework import generics, status
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.response import Response

from para_backend.apps.custom.pagination import StandardResultsSetPagination
from para_backend.apps.device.access_control import StationAccessService
from para_backend.apps.device.models import (
    AccessScope,
    HistoricalAccessLevel,
    StationAccessGrant,
)
from para_backend.apps.device.utils import ensure_aware_datetime
from .models import AuditLog
from .permissions import IsSuperUser
from .serializers.panel import (
    AuditLogSerializer,
    GroupAccessInputSerializer,
    GroupSerializer,
    PermissionSerializer,
)
from .serializers.user import StationAccessGrantCreateSerializer
from .services import UserService


def _groups_queryset():
    return (
        Group.objects.annotate(members_count=Count("user", distinct=True))
        .prefetch_related("user_set", "permissions__content_type", "station_access_grants")
        .order_by("name", "id")
    )


class GroupListCreateView(generics.ListCreateAPIView):
    """List or create ``auth.Group`` records (e.g. ``monitoring`` or customer access groups)."""

    permission_classes = [IsSuperUser]
    serializer_class = GroupSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["name"]
    ordering_fields = ["id", "name", "members_count"]
    ordering = ["name"]

    def get_queryset(self):
        return _groups_queryset()

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        group = serializer.save()
        refreshed = _groups_queryset().get(pk=group.pk)
        return Response(
            self.get_serializer(refreshed).data, status=status.HTTP_201_CREATED
        )


class GroupDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update (PUT), or delete an ``auth.Group``."""

    permission_classes = [IsSuperUser]
    serializer_class = GroupSerializer
    http_method_names = ["get", "put", "delete", "head", "options"]

    def get_queryset(self):
        return _groups_queryset()

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data)
        serializer.is_valid(raise_exception=True)
        group = serializer.save()
        refreshed = _groups_queryset().get(pk=group.pk)
        return Response(self.get_serializer(refreshed).data, status=status.HTTP_200_OK)

    def perform_destroy(self, instance):
        UserService.record_audit(
            self.request.user,
            "DELETE",
            instance,
            changes={"name": instance.name},
        )
        instance.delete()


class GroupAccessView(generics.GenericAPIView):
    """Read or atomically replace a group's station access grants."""

    permission_classes = [IsSuperUser]
    serializer_class = GroupAccessInputSerializer
    queryset = Group.objects.prefetch_related("station_access_grants")

    def get(self, request, *args, **kwargs):
        group = self.get_object()
        level = request.query_params.get(
            "access_level", HistoricalAccessLevel.HISTORY_READ
        )
        if level not in HistoricalAccessLevel.values:
            return Response(
                {"access_level": [_("Invalid access level.")]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(StationAccessService.get_group_access_summary(group, level=level))

    def put(self, request, *args, **kwargs):
        group = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        summary = StationAccessService.set_group_access(
            group,
            all_stations=data.get("all_stations", False),
            categories=data.get("categories", ()),
            device_ids=data.get("device_ids", ()),
            sub_device_ids=data.get("sub_device_ids", ()),
            level=data.get("access_level", HistoricalAccessLevel.HISTORY_READ),
            granted_by=request.user,
            expires_at=data.get("expires_at"),
        )
        UserService.record_audit(
            request.user,
            "UPDATE_GROUP_ACCESS",
            group,
            changes={
                "group_id": group.pk,
                "group_name": group.name,
                "access_level": summary["access_level"],
                "all_stations": summary["all_stations"],
                "categories": summary["categories"],
                "device_ids": summary["device_ids"],
                "sub_device_ids": summary["sub_device_ids"],
            },
        )
        return Response(summary, status=status.HTTP_200_OK)


class GroupAccessGrantCreateView(generics.GenericAPIView):
    """Add one explicit station access grant to a group (idempotent)."""

    permission_classes = [IsSuperUser]
    serializer_class = StationAccessGrantCreateSerializer
    queryset = Group.objects.all()

    def post(self, request, *args, **kwargs):
        group = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        scope = data["scope"]
        common = {
            "group": group,
            "level": data.get("access_level", HistoricalAccessLevel.HISTORY_READ),
            "granted_by": request.user,
            "expires_at": data.get("expires_at"),
            "notes": data.get("notes", ""),
        }
        if scope == AccessScope.ALL:
            grant = StationAccessService.grant_all(**common)
        elif scope == AccessScope.CATEGORY:
            grant = StationAccessService.grant_category(data["category"], **common)
        elif scope == AccessScope.DEVICE:
            grant = StationAccessService.grant_device(data["device"], **common)
        else:
            grant = StationAccessService.grant_sub_device(data["sub_device"], **common)

        UserService.record_audit(
            request.user,
            "GRANT_GROUP_ACCESS",
            grant,
            changes={
                "group_id": group.pk,
                "group_name": group.name,
                "scope": grant.scope,
                "category": grant.category,
                "device_id": grant.device_id,
                "sub_device_id": grant.sub_device_id,
                "access_level": grant.access_level,
            },
        )
        summary = StationAccessService.get_group_access_summary(
            group, level=grant.access_level
        )
        return Response(
            {"grant_id": grant.pk, "access": summary},
            status=status.HTTP_201_CREATED,
        )


class GroupAccessGrantDeleteView(generics.GenericAPIView):
    """Revoke one explicit access grant from a group."""

    permission_classes = [IsSuperUser]
    queryset = Group.objects.all()

    def delete(self, request, *args, **kwargs):
        group = self.get_object()
        grant = get_object_or_404(
            StationAccessGrant,
            pk=kwargs["grant_id"],
            group=group,
        )
        access_level = grant.access_level
        UserService.record_audit(
            request.user,
            "REVOKE_GROUP_ACCESS",
            grant,
            changes={
                "group_id": group.pk,
                "group_name": group.name,
                "scope": grant.scope,
                "category": grant.category,
                "device_id": grant.device_id,
                "sub_device_id": grant.sub_device_id,
                "access_level": access_level,
            },
        )
        StationAccessService.revoke_grant(grant)
        return Response(
            StationAccessService.get_group_access_summary(group, level=access_level),
            status=status.HTTP_200_OK,
        )


class AuditLogListView(generics.ListAPIView):
    """Paginated, filterable read-only audit trail viewer for superusers."""

    permission_classes = [IsSuperUser]
    serializer_class = AuditLogSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["user__username", "action", "model_name", "object_id"]
    ordering_fields = ["id", "created_at", "action", "model_name"]
    ordering = ["-created_at", "-id"]

    def get_queryset(self):
        qs = AuditLog.objects.select_related("user")
        params = self.request.query_params
        if params.get("action"):
            qs = qs.filter(action=params["action"].strip())
        if params.get("model_name"):
            qs = qs.filter(model_name__icontains=params["model_name"].strip())
        if params.get("object_id"):
            qs = qs.filter(object_id=params["object_id"].strip())
        if params.get("user_uuid"):
            qs = qs.filter(user__uuid=params["user_uuid"].strip())
        if params.get("start_date"):
            dt = parse_datetime(params["start_date"].strip())
            if dt is not None:
                qs = qs.filter(created_at__gte=ensure_aware_datetime(dt))
        if params.get("end_date"):
            dt = parse_datetime(params["end_date"].strip())
            if dt is not None:
                qs = qs.filter(created_at__lte=ensure_aware_datetime(dt))
        return qs


class PermissionListView(generics.ListAPIView):
    """Read-only list of Django ``auth.Permission`` records for group/role administration."""

    permission_classes = [IsSuperUser]
    serializer_class = PermissionSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["codename", "name", "content_type__app_label", "content_type__model"]
    ordering = ["content_type__app_label", "content_type__model", "codename"]

    def get_queryset(self):
        qs = Permission.objects.select_related("content_type")
        params = self.request.query_params
        if params.get("app_label"):
            qs = qs.filter(content_type__app_label=params["app_label"].strip())
        if params.get("model"):
            qs = qs.filter(content_type__model=params["model"].strip())
        return qs
