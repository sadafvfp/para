from datetime import timedelta
import hashlib
import json
import logging
import math
import threading
import time
import uuid

from django.conf import settings
from django.core.cache import cache
from django.core.serializers.json import DjangoJSONEncoder
from django.db import IntegrityError, connection, transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
import requests
from requests.adapters import HTTPAdapter
from rest_framework.exceptions import ValidationError

from .calibration import apply_device_calibration
from .constants import (
    BATCH_ACK_TTL_SECONDS,
    BULK_INSERT_BATCH_SIZE,
    CAGG_FALLBACK_COUNTDOWN,
    CAGG_LOCK_TTL_SECONDS,
    CAGG_MIN_AGE,
    CAGG_WINDOW_TTL_SECONDS,
    DEFAULT_MIN_GAP_MAP,
)
from .exceptions import (
    ContinuousAggregateRefreshBusy,
    DataDropped,
    MunicipalityConfigError,
)
from .formatters import MunicipalityFormatter
from .municipality_monitoring import (
    MunicipalityForwardResult,
    classify_request_exception,
    extract_response_excerpt,
)
from .offline_monitoring import OfflineDeviceService
from .models import (
    DataStatus,
    Device,
    DeviceStatus,
    Granularity,
    LatestData,
    SubDevice,
)
from .registry import DeviceSpec, get_device_spec
from .sensor_codes import has_sensor_error
from .utils import (
    THREE_MINUTE_INTERVAL,
    apply_device_resolution,
    apply_resolution,
    build_bucket_windows,
    check_threshold,
    ensure_aware_datetime,
    match_time_format,
    normalize_three_minute_datetime,
)

logger = logging.getLogger(__name__)
_municipality_http_local = threading.local()
_BUCKET_WINDOW_QUERY_CHUNK = 50


def _split_latest_owner(device_info):
    """Return (device, sub_device) where ``device`` is always the main/parent Device."""
    if isinstance(device_info, SubDevice):
        return device_info.parent, device_info
    return device_info, None


def _build_identity_kwargs(device_info):
    if isinstance(device_info, SubDevice):
        return {
            "parent_device_id": device_info.parent.device_id,
            "parent_device_type": device_info.parent.device_type,
        }
    return {"device_id": device_info.device_id}


def _owner_cache_key(device_info):
    if isinstance(device_info, SubDevice):
        return f"{device_info.parent.device_type}:{device_info.parent.device_id}"
    return str(device_info.device_id)


def _extract_identity_from_payload(spec: DeviceSpec, payload: dict):
    if spec.is_sub_device:
        return {
            "parent_device_id": payload["parent_device_id"],
            "parent_device_type": payload["parent_device_type"],
        }
    return {"device_id": payload["device_id"]}


class InfoService:
    @staticmethod
    def get_device(device_type, device_id):
        try:
            return Device.objects.get(
                device_id=device_id,
                device_type=device_type,
            )
        except Device.DoesNotExist:
            return None

    @staticmethod
    def get_sub_device(parent_device_type, parent_device_id, sub_device_type):
        return (
            SubDevice.objects.select_related("parent")
            .filter(
                parent__device_type=parent_device_type,
                parent__device_id=parent_device_id,
                device_type=sub_device_type,
            )
            .first()
        )

    @staticmethod
    def resolve_owner(spec: DeviceSpec, *, device_id, parent_device_type=None):
        if spec.is_sub_device:
            return InfoService.get_sub_device(
                parent_device_type=parent_device_type,
                parent_device_id=device_id,
                sub_device_type=spec.code,
            )
        return InfoService.get_device(spec.code, device_id)

    @staticmethod
    def get_device_by_category_slug(category, slug):
        return Device.objects.filter(category=category, slug=slug).first()


class LatestDataService:
    @staticmethod
    def _try_accept_and_store_in_tx(device_info, status, payload, min_gap):
        device, sub_device = _split_latest_owner(device_info)
        data = payload.copy()
        new_datetime = data.pop("created_datetime")
        cutoff = new_datetime - min_gap

        # Match the exact partial unique constraints on device_latestdata so
        # reassigning a SubDevice to another parent updates device_id cleanly.
        if sub_device is not None:
            lookup = {
                "sub_device": sub_device,
                "status": status,
                "granularity": Granularity.THREE_MINUTE,
            }
        else:
            lookup = {
                "device": device,
                "sub_device__isnull": True,
                "status": status,
                "granularity": Granularity.THREE_MINUTE,
            }

        row = LatestData.objects.select_for_update().filter(**lookup).first()
        if row is None:
            try:
                with transaction.atomic():
                    LatestData.objects.create(
                        device=device,
                        sub_device=sub_device,
                        status=status,
                        granularity=Granularity.THREE_MINUTE,
                        created_datetime=new_datetime,
                        data=data,
                    )
                return True, None, None
            except IntegrityError:
                # Concurrent first-reading race: the winner inserted the row; lock and re-check.
                row = LatestData.objects.select_for_update().get(**lookup)

        if row.created_datetime is not None and row.created_datetime > cutoff:
            return False, None, None

        prev_datetime, prev_data = row.created_datetime, row.data
        row.created_datetime, row.data = new_datetime, data
        update_fields = ["created_datetime", "data"]
        if row.device_id != device.pk:
            row.device = device
            update_fields.append("device")
        row.save(update_fields=update_fields)
        return True, prev_datetime, prev_data

    @staticmethod
    def try_accept_and_store(device_info, status, payload, min_gap):
        """
        Rate-limit gate and latest-reading updater for online ingestion.
        Returns (accepted, prev_created_datetime, prev_data).
        Avoids creating redundant nested savepoints when already inside an atomic block.
        """
        if connection.in_atomic_block:
            return LatestDataService._try_accept_and_store_in_tx(
                device_info, status, payload, min_gap
            )
        with transaction.atomic():
            return LatestDataService._try_accept_and_store_in_tx(
                device_info, status, payload, min_gap
            )

    @staticmethod
    def upsert_latest_if_newer(device_info, spec: DeviceSpec, records_by_status: dict):
        """
        Atomically upsert LatestData rows for each status present in ``records_by_status``
        using PostgreSQL ON CONFLICT DO UPDATE ... WHERE EXCLUDED.created_datetime > existing.
        Older historical batches will never overwrite newer LatestData entries.
        """
        candidates = [
            (data_status, rec)
            for data_status, rec in records_by_status.items()
            if rec is not None
        ]
        if not candidates:
            return

        device, sub_device = _split_latest_owner(device_info)
        identity = _build_identity_kwargs(device_info)
        values_sql = []
        params = []

        for data_status, rec in candidates:
            dt = rec["created_datetime"]
            payload_data = {**identity}
            for field in spec.measurement_fields:
                if field in rec:
                    payload_data[field] = rec[field]
            if "error_code" in rec:
                payload_data["error_code"] = rec["error_code"]

            values_sql.append("(%s, %s, %s, %s, %s, %s::jsonb)")
            params.extend(
                [
                    device.pk,
                    sub_device.pk if sub_device is not None else None,
                    int(data_status),
                    int(Granularity.THREE_MINUTE),
                    dt,
                    json.dumps(payload_data, cls=DjangoJSONEncoder),
                ]
            )

        if sub_device is None:
            conflict_target = "(device_id, status, granularity) WHERE sub_device_id IS NULL"
            update_clause = """
                created_datetime = EXCLUDED.created_datetime,
                data = EXCLUDED.data
            """
        else:
            conflict_target = (
                "(sub_device_id, status, granularity) WHERE sub_device_id IS NOT NULL"
            )
            update_clause = """
                device_id = EXCLUDED.device_id,
                created_datetime = EXCLUDED.created_datetime,
                data = EXCLUDED.data
            """

        sql = f"""
            INSERT INTO device_latestdata (
                device_id, sub_device_id, status, granularity, created_datetime, data
            )
            VALUES {", ".join(values_sql)}
            ON CONFLICT {conflict_target}
            DO UPDATE SET {update_clause}
            WHERE device_latestdata.created_datetime IS NULL
               OR EXCLUDED.created_datetime > device_latestdata.created_datetime;
        """
        with connection.cursor() as cursor:
            cursor.execute(sql, params)

    @staticmethod
    def bulk_upsert_main_devices(
        granularity,
        status,
        entries,
        *,
        allow_equal=True,
    ) -> int:
        """
        Bulk-upsert main-device ``LatestData`` rows (``sub_device_id IS NULL``)
        for a given ``(granularity, status)``.

        ``entries`` is an iterable of ``(device_pk, created_datetime, payload_dict)``.
        When ``allow_equal=True`` (default for aggregate granularities 1, 2, 7, 12,
        20, 22, 24, 30), re-running a sync for the same bucket timestamp refreshes
        ``data`` while never allowing an older timestamp to overwrite a newer one.
        Returns the number of submitted entries.
        """
        entry_list = list(entries)
        if not entry_list:
            return 0

        op = ">=" if allow_equal else ">"
        total = 0
        with transaction.atomic():
            with connection.cursor() as cursor:
                for offset in range(0, len(entry_list), BULK_INSERT_BATCH_SIZE):
                    chunk = entry_list[offset : offset + BULK_INSERT_BATCH_SIZE]
                    values_sql = []
                    params = []
                    for device_pk, created_dt, payload_data in chunk:
                        values_sql.append("(%s, NULL, %s, %s, %s, %s::jsonb)")
                        params.extend(
                            [
                                device_pk,
                                int(status),
                                int(granularity),
                                created_dt,
                                json.dumps(payload_data, cls=DjangoJSONEncoder),
                            ]
                        )

                    sql = f"""
                        INSERT INTO device_latestdata (
                            device_id, sub_device_id, status, granularity, created_datetime, data
                        )
                        VALUES {", ".join(values_sql)}
                        ON CONFLICT (device_id, status, granularity)
                        WHERE sub_device_id IS NULL
                        DO UPDATE SET
                            created_datetime = EXCLUDED.created_datetime,
                            data = EXCLUDED.data
                        WHERE device_latestdata.created_datetime IS NULL
                           OR EXCLUDED.created_datetime {op} device_latestdata.created_datetime;
                    """
                    cursor.execute(sql, params)
                    total += len(chunk)
        return total


class MunicipalityForwardingService:
    @staticmethod
    def _get_session() -> requests.Session:
        """Return a thread-local pooled HTTP Session for Keep-Alive connection reuse."""
        session = getattr(_municipality_http_local, "session", None)
        if session is None:
            session = requests.Session()
            adapter = HTTPAdapter(pool_connections=4, pool_maxsize=8)
            session.mount("http://", adapter)
            session.mount("https://", adapter)
            _municipality_http_local.session = session
        return session

    @staticmethod
    def _build_url(device_type):
        base_url = getattr(settings, "SHRZ_MUNICIPALITY_API_BASE_URL", "")
        if base_url:
            return f"{base_url.rstrip('/')}/{device_type}/"
        return settings.SHRZ_MUNICIPALITY_API_URL

    @staticmethod
    def forward(device_type, payload):
        formatter = MunicipalityFormatter.get(device_type)
        url = (MunicipalityForwardingService._build_url(device_type) or "").strip()
        method = getattr(settings, "SHRZ_MUNICIPALITY_HTTP_METHOD", "POST").upper()
        token = (getattr(settings, "SHRZ_MUNICIPALITY_AUTH_TOKEN", "") or "").strip()

        if not url:
            raise MunicipalityConfigError(
                "SHRZ_MUNICIPALITY_API_URL / SHRZ_MUNICIPALITY_API_BASE_URL is not configured.",
                stage="config",
                category="invalid_url",
                url="",
                http_method=method,
            )
        if not token:
            raise MunicipalityConfigError(
                "SHRZ_MUNICIPALITY_AUTH_TOKEN is not configured.",
                stage="config",
                category="missing_token",
                url=url,
                http_method=method,
            )

        headers = {"Authorization": f"Api-Key {token}"}
        body_payload = payload.copy()
        body_payload.pop("created_datetime", None)
        try:
            body = formatter.format(body_payload)
        except Exception as exc:
            raise MunicipalityConfigError(
                f"Failed to format municipality payload for {device_type}: {exc}",
                stage="config",
                category="format_error",
                url=url,
                http_method=method,
            ) from exc

        timeout = settings.SHRZ_MUNICIPALITY_API_TIMEOUT
        verify_ssl = getattr(settings, "SHRZ_MUNICIPALITY_VERIFY_SSL", True)

        session = MunicipalityForwardingService._get_session()
        started = time.monotonic()
        try:
            if method == "GET":
                response = session.get(
                    url,
                    params=body,
                    timeout=timeout,
                    headers=headers,
                    verify=verify_ssl,
                )
            else:
                response = session.post(
                    url,
                    json=body,
                    timeout=timeout,
                    headers=headers,
                    verify=verify_ssl,
                )
            response.raise_for_status()
        except requests.exceptions.RequestException as exc:
            latency_ms = int((time.monotonic() - started) * 1000)
            raise classify_request_exception(
                exc,
                url=url,
                http_method=method,
                latency_ms=latency_ms,
            ) from exc

        latency_ms = int((time.monotonic() - started) * 1000)
        raw_status = getattr(response, "status_code", None)
        status_code = raw_status if isinstance(raw_status, int) else 200
        return MunicipalityForwardResult(
            url=url,
            http_method=method,
            status_code=status_code,
            latency_ms=latency_ms,
            response_excerpt=extract_response_excerpt(response),
        )


class IngestionService:
    @staticmethod
    def classify_status(device_info, data, thresholds):
        if device_info.status == DeviceStatus.TEST:
            return DataStatus.TEST

        if device_info.status == DeviceStatus.PRODUCTION:
            if has_sensor_error(data.get("error_code")):
                return DataStatus.SUSPICIOUS
            for key, value in data.items():
                valid_range = thresholds.get(key)
                if (
                    valid_range is not None
                    and value is not None
                    and not check_threshold(value, valid_range)
                ):
                    return DataStatus.SUSPICIOUS
            return DataStatus.PRODUCTION

        raise ValidationError(f"Unhandled device status: {device_info.status}")

    @staticmethod
    def prepare_reading(
        device_info,
        validated_data,
        *,
        spec: DeviceSpec | None = None,
        min_gap_map=None,
        sensor_threshold=None,
    ):
        calibrated = apply_device_calibration(device_info, validated_data)
        calibrated["created_datetime"] = timezone.localtime(timezone.now())
        calibrated.update(_build_identity_kwargs(device_info))

        base_min_gap = spec.min_gap_map if spec is not None else DEFAULT_MIN_GAP_MAP
        effective_min_gap_map = {**base_min_gap, **(min_gap_map or {})}

        if sensor_threshold is not None:
            thresholds = dict(sensor_threshold)
        elif spec is not None:
            thresholds = dict(spec.thresholds)
        else:
            thresholds = {}

        data_status = IngestionService.classify_status(
            device_info, calibrated, thresholds
        )
        resolved = apply_device_resolution(spec, calibrated)
        return IngestionService._handle_bucket(
            device_info,
            resolved,
            data_status,
            effective_min_gap_map[data_status],
        )

    @staticmethod
    def _handle_bucket(device_info, validated_data, data_status, min_gap):
        accepted, prev_dt, prev_data = LatestDataService.try_accept_and_store(
            device_info, data_status, validated_data, min_gap
        )
        if not accepted:
            raise DataDropped()
        validated_data["status"] = data_status
        validated_data["_prev_datetime"] = prev_dt
        validated_data["_prev_data"] = prev_data
        return validated_data


class ContinuousAggregateService:
    @staticmethod
    def _lock_key(device_code):
        return f"cagg_lock:{device_code}"

    @classmethod
    def refresh_for_device(cls, device_code, start, end):
        spec = get_device_spec(device_code)
        if not spec.cagg_views:
            return

        lock_key = cls._lock_key(spec.code)
        token = uuid.uuid4().hex
        acquired = None
        try:
            acquired = cache.add(lock_key, token, timeout=CAGG_LOCK_TTL_SECONDS)
        except Exception:
            acquired = None

        # Under django-redis with IGNORE_EXCEPTIONS=True, cache.add returns None
        # (not False) when Redis is unreachable; proceed without lock in that case.
        if acquired is None:
            logger.warning(
                "Cache unavailable acquiring CAGG lock for %s; proceeding without lock.",
                spec.code,
            )
        elif acquired is False:
            raise ContinuousAggregateRefreshBusy(
                f"CAGG refresh already in progress for {spec.code}"
            )

        start = ensure_aware_datetime(start)
        end = ensure_aware_datetime(end)
        try:
            if connection.in_atomic_block:
                raise RuntimeError(
                    "refresh_continuous_aggregate cannot run inside an atomic transaction."
                )
            # TimescaleDB refresh_continuous_aggregate only refreshes buckets completely
            # contained inside [window_start, window_end). Expanding each view's window
            # by +/- one bucket width guarantees every bucket touched by [start, end]
            # (including single-record batches and custom origins) is refreshed.
            effective_end = max(end, start)
            with connection.cursor() as cursor:
                for view_name, bucket_width in spec.cagg_views:
                    cursor.execute(
                        "CALL refresh_continuous_aggregate(%s, %s, %s);",
                        [view_name, start - bucket_width, effective_end + bucket_width],
                    )
        finally:
            if acquired is True:
                try:
                    if cache.get(lock_key) == token:
                        cache.delete(lock_key)
                except Exception:
                    logger.warning("Failed to release CAGG lock for %s", spec.code)


class HistoryDataService:
    @staticmethod
    def store_reading(
        device_code,
        interpolate,
        data_status,
        validated_data,
        prev_dt=None,
        prev_data=None,
        interval=THREE_MINUTE_INTERVAL,
        max_gap=timedelta(hours=4),
    ):
        spec = get_device_spec(device_code)
        model = spec.model
        resolved_data = apply_device_resolution(spec, validated_data)
        identity = _extract_identity_from_payload(spec, resolved_data)

        measurement_kwargs = {
            field: resolved_data.get(field)
            for field in spec.measurement_fields
            if field in resolved_data
        }
        rows = [
            model(
                created_datetime=resolved_data["created_datetime"],
                status=data_status,
                error_code=resolved_data.get("error_code"),
                is_interpolated=False,
                **identity,
                **measurement_kwargs,
            )
        ]

        if (
            data_status == DataStatus.PRODUCTION
            and prev_dt is not None
            and prev_data is not None
            and interpolate
            and spec.supports_interpolation
        ):
            new_dt = resolved_data["created_datetime"]
            start = match_time_format(prev_dt, interval)
            end = match_time_format(new_dt, interval)
            gap = end - start
            if interval < gap < max_gap:
                rows = (
                    HistoryDataService._interpolate(
                        spec, identity, prev_data, resolved_data, start, end, interval
                    )
                    + rows
                )

        model.objects.bulk_create(
            rows, batch_size=BULK_INSERT_BATCH_SIZE, ignore_conflicts=True
        )

    @staticmethod
    def _interpolate(spec: DeviceSpec, identity, prev_data, new_data, start, end, interval):
        """
        Linearly interpolate ONLY numeric measurement fields defined on ``spec``.
        Metadata fields such as ``error_code``, ``status``, and identifiers are never interpolated.
        """
        numeric_fields = [
            field
            for field in spec.measurement_fields
            if field in new_data
            and field in prev_data
            and isinstance(new_data[field], (int, float))
            and not isinstance(new_data[field], bool)
            and math.isfinite(new_data[field])
            and isinstance(prev_data[field], (int, float))
            and not isinstance(prev_data[field], bool)
            and math.isfinite(prev_data[field])
        ]
        if not numeric_fields:
            return []

        gap = end - start
        n_steps = int(gap // interval)
        rows = []
        for step in range(1, n_steps):
            ts = start + interval * step
            frac = (ts - start) / gap
            values = {
                field: apply_resolution(
                    prev_data[field] + (new_data[field] - prev_data[field]) * frac,
                    spec.resolutions.get(field),
                )
                for field in numeric_fields
            }
            rows.append(
                spec.model(
                    created_datetime=ts,
                    status=DataStatus.PRODUCTION,
                    error_code=None,
                    is_interpolated=True,
                    **identity,
                    **values,
                )
            )
        return rows

    @staticmethod
    def _batch_cache_key(spec: DeviceSpec, owner_key, total_batch, batch_id, data_h, data_s):
        digest_payload = {
            "h": [
                (
                    rec["created_datetime"].isoformat(),
                    rec.get("error_code"),
                    *(rec.get(f) for f in spec.measurement_fields),
                )
                for rec in data_h
            ],
            "s": [
                (
                    rec["created_datetime"].isoformat(),
                    rec.get("error_code"),
                    *(rec.get(f) for f in spec.measurement_fields),
                )
                for rec in data_s
            ],
        }
        digest = hashlib.sha256(
            json.dumps(digest_payload, separators=(",", ":")).encode("utf-8")
        ).hexdigest()[:16]
        return f"batch_ack:{spec.code}:{owner_key}:{total_batch}:{batch_id}:{digest}"

    @staticmethod
    def _cagg_window_key(device_code, owner_key):
        return f"cagg_win:{device_code}:{owner_key}"

    @staticmethod
    def _resolve_batch_record_status(
        device_info,
        bucket_name,
        error_code,
        *,
        spec: DeviceSpec | None = None,
        item: dict | None = None,
    ):
        if device_info.status == DeviceStatus.TEST:
            return DataStatus.TEST
        if bucket_name == "data_s":
            return DataStatus.SUSPICIOUS
        if has_sensor_error(error_code):
            return DataStatus.SUSPICIOUS
        if spec is not None and item is not None and spec.thresholds:
            for key, valid_range in spec.thresholds.items():
                value = item.get(key)
                if value is not None and not check_threshold(value, valid_range):
                    return DataStatus.SUSPICIOUS
        return DataStatus.PRODUCTION

    @classmethod
    def _find_existing_buckets(cls, spec: DeviceSpec, identity, timestamps):
        """
        Return the set of 3-minute floored timestamps that already exist in the DB
        across tight contiguous windows covering ``timestamps`` so batch backfills
        never create duplicate readings in the same 3-minute bucket as unfloored
        online rows and sparse batches never scan intervening months of history.
        """
        windows = build_bucket_windows(
            timestamps, bucket_width=THREE_MINUTE_INTERVAL
        )
        if not windows:
            return set()

        existing_buckets = set()
        for offset in range(0, len(windows), _BUCKET_WINDOW_QUERY_CHUNK):
            chunk = windows[offset : offset + _BUCKET_WINDOW_QUERY_CHUNK]
            window_q = Q()
            for w_start, w_end in chunk:
                window_q |= Q(created_datetime__gte=w_start, created_datetime__lt=w_end)
            existing_dts = spec.model.objects.filter(
                window_q, **identity
            ).values_list("created_datetime", flat=True)
            for dt in existing_dts:
                existing_buckets.add(normalize_three_minute_datetime(dt))
        return existing_buckets

    @classmethod
    def process_batch(cls, spec: DeviceSpec, device_info, validated_payload):
        owner_key = _owner_cache_key(device_info)
        identity = _build_identity_kwargs(device_info)
        total_batch = validated_payload["total_batch"]
        batch_id = validated_payload["batch_id"]
        data_h = validated_payload.get("data_h") or []
        data_s = validated_payload.get("data_s") or []

        batch_key = cls._batch_cache_key(
            spec, owner_key, total_batch, batch_id, data_h, data_s
        )
        try:
            if cache.get(batch_key):
                return {
                    "status": "ok",
                    "device_type": spec.code,
                    **identity,
                    "batch_id": batch_id,
                    "total_batch": total_batch,
                    "duplicate_batch": True,
                    "received_h": len(data_h),
                    "received_s": len(data_s),
                    "inserted": 0,
                    "overlap_skipped": len(data_h) + len(data_s),
                }
        except Exception:
            logger.warning(
                "Cache unavailable during batch dedup check for %s (%s)",
                spec.code,
                owner_key,
            )

        prepared_records = []
        for bucket_name, items in (("data_h", data_h), ("data_s", data_s)):
            for raw_item in items:
                item = (
                    apply_device_calibration(device_info, raw_item)
                    if spec.apply_batch_calibration
                    else dict(raw_item)
                )
                row_status = cls._resolve_batch_record_status(
                    device_info,
                    bucket_name,
                    item.get("error_code"),
                    spec=spec,
                    item=item,
                )
                item = apply_device_resolution(spec, item)
                prepared_records.append((row_status, item))

        all_timestamps = [item["created_datetime"] for _, item in prepared_records]
        latest_by_status = {}
        production_timestamps = []

        # Resolve offline config outside the transaction so a transient config lookup
        # error can never poison the batch persistence atomic block.
        offline_cfg = OfflineDeviceService.get_effective_config()

        with transaction.atomic():
            prev_real_seen_at = OfflineDeviceService.get_last_real_seen(
                device_info,
                monitor_test_devices=offline_cfg.monitor_test_devices,
            )
            existing_buckets = cls._find_existing_buckets(spec, identity, all_timestamps)

            model_instances = []
            overlap_skipped = 0
            for row_status, item in prepared_records:
                if item["created_datetime"] in existing_buckets:
                    overlap_skipped += 1
                    continue
                measurement_kwargs = {
                    field: item.get(field)
                    for field in spec.measurement_fields
                    if field in item
                }
                model_instances.append(
                    spec.model(
                        created_datetime=item["created_datetime"],
                        status=row_status,
                        error_code=item.get("error_code"),
                        is_interpolated=False,
                        **identity,
                        **measurement_kwargs,
                    )
                )
                current_latest = latest_by_status.get(row_status)
                if (
                    current_latest is None
                    or item["created_datetime"] > current_latest["created_datetime"]
                ):
                    latest_by_status[row_status] = item
                if row_status == DataStatus.PRODUCTION:
                    production_timestamps.append(item["created_datetime"])

            if model_instances:
                spec.model.objects.bulk_create(
                    model_instances,
                    batch_size=BULK_INSERT_BATCH_SIZE,
                    ignore_conflicts=True,
                )

            LatestDataService.upsert_latest_if_newer(
                device_info=device_info,
                spec=spec,
                records_by_status=latest_by_status,
            )

            try:
                with transaction.atomic():
                    OfflineDeviceService.handle_batch_readings(
                        device_info,
                        timestamps=all_timestamps,
                        prev_real_seen_at=prev_real_seen_at,
                        send_notifications=False,
                    )
            except Exception:
                logger.exception(
                    "Failed to update offline tracking during batch insert for %s (%s)",
                    spec.code,
                    owner_key,
                )

            transaction.on_commit(
                lambda: cls._post_commit_hooks(
                    spec=spec,
                    owner_key=owner_key,
                    batch_key=batch_key,
                    batch_id=batch_id,
                    total_batch=total_batch,
                    production_timestamps=production_timestamps,
                )
            )

        return {
            "status": "ok",
            "device_type": spec.code,
            **identity,
            "batch_id": batch_id,
            "total_batch": total_batch,
            "duplicate_batch": False,
            "received_h": len(data_h),
            "received_s": len(data_s),
            "inserted": len(model_instances),
            "overlap_skipped": overlap_skipped,
        }

    @classmethod
    def _post_commit_hooks(
        cls,
        *,
        spec: DeviceSpec,
        owner_key,
        batch_key,
        batch_id,
        total_batch,
        production_timestamps,
    ):
        from .tasks import (
            flush_pending_cagg_refresh,
            refresh_continuous_aggregates,
        )

        try:
            cache.set(batch_key, "1", timeout=BATCH_ACK_TTL_SECONDS)
        except Exception:
            logger.warning(
                "Failed to set batch_key in cache for %s (%s)", spec.code, owner_key
            )

        if not spec.cagg_views:
            return

        win_key = cls._cagg_window_key(spec.code, owner_key)
        now = timezone.localtime(timezone.now())

        try:
            state = cache.get(win_key) or {}
        except Exception:
            state = {}

        if production_timestamps:
            batch_min_dt = min(production_timestamps)
            batch_max_dt = max(production_timestamps)

            existing_min = (
                ensure_aware_datetime(parse_datetime(state["min_ts"]))
                if state.get("min_ts")
                else None
            )
            existing_max = (
                ensure_aware_datetime(parse_datetime(state["max_ts"]))
                if state.get("max_ts")
                else None
            )

            new_min = min(existing_min, batch_min_dt) if existing_min else batch_min_dt
            new_max = max(existing_max, batch_max_dt) if existing_max else batch_max_dt
            version = int(state.get("version", 0)) + 1

            state = {
                "min_ts": new_min.isoformat(),
                "max_ts": new_max.isoformat(),
                "version": version,
            }
            try:
                cache.set(win_key, state, timeout=CAGG_WINDOW_TTL_SECONDS)
            except Exception:
                logger.warning(
                    "Failed to update CAGG window in cache for %s (%s)",
                    spec.code,
                    owner_key,
                )

        if not (state.get("min_ts") and state.get("max_ts")):
            return

        min_dt = ensure_aware_datetime(parse_datetime(state["min_ts"]))
        if min_dt is None or (now - min_dt) < CAGG_MIN_AGE:
            return

        if batch_id == total_batch:
            try:
                refresh_continuous_aggregates.delay(
                    spec.code, state["min_ts"], state["max_ts"]
                )
            except Exception:
                # Batch is already durably committed in PostgreSQL; never turn a
                # transient broker hiccup into HTTP 500 or discard win_key.
                logger.exception(
                    "Failed to enqueue CAGG refresh for %s (%s); keeping pending window.",
                    spec.code,
                    owner_key,
                )
                return
            try:
                cache.delete(win_key)
            except Exception:
                pass
        else:
            try:
                flush_pending_cagg_refresh.apply_async(
                    args=[spec.code, owner_key, state["version"]],
                    countdown=CAGG_FALLBACK_COUNTDOWN,
                )
            except Exception:
                logger.exception(
                    "Failed to schedule fallback CAGG flush for %s (%s).",
                    spec.code,
                    owner_key,
                )
