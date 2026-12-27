"""Panel REST API views for Device, SubDevice, and raw measurement management."""

from __future__ import annotations

from datetime import timedelta
from io import BytesIO
from typing import Any

from django.db import IntegrityError, connection
from django.db.models import ProtectedError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_datetime
from rest_framework import generics, status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
import xlsxwriter

from para_backend.apps.accounts.permissions import IsSuperUser
from para_backend.apps.accounts.services import UserService
from para_backend.apps.custom.pagination import StandardResultsSetPagination
from para_backend.apps.device.models import (
    DataStatus,
    Device,
    DeviceCategory,
    DeviceStatus,
    DeviceType,
    Granularity,
    SubDevice,
    SubDeviceType,
)
from para_backend.apps.device.registry import DEVICE_REGISTRY, get_device_spec
from para_backend.apps.device.tasks import refresh_continuous_aggregates
from para_backend.apps.device.utils import ensure_aware_datetime
from para_backend.apps.export.renderer import build_content_disposition
from ..serializers import PanelDeviceSerializer, PanelSubDeviceSerializer

_DEVICE_TYPE_LOOKUP = {code.lower(): code for code in DEVICE_REGISTRY}


def _parse_bool(raw: str | None) -> bool | None:
    if raw is None or raw == "":
        return None
    v = raw.strip().lower()
    if v in ("1", "true", "yes"):
        return True
    if v in ("0", "false", "no"):
        return False
    return None


def _parse_int(raw: str | None) -> int | None:
    if raw is None or raw == "":
        return None
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return None


def _filter_devices_queryset(request):
    qs = Device.objects.prefetch_related("sub_devices")
    params = request.query_params
    if params.get("device_type"):
        qs = qs.filter(device_type=params["device_type"].strip())
    if params.get("category"):
        qs = qs.filter(category=params["category"].strip())
    if params.get("province"):
        qs = qs.filter(province__icontains=params["province"].strip())
    if params.get("city"):
        qs = qs.filter(city__icontains=params["city"].strip())
    if "status" in params and params["status"] != "":
        val = _parse_int(params["status"])
        qs = qs.filter(status=val) if val is not None else qs.none()
    if "device_id" in params and params["device_id"] != "":
        val = _parse_int(params["device_id"])
        qs = qs.filter(device_id=val) if val is not None else qs.none()
    for bool_field in ("is_opm", "interpolate", "forwards_to_municipality"):
        bval = _parse_bool(params.get(bool_field))
        if bval is not None:
            qs = qs.filter(**{bool_field: bval})
    return qs


class PanelDeviceMetadataView(APIView):
    """Returns device/sub-device enums, specs, fields, resolutions, and thresholds."""

    permission_classes = [IsAuthenticated, IsSuperUser]

    def get(self, request, *args, **kwargs):
        specs_summary = {}
        for code, spec in DEVICE_REGISTRY.items():
            specs_summary[code] = {
                "code": spec.code,
                "is_sub_device": spec.is_sub_device,
                "fields": list(spec.measurement_fields),
                "resolutions": dict(spec.resolutions),
                "thresholds": {k: list(v) for k, v in spec.thresholds.items()},
                "has_caggs": bool(spec.cagg_views),
            }
        return Response(
            {
                "device_types": [
                    {"value": v, "label": str(lbl)} for v, lbl in DeviceType.choices
                ],
                "sub_device_types": [
                    {"value": v, "label": str(lbl)} for v, lbl in SubDeviceType.choices
                ],
                "categories": [
                    {"value": v, "label": str(lbl)} for v, lbl in DeviceCategory.choices
                ],
                "device_statuses": [
                    {"value": v, "label": str(lbl)} for v, lbl in DeviceStatus.choices
                ],
                "data_statuses": [
                    {"value": v, "label": str(lbl)} for v, lbl in DataStatus.choices
                ],
                "granularities": [
                    {"value": v, "label": str(lbl)} for v, lbl in Granularity.choices
                ],
                "specs": specs_summary,
            },
            status=status.HTTP_200_OK,
        )


class PanelDeviceListCreateView(generics.ListCreateAPIView):
    """List, filter, search, or create ``device.Device`` stations."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = PanelDeviceSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["device_type", "station_name", "province", "city", "slug"]
    ordering_fields = [
        "id",
        "device_type",
        "device_id",
        "category",
        "status",
        "station_name",
        "province",
        "city",
        "created_at",
    ]
    ordering = ["device_type", "device_id"]

    def get_queryset(self):
        return _filter_devices_queryset(self.request)

    def perform_create(self, serializer):
        device = serializer.save()
        UserService.record_audit(
            self.request.user,
            "CREATE",
            device,
            changes={
                "device_type": device.device_type,
                "device_id": device.device_id,
                "station_name": device.station_name,
                "status": device.status,
            },
        )


class PanelDeviceDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update (PUT), or delete a ``device.Device``."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = PanelDeviceSerializer
    http_method_names = ["get", "put", "delete", "head", "options"]

    def get_queryset(self):
        return Device.objects.prefetch_related("sub_devices")

    def perform_update(self, serializer):
        device = serializer.save()
        UserService.record_audit(
            self.request.user,
            "UPDATE",
            device,
            changes={
                "device_type": device.device_type,
                "device_id": device.device_id,
                "status": device.status,
                "forwards_to_municipality": device.forwards_to_municipality,
                "interpolate": device.interpolate,
            },
        )

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        try:
            snapshot = {
                "device_type": instance.device_type,
                "device_id": instance.device_id,
                "station_name": instance.station_name,
            }
            instance.delete()
            UserService.record_audit(request.user, "DELETE", instance, changes=snapshot)
        except ProtectedError:
            return Response(
                {
                    "detail": (
                        "Cannot delete device while sub-devices or AQMS connections "
                        "still reference it. Remove or reassign them first."
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class PanelDeviceExportView(APIView):
    """
    Export filtered devices to Excel (.xlsx) with optional `?columns=...`
    selection (replaces Django Admin's ``export_as_excel`` action).
    """

    permission_classes = [IsAuthenticated, IsSuperUser]

    _EXPORT_FIELDS = (
        ("id", "ID"),
        ("device_type", "Device Type"),
        ("category", "Category"),
        ("device_id", "Device ID"),
        ("province", "Province"),
        ("city", "City"),
        ("station_name", "Station Name"),
        ("latitude", "Latitude"),
        ("longitude", "Longitude"),
        ("status", "Status"),
        ("is_opm", "IS OPM"),
        ("interpolate", "Interpolate"),
        ("forwards_to_municipality", "Forwards To Municipality"),
        ("slug", "Slug"),
    )

    def get(self, request, *args, **kwargs):
        qs = _filter_devices_queryset(request).order_by("device_type", "device_id")
        allowed = dict(self._EXPORT_FIELDS)

        raw_cols = request.query_params.get("columns", "").strip()
        if raw_cols:
            cols = [c.strip() for c in raw_cols.split(",") if c.strip() in allowed]
        else:
            cols = [k for k, _ in self._EXPORT_FIELDS]
        if not cols:
            cols = [k for k, _ in self._EXPORT_FIELDS]

        buf = BytesIO()
        wb = xlsxwriter.Workbook(buf, {"in_memory": True})
        ws = wb.add_worksheet("devices")
        header_fmt = wb.add_format({"bold": True, "bg_color": "#1F4E78", "font_color": "#FFFFFF"})

        for c_idx, col in enumerate(cols):
            ws.write(0, c_idx, allowed[col], header_fmt)
            ws.set_column(c_idx, c_idx, 18)

        rows = list(qs)
        for r_idx, dev in enumerate(rows, start=1):
            for c_idx, col in enumerate(cols):
                val = getattr(dev, col, "")
                ws.write(r_idx, c_idx, "" if val is None else val)

        ws.freeze_panes(1, 0)
        if cols and rows:
            ws.autofilter(0, 0, len(rows), len(cols) - 1)
        wb.close()

        response = HttpResponse(
            buf.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = build_content_disposition("devices_export.xlsx")
        return response


class PanelSubDeviceListCreateView(generics.ListCreateAPIView):
    """List or create ``device.SubDevice`` records (KIT, MULTI_GAS)."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = PanelSubDeviceSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = [
        "device_type",
        "parent__device_type",
        "parent__station_name",
        "parent__city",
        "parent__province",
    ]
    ordering_fields = ["id", "device_type", "status", "parent__device_id"]
    ordering = ["device_type", "id"]

    def get_queryset(self):
        qs = SubDevice.objects.select_related("parent")
        params = self.request.query_params
        if params.get("device_type"):
            qs = qs.filter(device_type=params["device_type"].strip())
        if "parent" in params and params["parent"] != "":
            val = _parse_int(params["parent"])
            qs = qs.filter(parent_id=val) if val is not None else qs.none()
        if "status" in params and params["status"] != "":
            val = _parse_int(params["status"])
            qs = qs.filter(status=val) if val is not None else qs.none()
        return qs

    def perform_create(self, serializer):
        sub = serializer.save()
        UserService.record_audit(
            self.request.user,
            "CREATE",
            sub,
            changes={"device_type": sub.device_type, "parent_id": sub.parent_id},
        )


class PanelSubDeviceDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update (PUT), or delete a ``device.SubDevice``."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = PanelSubDeviceSerializer
    http_method_names = ["get", "put", "delete", "head", "options"]

    def get_queryset(self):
        return SubDevice.objects.select_related("parent")

    def perform_update(self, serializer):
        sub = serializer.save()
        UserService.record_audit(
            self.request.user,
            "UPDATE",
            sub,
            changes={"device_type": sub.device_type, "status": sub.status},
        )

    def perform_destroy(self, instance):
        UserService.record_audit(
            self.request.user,
            "DELETE",
            instance,
            changes={"device_type": instance.device_type, "parent_id": instance.parent_id},
        )
        instance.delete()


# ---------------------------------------------------------------------------
# Raw Measurement Inspection & Moderation across ALL 11 Device & SubDevice Types
# (supports PRODUCTION, TEST, and SUSPICIOUS statuses + CAGG refresh on edits)
# ---------------------------------------------------------------------------


def _resolve_measurement_spec(raw_type: str):
    code = _DEVICE_TYPE_LOOKUP.get(str(raw_type or "").strip().lower())
    if code is None:
        raise NotFound(f"Unknown device type: {raw_type!r}")
    return get_device_spec(code)


def _serialize_measurement_row(obj, spec) -> dict[str, Any]:
    out: dict[str, Any] = {
        "created_datetime": obj.created_datetime.isoformat()
        if obj.created_datetime
        else None,
        "status": obj.status,
    }
    if spec.is_sub_device:
        out["parent_device_id"] = obj.parent_device_id
        out["parent_device_type"] = obj.parent_device_type
    else:
        out["device_id"] = obj.device_id
    if hasattr(obj, "is_interpolated"):
        out["is_interpolated"] = obj.is_interpolated
    if hasattr(obj, "error_code"):
        out["error_code"] = obj.error_code
    for field_name in spec.measurement_fields:
        out[field_name] = getattr(obj, field_name, None)
    return out


def _trigger_post_edit_refresh(spec, dt):
    if spec.cagg_views and dt is not None:
        start = dt - timedelta(hours=1)
        end = dt + timedelta(hours=1)
        try:
            refresh_continuous_aggregates.delay(
                spec.code, start.isoformat(), end.isoformat()
            )
        except Exception:
            pass


class PanelMeasurementListCreateView(APIView):
    """
    Inspect or insert raw measurements for ANY device or sub-device type across
    all statuses (``0``=PRODUCTION, ``1``=TEST, ``2``=SUSPICIOUS).
    For sub-devices (``kit``, ``multi_gas``), pass ``?parent_device_type=SAPA``.
    """

    permission_classes = [IsAuthenticated, IsSuperUser]

    def _base_filter(self, spec, device_id: int, request) -> dict[str, Any]:
        if spec.is_sub_device:
            parent_type = (request.query_params.get("parent_device_type") or "").strip()
            if parent_type not in DeviceType.values:
                raise ValidationError(
                    {"parent_device_type": "Required valid parent DeviceType for sub-devices."}
                )
            return {
                "parent_device_id": device_id,
                "parent_device_type": parent_type,
            }
        return {"device_id": device_id}

    def get(self, request, device_type: str, device_id: int, *args, **kwargs):
        spec = _resolve_measurement_spec(device_type)
        base_filter = self._base_filter(spec, device_id, request)
        qs = spec.model.objects.filter(**base_filter)

        params = request.query_params
        if "status" in params and params["status"] != "":
            st_val = _parse_int(params["status"])
            qs = qs.filter(status=st_val) if st_val is not None else qs.none()
        if params.get("start_date"):
            dt = parse_datetime(params["start_date"].strip())
            if dt is not None:
                qs = qs.filter(created_datetime__gte=ensure_aware_datetime(dt))
        if params.get("end_date"):
            dt = parse_datetime(params["end_date"].strip())
            if dt is not None:
                qs = qs.filter(created_datetime__lte=ensure_aware_datetime(dt))

        limit = min(max(_parse_int(params.get("limit")) or 100, 1), 1000)
        offset = max(_parse_int(params.get("offset")) or 0, 0)
        order = "created_datetime" if params.get("ordering") == "asc" else "-created_datetime"

        rows = list(qs.order_by(order)[offset : offset + limit])
        return Response(
            {
                "device_type": spec.code,
                "device_id": device_id,
                "count": len(rows),
                "offset": offset,
                "limit": limit,
                "results": [_serialize_measurement_row(r, spec) for r in rows],
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request, device_type: str, device_id: int, *args, **kwargs):
        spec = _resolve_measurement_spec(device_type)
        data = request.data
        raw_dt = data.get("created_datetime")
        parsed_dt = parse_datetime(str(raw_dt)) if raw_dt else None
        if parsed_dt is None:
            raise ValidationError({"created_datetime": "Valid ISO datetime is required."})
        dt = ensure_aware_datetime(parsed_dt)

        row_kwargs: dict[str, Any] = {
            "created_datetime": dt,
            "status": _parse_int(data.get("status"))
            if data.get("status") is not None
            else DataStatus.PRODUCTION,
        }
        if spec.is_sub_device:
            parent_type = str(data.get("parent_device_type") or "").strip()
            if parent_type not in DeviceType.values:
                raise ValidationError(
                    {"parent_device_type": "Valid parent_device_type is required."}
                )
            row_kwargs["parent_device_id"] = device_id
            row_kwargs["parent_device_type"] = parent_type
        else:
            row_kwargs["device_id"] = device_id

        allowed_fields = set(spec.measurement_fields)
        for field_name in allowed_fields:
            if field_name in data:
                val = data[field_name]
                row_kwargs[field_name] = float(val) if val not in (None, "") else None

        try:
            obj = spec.model.objects.create(**row_kwargs)
        except IntegrityError as exc:
            return Response(
                {"detail": f"Measurement already exists at this timestamp: {exc}"},
                status=status.HTTP_409_CONFLICT,
            )

        _trigger_post_edit_refresh(spec, dt)
        return Response(
            _serialize_measurement_row(obj, spec),
            status=status.HTTP_201_CREATED,
        )


class PanelMeasurementDetailView(APIView):
    """Retrieve, update (PUT), or delete a single raw measurement row by timestamp."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    http_method_names = ["get", "put", "delete", "head", "options"]

    def _lookup_kwargs(self, spec, device_id: int, created_datetime: str, request):
        parsed = parse_datetime(created_datetime)
        if parsed is None:
            raise ValidationError({"created_datetime": "Invalid ISO datetime in URL."})
        dt = ensure_aware_datetime(parsed)
        kw: dict[str, Any] = {"created_datetime": dt}
        if spec.is_sub_device:
            parent_type = (request.query_params.get("parent_device_type") or "").strip()
            if parent_type not in DeviceType.values:
                raise ValidationError(
                    {"parent_device_type": "Required valid parent DeviceType for sub-devices."}
                )
            kw["parent_device_id"] = device_id
            kw["parent_device_type"] = parent_type
        else:
            kw["device_id"] = device_id
        return kw, dt

    def get(
        self,
        request,
        device_type: str,
        device_id: int,
        created_datetime: str,
        *args,
        **kwargs,
    ):
        spec = _resolve_measurement_spec(device_type)
        lookup, _ = self._lookup_kwargs(spec, device_id, created_datetime, request)
        obj = get_object_or_404(spec.model, **lookup)
        return Response(_serialize_measurement_row(obj, spec), status=status.HTTP_200_OK)

    def put(
        self,
        request,
        device_type: str,
        device_id: int,
        created_datetime: str,
        *args,
        **kwargs,
    ):
        spec = _resolve_measurement_spec(device_type)
        lookup, dt = self._lookup_kwargs(spec, device_id, created_datetime, request)
        qs = spec.model.objects.filter(**lookup)
        if not qs.exists():
            raise NotFound("Measurement row not found.")

        updates: dict[str, Any] = {}
        allowed_fields = set(spec.measurement_fields)
        for field_name in allowed_fields:
            if field_name in request.data:
                val = request.data[field_name]
                updates[field_name] = float(val) if val not in (None, "") else None
        if "status" in request.data and request.data["status"] is not None:
            st = _parse_int(request.data["status"])
            if st not in DataStatus.values:
                raise ValidationError({"status": "Invalid DataStatus value."})
            updates["status"] = st

        if updates:
            # Direct SQL/queryset update safely supports TimescaleDB CompositePrimaryKey models
            qs.update(**updates)
            _trigger_post_edit_refresh(spec, dt)

        obj = spec.model.objects.get(**lookup)
        return Response(_serialize_measurement_row(obj, spec), status=status.HTTP_200_OK)

    def delete(
        self,
        request,
        device_type: str,
        device_id: int,
        created_datetime: str,
        *args,
        **kwargs,
    ):
        spec = _resolve_measurement_spec(device_type)
        lookup, dt = self._lookup_kwargs(spec, device_id, created_datetime, request)
        deleted, _ = spec.model.objects.filter(**lookup).delete()
        if not deleted:
            raise NotFound("Measurement row not found.")
        _trigger_post_edit_refresh(spec, dt)
        return Response(status=status.HTTP_204_NO_CONTENT)
