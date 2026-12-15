from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import logging
import math
import os
import re

from django.db import DatabaseError, OperationalError, connections, transaction
from psycopg2.extras import execute_values
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

logger = logging.getLogger("web")

# Fixed UTC+03:30 (Iran abolished DST). Using a fixed offset guarantees incoming
# "+03:30" timestamps simply have their timezone stripped without any risk of
# legacy tzdata (+04:30 summer DST) shifting wall-clock values.
TEHRAN_TZ = timezone(timedelta(hours=3, minutes=30))

DATA_STATUS_PRODUCTION = 0
DATA_STATUS_TEST = 1
DATA_STATUS_SUSPICIOUS = 2

MAX_BATCH_RECORDS = int(os.environ.get("BATCH_MAX_RECORDS", 500))
MAX_FUTURE_SKEW = timedelta(minutes=5)
MAX_ERROR_CODE = 32767  # PostgreSQL SMALLINT upper bound
BULK_INSERT_PAGE_SIZE = 500
CAGG_AUTO_REFRESH_LOOKBACK = timedelta(days=3)

_SAFE_IDENTIFIER_RE = re.compile(r"^[a-z_][a-z0-9_]*$")


@dataclass(frozen=True)
class BatchDeviceSpec:
    device_type: str
    table_name: str
    measurement_fields: tuple

    def __post_init__(self):
        if not _SAFE_IDENTIFIER_RE.match(self.table_name):
            raise ValueError(f"Unsafe table identifier: {self.table_name!r}")
        for field in self.measurement_fields:
            if not _SAFE_IDENTIFIER_RE.match(field):
                raise ValueError(f"Unsafe column identifier: {field!r}")


BATCH_DEVICE_SPECS = {
    "SAPA": BatchDeviceSpec(
        device_type="SAPA",
        table_name="device_sapa",
        measurement_fields=(
            "pm10",
            "pm25",
            "so2",
            "no2",
            "o3",
            "co",
            "temperature",
            "humidity",
        ),
    ),
    "OSPM": BatchDeviceSpec(
        device_type="OSPM",
        table_name="device_ospm",
        measurement_fields=(
            "pm10",
            "pm25",
            "temperature",
            "humidity",
        ),
    ),
    "ESPS": BatchDeviceSpec(
        device_type="ESPS",
        table_name="device_esps",
        measurement_fields=(
            "pm10",
            "pm25",
            "temperature",
            "humidity",
        ),
    ),
}


def now_tehran_naive():
    """Return current Asia/Tehran wall-clock time as a naive datetime (matches USE_TZ=False DB)."""
    return datetime.now(TEHRAN_TZ).replace(tzinfo=None)


def normalize_three_minute_naive_tehran(dt):
    """
    Convert ``dt`` to Asia/Tehran local naive datetime and floor it to the 3-minute bucket.
    Offset-aware timestamps are converted to Asia/Tehran first; naive timestamps are assumed
    to already be in Asia/Tehran local time.
    """
    if dt is None:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(TEHRAN_TZ).replace(tzinfo=None)
    minute = (dt.minute // 3) * 3
    return dt.replace(minute=minute, second=0, microsecond=0)


class StrictIntegerField(serializers.IntegerField):
    """IntegerField that rejects booleans (since isinstance(True, int) is True in Python)."""

    def to_internal_value(self, data):
        if isinstance(data, bool):
            self.fail("invalid")
        return super().to_internal_value(data)


class FiniteFloatField(serializers.FloatField):
    """FloatField that rejects booleans, NaN, and +/-Infinity."""

    default_error_messages = {
        "not_finite": "A finite numeric value is required.",
    }

    def to_internal_value(self, data):
        if isinstance(data, bool):
            self.fail("invalid")
        value = super().to_internal_value(data)
        if not math.isfinite(value):
            self.fail("not_finite")
        return value


class ErrorCodeField(serializers.Field):
    """Non-negative PostgreSQL SMALLINT error code (0..32767) or None when omitted/blank."""

    default_error_messages = {
        "invalid": "Must be a non-negative integer.",
        "max_value": f"Ensure this value is less than or equal to {MAX_ERROR_CODE}.",
    }

    def to_internal_value(self, data):
        if data is None or data == "":
            return None
        if isinstance(data, bool):
            self.fail("invalid")
        if isinstance(data, int):
            value = data
        elif isinstance(data, str):
            text = data.strip()
            if not text:
                return None
            if not text.isdigit():
                self.fail("invalid")
            value = int(text)
        else:
            self.fail("invalid")

        if value < 0:
            self.fail("invalid")
        if value > MAX_ERROR_CODE:
            self.fail("max_value")
        return value

    def to_representation(self, value):
        return value


@lru_cache(maxsize=None)
def build_batch_item_serializer(device_type):
    spec = BATCH_DEVICE_SPECS[device_type]

    attrs = {
        "created_datetime": serializers.DateTimeField(
            required=True, default_timezone=TEHRAN_TZ
        ),
        "flow": FiniteFloatField(required=False, allow_null=True, default=None),
        "error_code": ErrorCodeField(required=False, allow_null=True, default=None),
    }
    for field_name in spec.measurement_fields:
        attrs[field_name] = FiniteFloatField(required=True)

    def validate_created_datetime(self, value):
        normalized = normalize_three_minute_naive_tehran(value)
        if normalized > now_tehran_naive() + MAX_FUTURE_SKEW:
            raise serializers.ValidationError("Timestamp cannot be in the future.")
        return normalized

    attrs["validate_created_datetime"] = validate_created_datetime
    return type(
        f"{spec.device_type}BatchItemSerializer",
        (serializers.Serializer,),
        attrs,
    )


@lru_cache(maxsize=None)
def build_batch_serializer(device_type):
    spec = BATCH_DEVICE_SPECS[device_type]
    item_serializer_cls = build_batch_item_serializer(device_type)

    class BatchPayloadSerializer(serializers.Serializer):
        device_id = StrictIntegerField(min_value=1, required=True)
        total_batch = StrictIntegerField(min_value=1, required=True)
        batch_id = StrictIntegerField(min_value=1, required=True)
        data_h = item_serializer_cls(
            many=True, required=False, allow_null=True, default=list
        )
        data_s = item_serializer_cls(
            many=True, required=False, allow_null=True, default=list
        )

        def validate(self, attrs):
            if attrs["batch_id"] > attrs["total_batch"]:
                raise serializers.ValidationError(
                    {"batch_id": "batch_id cannot be greater than total_batch."}
                )

            data_h = attrs.get("data_h") or []
            data_s = attrs.get("data_s") or []
            total_records = len(data_h) + len(data_s)

            if total_records == 0:
                raise serializers.ValidationError(
                    {
                        "non_field_errors": [
                            "At least one record in data_h or data_s is required."
                        ]
                    }
                )

            if total_records > MAX_BATCH_RECORDS:
                raise serializers.ValidationError(
                    {
                        "non_field_errors": [
                            f"Total records across data_h and data_s cannot exceed {MAX_BATCH_RECORDS}."
                        ]
                    }
                )

            seen_timestamps = {}
            deduped_h = []
            deduped_s = []

            for item in sorted(data_h, key=lambda rec: rec["created_datetime"]):
                ts = item["created_datetime"]
                if ts not in seen_timestamps:
                    seen_timestamps[ts] = "data_h"
                    deduped_h.append(item)

            for item in sorted(data_s, key=lambda rec: rec["created_datetime"]):
                ts = item["created_datetime"]
                if ts in seen_timestamps:
                    if seen_timestamps[ts] == "data_h":
                        raise serializers.ValidationError(
                            {
                                "created_datetime": (
                                    f"Timestamp {ts.isoformat()} appears in both data_h and data_s."
                                )
                            }
                        )
                    continue
                seen_timestamps[ts] = "data_s"
                deduped_s.append(item)

            attrs["data_h"] = deduped_h
            attrs["data_s"] = deduped_s
            return attrs

    BatchPayloadSerializer.__name__ = f"{spec.device_type}BatchIngestionSerializer"
    return BatchPayloadSerializer


def resolve_record_status(is_test_device, source_bucket, error_code):
    """
    Determine the stored status flag (0=Production, 1=Test, 2=Suspicious):
    - Test devices always store status=1 (never pollute production data).
    - Records sent in data_s always store status=2.
    - Non-zero error_code overrides data_h and classifies the record as status=2.
    """
    if is_test_device:
        return DATA_STATUS_TEST
    if source_bucket == "data_s":
        return DATA_STATUS_SUSPICIOUS
    if error_code is not None and error_code != 0:
        return DATA_STATUS_SUSPICIOUS
    return DATA_STATUS_PRODUCTION


def build_batch_rows(spec, device_id, is_test_device, data_h, data_s):
    """Build parameter tuples ordered to match bulk_insert_batch_rows column order."""
    rows = []
    for bucket_name, records in (("data_h", data_h), ("data_s", data_s)):
        for item in records:
            error_code = item.get("error_code")
            row_status = resolve_record_status(
                is_test_device=is_test_device,
                source_bucket=bucket_name,
                error_code=error_code,
            )
            rows.append(
                (
                    item["created_datetime"],
                    device_id,
                    *(item[field] for field in spec.measurement_fields),
                    item.get("flow"),
                    error_code,
                    row_status,
                )
            )
    return rows


def build_insert_sql(spec):
    columns = (
        "created_datetime",
        "device_id",
        *spec.measurement_fields,
        "flow",
        "error_code",
        "status",
    )
    cols_sql = ", ".join(f'"{col}"' for col in columns)
    return (
        f'INSERT INTO "{spec.table_name}" ({cols_sql}) '
        f"VALUES %s ON CONFLICT DO NOTHING RETURNING 1"
    )


def bulk_insert_batch_rows(spec, rows, using="default"):
    """
    Bulk-insert batch rows in a single atomic transaction using PostgreSQL
    ON CONFLICT DO NOTHING so duplicate retries never fail or overwrite history.
    Returns (inserted_count, duplicates_skipped_count).
    """
    if not rows:
        return 0, 0

    insert_sql = build_insert_sql(spec)
    with transaction.atomic(using=using):
        with connections[using].cursor() as cursor:
            inserted_rows = execute_values(
                cursor,
                insert_sql,
                rows,
                page_size=BULK_INSERT_PAGE_SIZE,
                fetch=True,
            )

    inserted = len(inserted_rows)
    duplicates_skipped = len(rows) - inserted
    return inserted, duplicates_skipped


def get_device_info(device_type, device_id):
    from .models import DeviceInfo

    return DeviceInfo.objects.filter(device=device_type, device_id=device_id).first()


class BaseBatchIngestionAPIView(APIView):
    """
    Synchronous batch ingestion endpoint for SAPA / OSPM / ESPS historical uploads.

    Payload:
    {
        "device_id": 115,
        "total_batch": 2,
        "batch_id": 1,
        "data_h": [{"created_datetime": "2026-12-08 03:00:00", ..., "flow": 12, "error_code": 0}],
        "data_s": [{"created_datetime": "2026-12-08 03:03:00", ..., "flow": 1, "error_code": 4}]
    }
    """

    authentication_classes = []
    permission_classes = []
    device_type = None

    def get_spec(self):
        return BATCH_DEVICE_SPECS[self.device_type]

    def post(self, request, *args, **kwargs):
        if not isinstance(request.data, dict):
            return Response(
                {"detail": "Invalid JSON object payload."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        spec = self.get_spec()
        serializer_cls = build_batch_serializer(spec.device_type)
        serializer = serializer_cls(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data

        device_id = validated["device_id"]
        device_info = get_device_info(spec.device_type, device_id)
        if device_info is None:
            return Response(
                {"detail": "Unknown device."},
                status=status.HTTP_404_NOT_FOUND,
            )

        data_h = validated["data_h"]
        data_s = validated["data_s"]
        rows = build_batch_rows(
            spec=spec,
            device_id=device_id,
            is_test_device=bool(device_info.is_test),
            data_h=data_h,
            data_s=data_s,
        )

        try:
            inserted, duplicates_skipped = bulk_insert_batch_rows(spec, rows)
        except (OperationalError, DatabaseError):
            logger.exception(
                "Batch insert failed for %s device_id=%s batch=%s/%s",
                spec.device_type,
                device_id,
                validated["batch_id"],
                validated["total_batch"],
            )
            return Response(
                {"detail": "Database temporarily unavailable. Please retry this batch."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        production_timestamps = [
            row[0] for row in rows if row[-1] == DATA_STATUS_PRODUCTION
        ]
        if production_timestamps:
            oldest_prod = min(production_timestamps)
            if oldest_prod < now_tehran_naive() - CAGG_AUTO_REFRESH_LOOKBACK:
                logger.info(
                    "Historical backfill older than 3 days ingested for %s device_id=%s "
                    "(range %s .. %s); manual continuous aggregate refresh may be required.",
                    spec.device_type,
                    device_id,
                    oldest_prod.isoformat(),
                    max(production_timestamps).isoformat(),
                )

        return Response(
            {
                "status": "ok",
                "device_type": spec.device_type,
                "device_id": device_id,
                "batch_id": validated["batch_id"],
                "total_batch": validated["total_batch"],
                "received_h": len(data_h),
                "received_s": len(data_s),
                "inserted": inserted,
                "duplicates_skipped": duplicates_skipped,
            },
            status=status.HTTP_200_OK,
        )


class SAPABatchAPIView(BaseBatchIngestionAPIView):
    device_type = "SAPA"


class OSPMBatchAPIView(BaseBatchIngestionAPIView):
    device_type = "OSPM"


class ESPSBatchAPIView(BaseBatchIngestionAPIView):
    device_type = "ESPS"
