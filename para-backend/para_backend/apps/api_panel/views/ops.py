"""Panel REST API views for LatestData inspection, aggregate resync, and Beat schedules."""

from __future__ import annotations

from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from para_backend.apps.accounts.permissions import IsSuperUser
from para_backend.apps.custom.pagination import StandardResultsSetPagination
from para_backend.apps.device.latest_sync import (
    AIR_AGGREGATE_DEVICE_TYPES,
    LatestAggregateSyncService,
)
from para_backend.apps.device.models import LatestData
from para_backend.apps.device.services import ContinuousAggregateService
from para_backend.apps.device.tasks import refresh_continuous_aggregates
from ..serializers import PanelLatestDataSerializer, PanelResyncAggregatesSerializer
from .device import _parse_int


class PanelLatestDataListView(generics.ListAPIView):
    """Inspect cached ``LatestData`` across all granularities & statuses (prod/test/sus)."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = PanelLatestDataSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = [
        "device__station_name",
        "device__city",
        "device__province",
        "device__device_type",
        "sub_device__device_type",
    ]
    ordering_fields = ["created_datetime", "granularity", "status", "device__device_id"]
    ordering = ["-created_datetime", "id"]

    def get_queryset(self):
        qs = LatestData.objects.select_related("device", "sub_device")
        params = self.request.query_params
        if "device" in params and params["device"] != "":
            val = _parse_int(params["device"])
            qs = qs.filter(device_id=val) if val is not None else qs.none()
        if "sub_device" in params and params["sub_device"] != "":
            val = _parse_int(params["sub_device"])
            qs = qs.filter(sub_device_id=val) if val is not None else qs.none()
        if "status" in params and params["status"] != "":
            val = _parse_int(params["status"])
            qs = qs.filter(status=val) if val is not None else qs.none()
        if "granularity" in params and params["granularity"] != "":
            val = _parse_int(params["granularity"])
            qs = qs.filter(granularity=val) if val is not None else qs.none()
        if params.get("device_type"):
            qs = qs.filter(device__device_type=params["device_type"].strip())
        if params.get("category"):
            qs = qs.filter(device__category=params["category"].strip())
        return qs


class PanelLatestDataDetailView(generics.RetrieveDestroyAPIView):
    """Inspect or delete a stale/corrupt ``LatestData`` row."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = PanelLatestDataSerializer
    http_method_names = ["get", "delete", "head", "options"]

    def get_queryset(self):
        return LatestData.objects.select_related("device", "sub_device")


class PanelLatestDataResyncView(generics.GenericAPIView):
    """Trigger CAGG refresh + rolling air backfill + ``LatestData`` sync."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = PanelResyncAggregatesSerializer

    def post(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data

        device_type = data.get("device_type")
        start_dt = data.get("start_datetime")
        end_dt = data.get("end_datetime")
        sync_now = data.get("sync", False)

        if start_dt and end_dt and device_type:
            if sync_now:
                ContinuousAggregateService.refresh_for_device(
                    device_type, start_dt, end_dt
                )
                if device_type in AIR_AGGREGATE_DEVICE_TYPES:
                    LatestAggregateSyncService.backfill_air_rolling_range(
                        device_type, start_dt, end_dt
                    )
                LatestAggregateSyncService.sync_for_device_type(device_type)
                return Response(
                    {"status": "completed", "device_type": device_type},
                    status=status.HTTP_200_OK,
                )
            refresh_continuous_aggregates.delay(
                device_type, start_dt.isoformat(), end_dt.isoformat()
            )
            return Response(
                {"status": "queued", "device_type": device_type},
                status=status.HTTP_202_ACCEPTED,
            )

        if device_type:
            res = LatestAggregateSyncService.sync_for_device_type(device_type)
            return Response(
                {"status": "completed", "device_type": device_type, "result": res},
                status=status.HTTP_200_OK,
            )

        summary = {
            "hourly": LatestAggregateSyncService.sync_hourly_latest(),
            "nowcast": LatestAggregateSyncService.sync_air_nowcast(),
            "rolling_24h": LatestAggregateSyncService.sync_air_rolling_24h(),
            "daily_air": LatestAggregateSyncService.sync_daily_air_latest(),
            "daily_temp": LatestAggregateSyncService.sync_daily_temperature_latest(),
        }
        return Response(
            {"status": "completed", "summary": summary}, status=status.HTTP_200_OK
        )


class PanelPeriodicTaskListView(APIView):
    """List scheduled Celery Beat tasks (from ``django_celery_beat`` DB if installed, else settings)."""

    permission_classes = [IsAuthenticated, IsSuperUser]

    def get(self, request, *args, **kwargs):
        try:
            from django_celery_beat.models import PeriodicTask
        except ImportError:
            items = [
                {
                    "id": None,
                    "name": name,
                    "task": cfg.get("task"),
                    "schedule": str(cfg.get("schedule")),
                    "queue": (cfg.get("options") or {}).get("queue"),
                    "enabled": True,
                    "source": "settings",
                }
                for name, cfg in (getattr(settings, "CELERY_BEAT_SCHEDULE", {}) or {}).items()
            ]
            return Response(
                {"backend": "settings", "count": len(items), "results": items},
                status=status.HTTP_200_OK,
            )

        tasks = PeriodicTask.objects.select_related("crontab", "interval").order_by("name")
        items = [
            {
                "id": t.pk,
                "name": t.name,
                "task": t.task,
                "enabled": t.enabled,
                "queue": t.queue,
                "schedule": str(t.crontab or t.interval or t.clocked or ""),
                "last_run_at": t.last_run_at.isoformat() if t.last_run_at else None,
                "total_run_count": t.total_run_count,
                "description": t.description,
                "source": "database",
            }
            for t in tasks
        ]
        return Response(
            {"backend": "database", "count": len(items), "results": items},
            status=status.HTTP_200_OK,
        )


class PanelPeriodicTaskToggleView(APIView):
    """Enable or disable a ``django_celery_beat.PeriodicTask`` via PUT."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    http_method_names = ["get", "put", "head", "options"]

    def _get_task(self, pk: int):
        try:
            from django_celery_beat.models import PeriodicTask
        except ImportError:
            return None
        return get_object_or_404(PeriodicTask, pk=pk)

    def get(self, request, pk: int, *args, **kwargs):
        task = self._get_task(pk)
        if task is None:
            return Response(
                {"detail": "django-celery-beat is not installed."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(
            {
                "id": task.pk,
                "name": task.name,
                "task": task.task,
                "enabled": task.enabled,
                "queue": task.queue,
                "last_run_at": task.last_run_at.isoformat() if task.last_run_at else None,
                "total_run_count": task.total_run_count,
            },
            status=status.HTTP_200_OK,
        )

    def put(self, request, pk: int, *args, **kwargs):
        task = self._get_task(pk)
        if task is None:
            return Response(
                {"detail": "django-celery-beat is not installed."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        if "enabled" in request.data:
            task.enabled = bool(request.data["enabled"])
        if "description" in request.data and isinstance(request.data["description"], str):
            task.description = request.data["description"]
        task.save()
        return Response(
            {
                "id": task.pk,
                "name": task.name,
                "task": task.task,
                "enabled": task.enabled,
                "queue": task.queue,
                "description": task.description,
            },
            status=status.HTTP_200_OK,
        )
