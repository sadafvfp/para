"""Superuser Panel REST API views for the AQMS outbound subsystem."""

from __future__ import annotations

from datetime import timedelta

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import ProtectedError
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_datetime
from rest_framework import generics, status
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from para_backend.apps.accounts.permissions import IsSuperUser
from para_backend.apps.custom.pagination import StandardResultsSetPagination
from para_backend.apps.device.utils import ensure_aware_datetime
from ..models import (
    AQMSAuthLog,
    AQMSConfig,
    AQMSCredential,
    AQMSCredentialAssignmentHistory,
    AQMSDeviceConnection,
    AQMSPendingHour,
    AQMSSubmissionLog,
    AuthTrigger,
    EnqueueReason,
)
from ..selectors import (
    get_connections_queryset,
    get_credentials_queryset,
    get_outbound_dashboard_summary,
)
from ..serializers import (
    AQMSAuthLogSerializer,
    AQMSConfigSerializer,
    AQMSCredentialAssignmentHistorySerializer,
    AQMSCredentialSerializer,
    AQMSDeviceConnectionSerializer,
    AQMSPendingHourSerializer,
    AQMSSubmissionLogSerializer,
    BackfillRangeSerializer,
    ReassignCredentialSerializer,
    RetryPendingSerializer,
)
from ..services import (
    AQMSAuthService,
    AQMSCredentialAssignmentService,
    AQMSRecoveryService,
)
from ..services.outbound.aggregation_service import format_aqms_date_label
from ..tasks import process_device_aqms_queue


def _parse_optional_warning_days(request) -> int | None:
    raw = request.query_params.get("warning_days")
    if raw is None or raw == "":
        return None
    try:
        val = int(raw)
        if 1 <= val <= 365:
            return val
    except ValueError:
        pass
    return None


def _parse_optional_bool(raw: str | None) -> bool | None:
    if raw is None or raw == "":
        return None
    lowered = raw.strip().lower()
    if lowered in ("1", "true", "yes"):
        return True
    if lowered in ("0", "false", "no"):
        return False
    return None


def _parse_optional_int(raw: str | None) -> int | None:
    if raw is None or raw == "":
        return None
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return None


def _parse_optional_datetime(raw: str | None):
    if not raw:
        return None
    parsed = parse_datetime(raw.strip())
    return ensure_aware_datetime(parsed) if parsed is not None else None


class AQMSOutboundSummaryView(APIView):
    """High-level diagnostics & health summary for the AQMS management panel."""

    permission_classes = [IsAuthenticated, IsSuperUser]

    def get(self, request, *args, **kwargs):
        warning_days = _parse_optional_warning_days(request)
        return Response(
            get_outbound_dashboard_summary(warning_days=warning_days),
            status=status.HTTP_200_OK,
        )


class AQMSConfigView(generics.RetrieveUpdateAPIView):
    """Read or update the singleton ``AQMSConfig`` (PUT only; PATCH disabled globally)."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = AQMSConfigSerializer
    http_method_names = ["get", "put", "head", "options"]

    def get_object(self):
        obj, _ = AQMSConfig.objects.get_or_create(singleton_key=1)
        return obj


class AQMSCredentialListCreateView(generics.ListCreateAPIView):
    """List AQMS credentials (with expiry warnings & counts) or create a new one."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = AQMSCredentialSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["label", "username"]
    ordering_fields = [
        "label",
        "username",
        "expiration_date",
        "auth_status",
        "last_auth_success_at",
        "created_at",
    ]
    ordering = ["label", "id"]

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx["warning_days"] = _parse_optional_warning_days(self.request)
        return ctx

    def get_queryset(self):
        qs = get_credentials_queryset()
        auth_status = self.request.query_params.get("auth_status")
        if auth_status:
            qs = qs.filter(auth_status=auth_status.strip())
        is_active = _parse_optional_bool(self.request.query_params.get("is_active"))
        if is_active is not None:
            qs = qs.filter(is_active=is_active)
        return qs


class AQMSCredentialDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Inspect, update/rotate secrets (PUT), or delete an unassigned AQMS credential."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = AQMSCredentialSerializer
    http_method_names = ["get", "put", "delete", "head", "options"]

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx["warning_days"] = _parse_optional_warning_days(self.request)
        return ctx

    def get_queryset(self):
        return get_credentials_queryset()

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        try:
            instance.delete()
        except ProtectedError:
            return Response(
                {
                    "detail": (
                        "Cannot delete credential while devices are still assigned to it. "
                        "Reassign or remove connected devices first."
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class AQMSCredentialTestAuthView(APIView):
    """Run a live authentication check against AQMS for a specific credential."""

    permission_classes = [IsAuthenticated, IsSuperUser]

    def post(self, request, pk: int, *args, **kwargs):
        credential = get_object_or_404(AQMSCredential, pk=pk)
        result = AQMSAuthService.test_credential(
            credential, trigger=AuthTrigger.MANUAL_TEST
        )
        for conn_id in result.get("unpaused_connection_ids") or ():
            process_device_aqms_queue.delay(conn_id)
        return Response(result, status=status.HTTP_200_OK)


class AQMSDeviceConnectionListCreateView(generics.ListCreateAPIView):
    """List AQMS device connections with diagnostics/pending counts or create a new one."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = AQMSDeviceConnectionSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = [
        "aqms_name",
        "external_station_name",
        "device__station_name",
        "device__city",
        "device__province",
    ]
    ordering_fields = [
        "aqms_id",
        "aqms_name",
        "connection_health",
        "first_data_sent",
        "last_data_sent",
        "last_submitted_hour",
        "next_retry_at",
    ]
    ordering = ["aqms_id"]

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx["warning_days"] = _parse_optional_warning_days(self.request)
        return ctx

    def get_queryset(self):
        qs = get_connections_queryset()
        params = self.request.query_params
        if "credential" in params and params["credential"] != "":
            val = _parse_optional_int(params["credential"])
            qs = qs.filter(credential_id=val) if val is not None else qs.none()
        if "device" in params and params["device"] != "":
            val = _parse_optional_int(params["device"])
            qs = qs.filter(device_id=val) if val is not None else qs.none()
        if "aqms_id" in params and params["aqms_id"] != "":
            val = _parse_optional_int(params["aqms_id"])
            qs = qs.filter(aqms_id=val) if val is not None else qs.none()
        if params.get("connection_health"):
            qs = qs.filter(connection_health=params["connection_health"].strip())
        if params.get("data_source"):
            qs = qs.filter(data_source=params["data_source"].strip())
        is_active = _parse_optional_bool(params.get("is_active"))
        if is_active is not None:
            qs = qs.filter(is_active=is_active)
        return qs


class AQMSDeviceConnectionDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Inspect, update (PUT), or delete an AQMS device connection."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = AQMSDeviceConnectionSerializer
    http_method_names = ["get", "put", "delete", "head", "options"]

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx["warning_days"] = _parse_optional_warning_days(self.request)
        return ctx

    def get_queryset(self):
        return get_connections_queryset()

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = serializer.save()
        refreshed = self.get_queryset().get(pk=updated.pk)
        return Response(self.get_serializer(refreshed).data, status=status.HTTP_200_OK)


class AQMSReassignCredentialView(generics.GenericAPIView):
    """
    Atomically reassign a device connection to a new AQMS credential, record
    assignment history, unpause pending hours, and trigger recovery under the
    newest credential.
    """

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = ReassignCredentialSerializer

    def post(self, request, pk: int, *args, **kwargs):
        get_object_or_404(AQMSDeviceConnection, pk=pk)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            result = AQMSCredentialAssignmentService.reassign_credential(
                pk,
                data["credential"],
                assigned_by=request.user,
                reason=data.get("reason", ""),
            )
        except DjangoValidationError as exc:
            return Response(
                exc.message_dict or {"detail": exc.messages},
                status=status.HTTP_400_BAD_REQUEST,
            )

        dispatched = False
        if (
            data.get("dispatch_immediately", True)
            and result.connection.is_active
            and result.connection.credential is not None
            and not result.connection.credential.is_submission_blocked()
            and AQMSRecoveryService.has_more_due_work(result.connection.pk)
        ):
            transaction.on_commit(
                lambda cid=result.connection.pk: process_device_aqms_queue.delay(cid)
            )
            dispatched = True

        refreshed = get_connections_queryset().get(pk=result.connection.pk)
        return Response(
            {
                "changed": result.changed,
                "previous_credential_id": result.previous_credential_id,
                "new_credential_id": result.new_credential_id,
                "unpaused_hours_count": result.unpaused_hours_count,
                "recovery_dispatched": dispatched,
                "connection": AQMSDeviceConnectionSerializer(
                    refreshed, context={"request": request}
                ).data,
            },
            status=status.HTTP_200_OK,
        )


class AQMSAssignmentHistoryListView(generics.ListAPIView):
    """Audit trail of credential assignments for a specific device connection."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = AQMSCredentialAssignmentHistorySerializer
    pagination_class = StandardResultsSetPagination

    def get_queryset(self):
        conn = get_object_or_404(AQMSDeviceConnection, pk=self.kwargs["pk"])
        return (
            AQMSCredentialAssignmentHistory.objects.filter(connection=conn)
            .select_related("previous_credential", "new_credential", "assigned_by")
            .order_by("-assigned_at", "-id")
        )


class AQMSBackfillConnectionView(generics.GenericAPIView):
    """Enqueue an explicit historical time range for backfill or corrected re-send."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = BackfillRangeSerializer

    def post(self, request, pk: int, *args, **kwargs):
        conn = get_object_or_404(
            AQMSDeviceConnection.objects.select_related("credential"), pk=pk
        )
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        count = AQMSRecoveryService.enqueue_range(
            conn,
            data["bucket_start"],
            data["bucket_end"],
            reason=EnqueueReason.MANUAL_BACKFILL,
            reset_existing=data.get("reset_existing", True),
        )
        dispatched = False
        if (
            count > 0
            and data.get("dispatch_immediately", True)
            and conn.is_active
            and conn.credential is not None
            and not conn.credential.is_submission_blocked()
        ):
            process_device_aqms_queue.delay(conn.pk)
            dispatched = True

        return Response(
            {
                "connection_id": conn.pk,
                "enqueued_hours": count,
                "enqueued_bucket_start": data["bucket_start"],
                "enqueued_bucket_end": data["bucket_end"],
                "enqueued_aqms_start_label": format_aqms_date_label(data["bucket_start"]),
                "enqueued_aqms_end_label": format_aqms_date_label(data["bucket_end"]),
                "dispatched": dispatched,
            },
            status=status.HTTP_200_OK,
        )


class AQMSRetryPendingConnectionView(generics.GenericAPIView):
    """Retry failed, permanent-error, or needs-correction pending hours for a device."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = RetryPendingSerializer

    def post(self, request, pk: int, *args, **kwargs):
        conn = get_object_or_404(
            AQMSDeviceConnection.objects.select_related("credential"), pk=pk
        )
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        count = AQMSRecoveryService.retry_hours_for_connection(
            conn,
            statuses=data.get("statuses"),
            pending_hour_ids=data.get("pending_hour_ids"),
        )
        dispatched = False
        if (
            count > 0
            and data.get("dispatch_immediately", True)
            and conn.is_active
            and conn.credential is not None
            and not conn.credential.is_submission_blocked()
        ):
            process_device_aqms_queue.delay(conn.pk)
            dispatched = True

        return Response(
            {
                "connection_id": conn.pk,
                "requeued_hours": count,
                "dispatched": dispatched,
            },
            status=status.HTTP_200_OK,
        )


class AQMSPendingHourListView(generics.ListAPIView):
    """Paginated list of pending historical measurement hours across devices."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = AQMSPendingHourSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [OrderingFilter]
    ordering_fields = [
        "measurement_hour",
        "status",
        "attempt_count",
        "next_retry_at",
        "first_enqueued_at",
    ]
    ordering = ["measurement_hour", "id"]

    def get_queryset(self):
        qs = AQMSPendingHour.objects.select_related(
            "connection", "connection__device"
        )
        params = self.request.query_params
        if "connection" in params and params["connection"] != "":
            val = _parse_optional_int(params["connection"])
            qs = qs.filter(connection_id=val) if val is not None else qs.none()
        if "device" in params and params["device"] != "":
            val = _parse_optional_int(params["device"])
            qs = qs.filter(connection__device_id=val) if val is not None else qs.none()
        if "credential" in params and params["credential"] != "":
            val = _parse_optional_int(params["credential"])
            qs = qs.filter(connection__credential_id=val) if val is not None else qs.none()
        if params.get("status"):
            qs = qs.filter(status=params["status"].strip())
        if params.get("error_category"):
            qs = qs.filter(last_error_category=params["error_category"].strip())
        start_dt = _parse_optional_datetime(params.get("start_date"))
        if start_dt is not None:
            qs = qs.filter(measurement_hour__gte=start_dt)
        end_dt = _parse_optional_datetime(params.get("end_date"))
        if end_dt is not None:
            qs = qs.filter(measurement_hour__lte=end_dt)
        aqms_start_dt = _parse_optional_datetime(params.get("aqms_start_date"))
        if aqms_start_dt is not None:
            qs = qs.filter(measurement_hour__gte=aqms_start_dt - timedelta(hours=1))
        aqms_end_dt = _parse_optional_datetime(params.get("aqms_end_date"))
        if aqms_end_dt is not None:
            qs = qs.filter(measurement_hour__lte=aqms_end_dt - timedelta(hours=1))
        return qs


class AQMSPendingHourDetailView(generics.RetrieveDestroyAPIView):
    """Inspect or delete an individual pending hour (e.g. discard permanently invalid row)."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = AQMSPendingHourSerializer
    http_method_names = ["get", "delete", "head", "options"]

    def get_queryset(self):
        return AQMSPendingHour.objects.select_related(
            "connection", "connection__device"
        )


class AQMSAuthLogListView(generics.ListAPIView):
    """Paginated authentication logs filterable by credential, outcome, stage, and date."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = AQMSAuthLogSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [OrderingFilter]
    ordering_fields = ["created_at", "outcome", "http_status", "duration_ms"]
    ordering = ["-created_at", "-id"]

    def get_queryset(self):
        qs = AQMSAuthLog.objects.select_related("credential")
        params = self.request.query_params
        if "credential" in params and params["credential"] != "":
            val = _parse_optional_int(params["credential"])
            qs = qs.filter(credential_id=val) if val is not None else qs.none()
        if params.get("outcome"):
            qs = qs.filter(outcome=params["outcome"].strip())
        if params.get("failure_stage"):
            qs = qs.filter(failure_stage=params["failure_stage"].strip())
        if params.get("error_category"):
            qs = qs.filter(error_category=params["error_category"].strip())
        start_dt = _parse_optional_datetime(params.get("start_date"))
        if start_dt is not None:
            qs = qs.filter(created_at__gte=start_dt)
        end_dt = _parse_optional_datetime(params.get("end_date"))
        if end_dt is not None:
            qs = qs.filter(created_at__lte=end_dt)
        return qs


class AQMSSubmissionLogListView(generics.ListAPIView):
    """Paginated submission logs filterable by connection, device, credential, outcome, stage."""

    permission_classes = [IsAuthenticated, IsSuperUser]
    serializer_class = AQMSSubmissionLogSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [OrderingFilter]
    ordering_fields = [
        "created_at",
        "outcome",
        "http_status",
        "duration_ms",
        "record_count",
        "accepted_count",
    ]
    ordering = ["-created_at", "-id"]

    def get_queryset(self):
        qs = AQMSSubmissionLog.objects.select_related(
            "connection", "connection__device", "device", "credential"
        )
        params = self.request.query_params
        if "connection" in params and params["connection"] != "":
            val = _parse_optional_int(params["connection"])
            qs = qs.filter(connection_id=val) if val is not None else qs.none()
        if "device" in params and params["device"] != "":
            val = _parse_optional_int(params["device"])
            qs = qs.filter(device_id=val) if val is not None else qs.none()
        if "credential" in params and params["credential"] != "":
            val = _parse_optional_int(params["credential"])
            qs = qs.filter(credential_id=val) if val is not None else qs.none()
        if "aqms_id" in params and params["aqms_id"] != "":
            val = _parse_optional_int(params["aqms_id"])
            qs = qs.filter(aqms_id_snapshot=val) if val is not None else qs.none()
        if params.get("outcome"):
            qs = qs.filter(outcome=params["outcome"].strip())
        if params.get("failure_stage"):
            qs = qs.filter(failure_stage=params["failure_stage"].strip())
        if params.get("error_category"):
            qs = qs.filter(error_category=params["error_category"].strip())
        is_backfill = _parse_optional_bool(params.get("is_backfill"))
        if is_backfill is not None:
            qs = qs.filter(is_backfill=is_backfill)
        start_dt = _parse_optional_datetime(params.get("start_date"))
        if start_dt is not None:
            qs = qs.filter(created_at__gte=start_dt)
        end_dt = _parse_optional_datetime(params.get("end_date"))
        if end_dt is not None:
            qs = qs.filter(created_at__lte=end_dt)
        return qs
