from functools import lru_cache
import math

from django.utils import timezone
from django.utils.datastructures import MultiValueDict
from rest_framework import serializers

from ..device.constants import (
    LEGACY_PARENT_DEVICE_TYPE_MAP,
    MAX_BATCH_PAST_AGE,
    MAX_BATCH_RECORDS,
    MAX_FUTURE_SKEW,
)
from ..device.models import DeviceType
from ..device.registry import DeviceSpec, get_device_spec
from ..device.sensor_codes import normalize_error_code, parse_error_code
from ..device.utils import normalize_three_minute_datetime


def normalize_parent_device_type(raw):
    """Map legacy integer `dvc` codes (0->SAPA, 1->OSPM) and normalize string values."""
    if raw is None or isinstance(raw, bool):
        return None
    text = str(raw).strip()
    if not text:
        return None
    mapped = LEGACY_PARENT_DEVICE_TYPE_MAP.get(text)
    if mapped is not None:
        return mapped
    upper = text.upper()
    return upper if upper in DeviceType.values else text


def normalize_wire_mapping(raw_mapping, spec: DeviceSpec):
    """
    Copy incoming payload without mutating caller data, flatten single-value
    QueryDict/MultiValueDict lists (without touching JSON array fields like
    ``data_h``/``data_s``), and apply ``spec.field_aliases`` while giving
    canonical keys priority.
    """
    payload = {}
    if isinstance(raw_mapping, MultiValueDict):
        for key in raw_mapping:
            values = raw_mapping.getlist(key)
            payload[key] = values[0] if len(values) == 1 else values
    else:
        for key, value in dict(raw_mapping).items():
            payload[key] = value

    for alias, canonical in spec.field_aliases.items():
        if alias in payload:
            val = payload.pop(alias)
            if canonical not in payload or payload[canonical] in (None, ""):
                payload[canonical] = val

    if spec.is_sub_device:
        if "parent_device_id" in payload and payload.get("device_id") in (None, ""):
            payload["device_id"] = payload["parent_device_id"]
        if "parent_device_type" in payload and payload.get("device") in (None, ""):
            payload["device"] = payload["parent_device_type"]
        if "device" in payload:
            payload["device"] = normalize_parent_device_type(payload["device"])

    return payload


class StrictIntegerField(serializers.IntegerField):
    """IntegerField that rejects booleans and floating-point values."""

    def to_internal_value(self, data):
        if isinstance(data, (bool, float)):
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
    default_error_messages = {
        "invalid": "Must be a non-negative integer.",
    }

    def to_internal_value(self, data):
        if data is None or data == "":
            return None
        try:
            parse_error_code(data)
        except serializers.ValidationError as exc:
            detail = exc.detail
            if isinstance(detail, dict) and "error_code" in detail:
                raise serializers.ValidationError(detail["error_code"])
            raise serializers.ValidationError(detail)
        return normalize_error_code(data)

    def to_representation(self, value):
        return value


@lru_cache(maxsize=None)
def build_online_serializer(device_code: str):
    spec = get_device_spec(device_code)
    required_set = set(spec.required_fields)

    attrs = {
        "error_code": ErrorCodeField(required=False, allow_null=True, default=None),
    }
    for field_name in spec.measurement_fields:
        is_req = field_name in required_set
        attrs[field_name] = FiniteFloatField(required=is_req, allow_null=not is_req)

    return type(f"{spec.code}OnlineSerializer", (serializers.Serializer,), attrs)


@lru_cache(maxsize=None)
def build_batch_item_serializer(device_code: str):
    spec = get_device_spec(device_code)
    required_set = set(spec.required_fields)

    attrs = {
        "created_datetime": serializers.DateTimeField(required=True),
        "error_code": ErrorCodeField(required=False, allow_null=True, default=None),
    }
    for field_name in spec.measurement_fields:
        is_req = field_name in required_set
        attrs[field_name] = FiniteFloatField(required=is_req, allow_null=not is_req)

    def to_internal_value(self, data):
        if isinstance(data, dict):
            data = normalize_wire_mapping(data, spec)
        return serializers.Serializer.to_internal_value(self, data)

    def validate_created_datetime(self, value):
        normalized = normalize_three_minute_datetime(value)
        now = timezone.localtime(timezone.now())
        if normalized > now + MAX_FUTURE_SKEW:
            raise serializers.ValidationError("Timestamp cannot be in the future.")
        if normalized < now - MAX_BATCH_PAST_AGE:
            raise serializers.ValidationError(
                f"Timestamp is too old (older than {MAX_BATCH_PAST_AGE.days} days)."
            )
        return normalized

    attrs["to_internal_value"] = to_internal_value
    attrs["validate_created_datetime"] = validate_created_datetime
    return type(f"{spec.code}BatchItemSerializer", (serializers.Serializer,), attrs)


@lru_cache(maxsize=None)
def build_batch_serializer(device_code: str):
    spec = get_device_spec(device_code)
    item_serializer_cls = build_batch_item_serializer(spec.code)

    attrs = {
        "device_id": StrictIntegerField(min_value=1, required=True),
        "total_batch": StrictIntegerField(min_value=1, required=True),
        "batch_id": StrictIntegerField(min_value=1, required=True),
        "data_h": item_serializer_cls(
            many=True, required=False, allow_null=True, default=list
        ),
        "data_s": item_serializer_cls(
            many=True, required=False, allow_null=True, default=list
        ),
    }
    if spec.is_sub_device:
        attrs["device"] = serializers.ChoiceField(
            choices=DeviceType.values,
            required=True,
        )

    def validate(self, data):
        if data["batch_id"] > data["total_batch"]:
            raise serializers.ValidationError(
                {"batch_id": "batch_id cannot be greater than total_batch."}
            )

        data_h = data.get("data_h") or []
        data_s = data.get("data_s") or []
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

        for item in sorted(data_h, key=lambda r: r["created_datetime"]):
            ts = item["created_datetime"]
            if ts not in seen_timestamps:
                seen_timestamps[ts] = "data_h"
                deduped_h.append(item)

        for item in sorted(data_s, key=lambda r: r["created_datetime"]):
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

        data["data_h"] = deduped_h
        data["data_s"] = deduped_s
        return data

    attrs["validate"] = validate
    return type(f"{spec.code}BatchIngestionSerializer", (serializers.Serializer,), attrs)


# Named serializer exports (preserving compatibility with existing imports)
OSPMSerializer = build_online_serializer("OSPM")
ESPSSerializer = build_online_serializer("ESPS")
SAPASerializer = build_online_serializer("SAPA")
SATASerializer = build_online_serializer("SATA")
SATA2Serializer = build_online_serializer("SATA2")
OSPLSerializer = build_online_serializer("OSPL")
OSPLC1Serializer = build_online_serializer("OSPLC1")
OPSGASerializer = build_online_serializer("OPSGA")
PHmeterSerializer = build_online_serializer("PHMETER")
MultiGasSerializer = build_online_serializer("MULTI_GAS")
KitSerializer = build_online_serializer("KIT")

OSPMHistoryItemSerializer = build_batch_item_serializer("OSPM")
OSPMBatchIngestionSerializer = build_batch_serializer("OSPM")
