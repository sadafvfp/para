from functools import cached_property
import logging

from django.db import DatabaseError, InterfaceError, OperationalError, transaction
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from ...device.models import DataStatus, DeviceType
from ...device.offline_monitoring import OfflineDeviceService
from ...device.permissions import DeviceIsActive
from ...device.registry import get_device_spec
from ...device.services import HistoryDataService, InfoService, IngestionService
from ...device.tasks import (
    forward_reading_to_municipality,
    history_data_store,
)
from ..serializers import (
    build_batch_serializer,
    build_online_serializer,
    normalize_wire_mapping,
)

logger = logging.getLogger(__name__)


class _BaseDeviceIngestionMixin:
    permission_classes = [DeviceIsActive]
    authentication_classes = []
    device_code = None

    @cached_property
    def device_spec(self):
        return get_device_spec(self.device_code)

    def _raw_payload(self):
        if self.request.method == "GET":
            return getattr(self.request, "query_params", self.request.GET)
        return getattr(self.request, "data", self.request.POST)

    @cached_property
    def normalized_data(self):
        raw = self._raw_payload()
        if not isinstance(raw, dict):
            raise ValidationError({"detail": "Invalid payload format."})
        return normalize_wire_mapping(raw, self.device_spec)

    def get_device_id(self):
        device_id = self.normalized_data.get("device_id")
        if isinstance(device_id, (list, tuple)):
            device_id = device_id[0] if device_id else None
        if device_id in (None, ""):
            raise ValidationError({"device_id": "This parameter is required."})
        if isinstance(device_id, (bool, float)):
            raise ValidationError({"device_id": "Must be a valid integer."})
        try:
            value = int(device_id)
        except (TypeError, ValueError):
            raise ValidationError({"device_id": "Must be a valid integer."})
        if value < 1:
            raise ValidationError({"device_id": "Must be a positive integer."})
        return value

    def get_parent_device_type(self):
        parent_type = self.normalized_data.get("device")
        if isinstance(parent_type, (list, tuple)):
            parent_type = parent_type[0] if parent_type else None
        if parent_type in (None, ""):
            raise ValidationError({"device": "This parameter is required."})
        if parent_type not in DeviceType.values:
            raise ValidationError({"device": "Unknown device type."})
        return parent_type

    @cached_property
    def device_info(self):
        device_id = self.get_device_id()
        parent_type = (
            self.get_parent_device_type() if self.device_spec.is_sub_device else None
        )
        return InfoService.resolve_owner(
            self.device_spec,
            device_id=device_id,
            parent_device_type=parent_type,
        )


class BaseInsertDataAPIView(_BaseDeviceIngestionMixin, GenericAPIView):
    """Spec-driven online ingestion view supporting both main devices and sub-devices."""

    min_gap_map = None
    sensor_threshold = None

    def get_serializer_class(self):
        return build_online_serializer(self.device_spec.code)

    def get(self, request, *args, **kwargs):
        return self._insert(self.normalized_data)

    def post(self, request, *args, **kwargs):
        return self._insert(self.normalized_data)

    def _insert(self, data):
        serializer = self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)
        device_info = self.device_info
        spec = self.device_spec

        # Keep LatestData update atomic with history_data_store enqueue so a broker
        # failure rolls back LatestData instead of silently losing the historical reading.
        with transaction.atomic():
            validated_data = IngestionService.prepare_reading(
                device_info,
                serializer.validated_data,
                spec=spec,
                min_gap_map=self.min_gap_map,
                sensor_threshold=self.sensor_threshold,
            )
            data_status = validated_data.pop("status")
            prev_datetime = validated_data.pop("_prev_datetime")
            prev_data = validated_data.pop("_prev_data")
            new_datetime = validated_data["created_datetime"]

            # Track real offline intervals BEFORE history_data_store interpolates gaps.
            # Healthy steady-state readings short-circuit with 0 DB queries and 0 savepoints;
            # only actual gap/recovery checks open an isolated savepoint so any transient DB
            # error never poisons the outer ingestion transaction.
            try:
                needs_offline_check, offline_cfg = (
                    OfflineDeviceService.should_check_during_online_insert(
                        device_info,
                        prev_status_dt=prev_datetime,
                        new_dt=new_datetime,
                    )
                )
                if needs_offline_check:
                    with transaction.atomic():
                        _, prev_real_seen_at = (
                            OfflineDeviceService.compute_prev_real_seen_during_online_insert(
                                device_info,
                                current_status=data_status,
                                prev_status_dt=prev_datetime,
                                new_dt=new_datetime,
                                config=offline_cfg,
                            )
                        )
                        OfflineDeviceService.handle_online_reading(
                            device_info,
                            seen_at=new_datetime,
                            prev_real_seen_at=prev_real_seen_at,
                            send_notifications=False,
                        )
            except Exception:
                logger.exception(
                    "Failed to update offline tracking during online insert for %s",
                    spec.code,
                )

            celery_payload = {
                **validated_data,
                "created_datetime": new_datetime.isoformat(),
            }

            history_data_store.delay(
                spec.code,
                device_info.interpolate,
                data_status,
                celery_payload,
                prev_datetime.isoformat() if prev_datetime else None,
                prev_data,
                spec.interpolation_interval.total_seconds(),
                spec.interpolation_max_gap.total_seconds(),
            )

        # Forward to municipality strictly AFTER LatestData commit & history enqueue
        # succeed, so a history broker failure never produces duplicate forwards and
        # row locks are never held across extra AMQP calls.
        if (
            device_info.forwards_to_municipality
            and data_status == DataStatus.PRODUCTION
        ):
            try:
                forward_reading_to_municipality.delay(spec.code, celery_payload)
            except Exception:
                logger.exception(
                    "Failed to enqueue municipality forwarding task for %s (device_id=%s)",
                    spec.code,
                    validated_data.get("device_id")
                    or validated_data.get("parent_device_id"),
                )

        return Response("Done", status=status.HTTP_200_OK)


class BaseBatchIngestionAPIView(_BaseDeviceIngestionMixin, GenericAPIView):
    """
    Spec-driven synchronous batch ingestion view supporting all main devices and sub-devices.
    Commits historical rows and LatestData atomically before returning 200 OK so edge
    devices only clear their local retry buffer after durable persistence.
    """

    def get_serializer_class(self):
        return build_batch_serializer(self.device_spec.code)

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=self.normalized_data)
        serializer.is_valid(raise_exception=True)

        try:
            result = HistoryDataService.process_batch(
                spec=self.device_spec,
                device_info=self.device_info,
                validated_payload=serializer.validated_data,
            )
        except (OperationalError, DatabaseError, InterfaceError):
            logger.exception(
                "Batch insert failed for %s (device_id=%s)",
                self.device_spec.code,
                serializer.validated_data.get("device_id"),
            )
            return Response(
                {"detail": "Database temporarily unavailable. Please retry this batch."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response(result, status=status.HTTP_200_OK)
