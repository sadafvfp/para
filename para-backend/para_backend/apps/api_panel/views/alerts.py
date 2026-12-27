"""Panel REST API views for OfflineDevice & MunicipalityAlert management."""

from __future__ import annotations

from io import BytesIO

from django.core.cache import cache
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import generics, status
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
import xlsxwriter

from para_backend.apps.accounts.permissions import IsSuperUser
from para_backend.apps.accounts.services import UserService
from para_backend.apps.custom.pagination import StandardResultsSetPagination
from para_backend.apps.device.models import (
    MunicipalityAlertConfig,
    MunicipalityAlertState,
    OfflineAlertConfig,
    OfflineDevice,
)
from para_backend.apps.device.models.municipality import MUNICIPALITY_ALERT_OPEN_CACHE_KEY
from para_backend.apps.device.offline_monitoring import OfflineDeviceService
from para_backend.apps.device.utils import ensure_aware_datetime
from para_backend.apps.export.renderer import build_content_disposition
from ..serializers import (
    OfflineAcknowledgeSerializer,
    OfflineBulkAcknowledgeSerializer,
    OfflineReconcileInputSerializer,
    OfflineScanInputSerializer,
    PanelMunicipalityAlertConfigSerializer,
    PanelMunicipalityAlertStateSerializer,
    PanelOfflineAlertConfigSerializer,
    PanelOfflineDeviceSerializer,
)
from .device import _parse_bool, _parse_int


def _parse_dt(raw: str | None):
    if not raw:
        return None
    parsed = parse_datetime(raw.strip())
    return ensure_aware_datetime(parsed) if parsed is not None else None


# ---------------------------------------------------------------------------
# Offline Monitoring Panel Endpoints
# ---------------------------------------------------------------------------


class PanelOfflineAlertConfigView(generics.RetrieveUpdateAPIView):
    """Read or update singleton ``OfflineAlertConfig`` (PUT)."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = PanelOfflineAlertConfigSerializer
    http_method_names = ["get", "put", "head", "options"]

    def get_object(self):
        obj, _ = OfflineAlertConfig.objects.get_or_create(singleton_key=1)
        return obj


class PanelOfflineEventListView(generics.ListAPIView):
    """Paginated list of offline events delegating to ``OfflineDeviceService``."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = PanelOfflineDeviceSerializer
    pagination_class = StandardResultsSetPagination

    def get_queryset(self):
        params = self.request.query_params
        return OfflineDeviceService.list_offline_events(
            user=self.request.user,
            status=(params.get("status") or "all").strip(),
            owner_type=(params.get("owner_type") or None),
            device_type=(params.get("device_type") or None),
            device_id=_parse_int(params.get("device_id")),
            acknowledged=_parse_bool(params.get("acknowledged")),
            start_from=_parse_dt(params.get("start_from")),
            start_to=_parse_dt(params.get("start_to")),
            sync_live=bool(_parse_bool(params.get("sync_live"))),
        )


class PanelOfflineEventDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Inspect, edit notes/dates (PUT), or delete an ``OfflineDevice`` event."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = PanelOfflineDeviceSerializer
    http_method_names = ["get", "put", "delete", "head", "options"]

    def get_queryset(self):
        return OfflineDevice.objects.select_related(
            "device", "sub_device__parent", "acknowledged_by"
        )


class PanelOfflineEventAcknowledgeView(generics.GenericAPIView):
    """Acknowledge a single offline event (and optionally attach operator notes)."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = OfflineAcknowledgeSerializer

    def post(self, request, pk: int, *args, **kwargs):
        get_object_or_404(OfflineDevice, pk=pk)
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        event = OfflineDeviceService.acknowledge(
            pk,
            user=request.user,
            notes=ser.validated_data.get("notes"),
        )
        return Response(
            OfflineDeviceService.serialize_event(event), status=status.HTTP_200_OK
        )


class PanelOfflineEventBulkAcknowledgeView(generics.GenericAPIView):
    """Acknowledge multiple offline events in one call."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = OfflineBulkAcknowledgeSerializer

    def post(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        ids = ser.validated_data["ids"]
        notes = ser.validated_data.get("notes")
        update_kwargs = {
            "acknowledged_at": timezone.now(),
            "acknowledged_by": request.user,
        }
        if notes is not None:
            update_kwargs["notes"] = notes
        updated = OfflineDevice.objects.filter(
            pk__in=ids, acknowledged_at__isnull=True
        ).update(**update_kwargs)
        return Response({"acknowledged_count": updated}, status=status.HTTP_200_OK)


class PanelOfflineNotificationsView(APIView):
    """Live panel bell/badge summary of ongoing offline devices."""

    permission_classes = [IsAuthenticated, IsSuperUser]

    def get(self, request, *args, **kwargs):
        sync_live = _parse_bool(request.query_params.get("sync_live"))
        limit = min(max(_parse_int(request.query_params.get("limit")) or 50, 1), 200)
        payload = OfflineDeviceService.get_panel_notifications(
            user=request.user,
            sync_live=True if sync_live is None else sync_live,
            limit=limit,
        )
        return Response(payload, status=status.HTTP_200_OK)


class PanelOfflineScanView(generics.GenericAPIView):
    """Trigger an immediate ``LatestData`` offline scan."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = OfflineScanInputSerializer

    def post(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        summary = OfflineDeviceService.scan_latest_data(
            send_notifications=ser.validated_data["send_notifications"]
        )
        return Response(summary, status=status.HTTP_200_OK)


class PanelOfflineReconcileView(generics.GenericAPIView):
    """Reconcile offline intervals against raw pre-interpolation hypertable history."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = OfflineReconcileInputSerializer

    def post(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        summary = OfflineDeviceService.reconcile_from_raw_history(
            lookback_hours=ser.validated_data["lookback_hours"]
        )
        return Response(summary, status=status.HTTP_200_OK)


class PanelOfflineExportView(APIView):
    """Export filtered offline events to Excel (.xlsx)."""

    permission_classes = [IsAuthenticated, IsSuperUser]

    def get(self, request, *args, **kwargs):
        params = request.query_params
        qs = OfflineDeviceService.list_offline_events(
            user=request.user,
            status=(params.get("status") or "all").strip(),
            owner_type=(params.get("owner_type") or None),
            device_type=(params.get("device_type") or None),
            device_id=_parse_int(params.get("device_id")),
            acknowledged=_parse_bool(params.get("acknowledged")),
            start_from=_parse_dt(params.get("start_from")),
            start_to=_parse_dt(params.get("start_to")),
        )
        now = timezone.now()
        events = [OfflineDeviceService.serialize_event(ev, now=now) for ev in qs]

        columns = [
            ("id", "ID"),
            ("label", "Device"),
            ("owner_type", "Owner Type"),
            ("province", "Province"),
            ("city", "City"),
            ("station_name", "Station"),
            ("is_ongoing", "Ongoing"),
            ("start_date", "Start Date"),
            ("end_date", "End Date"),
            ("duration_display", "Duration"),
            ("detected_via", "Detected Via"),
            ("acknowledged", "Acknowledged"),
            ("notes", "Notes"),
        ]
        buf = BytesIO()
        wb = xlsxwriter.Workbook(buf, {"in_memory": True})
        ws = wb.add_worksheet("offline_events")
        header_fmt = wb.add_format({"bold": True, "bg_color": "#1F4E78", "font_color": "#FFFFFF"})
        for idx, (_, label) in enumerate(columns):
            ws.write(0, idx, label, header_fmt)
            ws.set_column(idx, idx, 18)
        for r_idx, item in enumerate(events, start=1):
            for c_idx, (key, _) in enumerate(columns):
                val = item.get(key)
                ws.write(r_idx, c_idx, "" if val is None else val)
        ws.freeze_panes(1, 0)
        if events:
            ws.autofilter(0, 0, len(events), len(columns) - 1)
        wb.close()

        response = HttpResponse(
            buf.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = build_content_disposition(
            "offline_events_export.xlsx"
        )
        return response


# ---------------------------------------------------------------------------
# Municipality Alert Panel Endpoints
# ---------------------------------------------------------------------------


class PanelMunicipalityAlertConfigView(generics.RetrieveUpdateAPIView):
    """Read or update singleton ``MunicipalityAlertConfig`` (PUT)."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = PanelMunicipalityAlertConfigSerializer
    http_method_names = ["get", "put", "head", "options"]

    def get_object(self):
        obj, _ = MunicipalityAlertConfig.objects.get_or_create(singleton_key=1)
        return obj


class PanelMunicipalityIncidentListView(generics.ListAPIView):
    """Paginated list of ``MunicipalityAlertState`` error fingerprints."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = PanelMunicipalityAlertStateSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = [
        "fingerprint",
        "endpoint_url",
        "last_error_message",
        "last_response_excerpt",
    ]
    ordering_fields = [
        "last_seen_at",
        "first_seen_at",
        "occurrence_count",
        "status",
    ]
    ordering = ["-last_seen_at"]

    def get_queryset(self):
        qs = MunicipalityAlertState.objects.all()
        params = self.request.query_params
        if params.get("status"):
            qs = qs.filter(status=params["status"].strip())
        if params.get("stage"):
            qs = qs.filter(stage=params["stage"].strip())
        if params.get("category"):
            qs = qs.filter(category=params["category"].strip())
        if params.get("device_type"):
            qs = qs.filter(device_type=params["device_type"].strip())
        mute = _parse_bool(params.get("mute_email"))
        if mute is not None:
            qs = qs.filter(mute_email=mute)
        return qs


class PanelMunicipalityIncidentDetailView(generics.RetrieveUpdateAPIView):
    """Inspect or toggle ``mute_email`` (PUT) on a ``MunicipalityAlertState``."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = PanelMunicipalityAlertStateSerializer
    http_method_names = ["get", "put", "head", "options"]
    queryset = MunicipalityAlertState.objects.all()


class PanelMunicipalityIncidentResolveView(APIView):
    """Manually mark an open municipality alert incident resolved & clear cache."""

    permission_classes = [IsAuthenticated, IsSuperUser]

    def post(self, request, pk: int, *args, **kwargs):
        incident = get_object_or_404(MunicipalityAlertState, pk=pk)
        if incident.status != MunicipalityAlertState.Status.RESOLVED:
            incident.status = MunicipalityAlertState.Status.RESOLVED
            incident.resolved_at = timezone.now()
            incident.save(update_fields=["status", "resolved_at"])
            try:
                cache.delete(MUNICIPALITY_ALERT_OPEN_CACHE_KEY)
            except Exception:
                pass
            UserService.record_audit(
                request.user,
                "RESOLVE",
                incident,
                changes={"fingerprint": incident.fingerprint},
            )
        return Response(
            PanelMunicipalityAlertStateSerializer(incident).data,
            status=status.HTTP_200_OK,
        )


class PanelMunicipalityIncidentMuteView(APIView):
    """Mute or unmute email notifications for a specific error fingerprint."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    mute_value = True

    def post(self, request, pk: int, *args, **kwargs):
        incident = get_object_or_404(MunicipalityAlertState, pk=pk)
        incident.mute_email = bool(self.mute_value)
        incident.save(update_fields=["mute_email"])
        return Response(
            PanelMunicipalityAlertStateSerializer(incident).data,
            status=status.HTTP_200_OK,
        )
