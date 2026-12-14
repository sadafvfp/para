import json
import logging
import time
import uuid
from datetime import timedelta
from django.core.cache import cache
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, IntegrityError, transaction
from django.db.models import Min, Max, Q
from django.conf import settings
from django.apps import apps
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import ValidationError
import requests


from ..device.models import (
    DeviceStatus,
    DataStatus,
    Device,
    LatestData,
    SubDevice,
    Granularity,
    TYPES_BY_CATEGORY,
)
from .formatters import MunicipalityFormatter
from .calibration import apply_device_calibration
from .exceptions import DataDropped, MunicipalityAPIError
from .constants import DEFAULT_SENSOR_THRESHOLD, DEFAULT_MIN_GAP_MAP
from .utils import match_time_format, check_threshold

logger = logging.getLogger(__name__)

BATCH_ACK_TTL_SECONDS = 15 * 60  # 15 minutes for duplicate retry fast-path
CAGG_WINDOW_TTL_SECONDS = 2 * 60 * 60  # 2 hours for rolling CAGG window state
CAGG_MIN_AGE = timedelta(
    hours=1
)  # Only refresh CAGG if oldest healthy record >= 1h old
CAGG_FALLBACK_COUNTDOWN = 5 * 60  # 5 minutes fallback if last batch never arrives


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
    def get_device_by_category_slug(category, slug):
        return Device.objects.filter(
            device_type__in=TYPES_BY_CATEGORY.get(category, []),
            slug=slug,
        ).first()


class LatestDataService:
    @staticmethod
    @transaction.atomic
    def try_accept_and_store(device_info, status, payload, min_gap):
        """
        Returns (accepted, prev_created_datetime, prev_data).
        prev_* are the reading this one is replacing, or (None, None) if
        there wasn't one (device's first reading) or it was rejected.
        """
        if isinstance(device_info, SubDevice):
            device, sub_device = device_info.parent, device_info
        else:
            device, sub_device = device_info, None
        payload = payload.copy()
        new_datetime = payload.pop("created_datetime")
        cutoff = new_datetime - min_gap
        # owner_field = "sub_device" if isinstance(device_info, SubDevice) else "device"
        # lookup = {
        #     owner_field: device_info,
        #     "status": status,
        #     "granularity": Granularity.THREE_MINUTE,
        # }
        lookup = {
            "device": device,
            "sub_device": sub_device,
            "status": status,
            "granularity": Granularity.THREE_MINUTE,
        }
        try:
            row, created = LatestData.objects.select_for_update().get_or_create(
                **lookup,
                defaults={"created_datetime": new_datetime, "data": payload},
            )
        except IntegrityError:
            # Two concurrent first-readings for the same device both missed
            # the get() (select_for_update can't lock a row that doesn't
            # exist yet) and both tried to insert. The loser lands here —
            # fetch the row the winner created and fall through to the
            # normal update path.
            row = LatestData.objects.select_for_update().get(**lookup)
            created = False
        if created:
            return True, None, None

        if row.created_datetime is not None and row.created_datetime > cutoff:
            return False, None, None  # too soon, reject — unchanged behavior

        prev_datetime, prev_data = row.created_datetime, row.data
        row.created_datetime, row.data = new_datetime, payload
        row.save(update_fields=["created_datetime", "data"])
        return True, prev_datetime, prev_data

    @staticmethod
    def upsert_latest_pair_if_newer(
        device_id, latest_h_record=None, latest_s_record=None
    ):
        """
        Updates LatestData for both Healthy (PRODUCTION) and Suspicious (SUSPICIOUS)
        in a SINGLE SQL query using ON CONFLICT DO UPDATE ... WHERE EXCLUDED.created_datetime > device_latest.created_datetime.
        Older historical batches will never overwrite newer LatestData rows.
        """
        candidates = []
        if latest_h_record is not None:
            candidates.append((DataStatus.PRODUCTION, latest_h_record))
        if latest_s_record is not None:
            candidates.append((DataStatus.SUSPICIOUS, latest_s_record))

        if not candidates:
            return

        values_sql = []
        params = []
        for data_status, rec in candidates:
            dt = rec["created_datetime"]
            payload_data = {
                "device_id": device_id,
                "pm10": rec["pm10"],
                "pm25": rec["pm25"],
                "temperature": rec["temperature"],
                "humidity": rec["humidity"],
                "flow": rec.get("flow"),
                "error_code": rec.get("error_code"),
                "status": int(data_status),
            }
            values_sql.append("(%s, %s, %s, %s, %s::jsonb)")
            params.extend(
                [
                    device_id,
                    int(data_status),
                    int(Granularity.THREE_MINUTE),
                    dt,
                    json.dumps(payload_data, cls=DjangoJSONEncoder),
                ]
            )

        sql = f"""
            INSERT INTO device_latest (deviceinfo_id, status, granularity, created_datetime, data)
            VALUES {", ".join(values_sql)}
            ON CONFLICT (deviceinfo_id, status, granularity)
            DO UPDATE SET
                created_datetime = EXCLUDED.created_datetime,
                data = EXCLUDED.data
            WHERE device_latest.created_datetime IS NULL
               OR EXCLUDED.created_datetime > device_latest.created_datetime;
        """
        with connection.cursor() as cursor:
            cursor.execute(sql, params)


class MunicipalityForwardingService:
    @staticmethod
    def forward(device_type, payload):
        formatter = MunicipalityFormatter.get(device_type)
        header = settings.SHRZ_MUNICIPALITY_AUTH_TOKEN
        headers = {"Authorization": f"Api-Key {header}"}
        payload = payload.copy()  # create a new dictionary
        payload.pop("created_datetime", None)
        body = formatter.format(payload)
        try:
            response = requests.post(
                settings.SHRZ_MUNICIPALITY_API_URL,
                json=body,
                timeout=settings.SHRZ_MUNICIPALITY_API_TIMEOUT,
                headers=headers,
            )

            response.raise_for_status()
        except requests.exceptions.HTTPError as exc:
            status_code = exc.response.status_code if exc.response is not None else None
            if status_code and 400 <= status_code < 500:
                raise  # let it fail the task without retry (don't wrap as MunicipalityAPIError)
            raise MunicipalityAPIError(str(exc), status_code=status_code) from exc
        except requests.exceptions.RequestException as exc:
            # network error / timeout / connection reset -> worth retrying
            raise MunicipalityAPIError(str(exc)) from exc


class IngestionService:

    @staticmethod
    def prepare_reading(
        device_info, validated_data, min_gap_map=None, sensor_threshold=None
    ):
        validated_data = apply_device_calibration(device_info, validated_data)
        validated_data["created_datetime"] = timezone.localtime(timezone.now())

        validated_data["device_id"] = (
            device_info.pk
            if isinstance(device_info, SubDevice)
            else device_info.device_id
        )

        min_gap_map = {**DEFAULT_MIN_GAP_MAP, **(min_gap_map or {})}

        if device_info.status == DeviceStatus.TEST:
            data_status = DataStatus.TEST
            return IngestionService._handle_bucket(
                device_info,
                validated_data,
                data_status,
                min_gap_map[data_status],
            )

        if device_info.status == DeviceStatus.PRODUCTION:
            thresholds = {**DEFAULT_SENSOR_THRESHOLD, **(sensor_threshold or {})}
            data_status = DataStatus.PRODUCTION
            for k, v in validated_data.items():
                threshold = thresholds.get(k)
                if threshold and v is not None and not check_threshold(v, threshold):
                    data_status = DataStatus.SUSPICIOUS
                    break

            result = IngestionService._handle_bucket(
                device_info,
                validated_data,
                data_status,
                min_gap_map[data_status],
            )

            return result

        raise ValidationError(f"Unhandled device status: {device_info.status}")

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


class HistoryDataService:
    @staticmethod
    def store_reading(
        device_type,
        interpolate,
        data_status,
        validated_data,
        prev_dt=None,
        prev_data=None,
        interval=timedelta(minutes=3),
        max_gap=timedelta(hours=4),
    ):
        model = apps.get_model("device", device_type)
        rows = [model(status=data_status, is_interpolated=False, **validated_data)]

        if data_status == DataStatus.PRODUCTION and prev_dt is not None and interpolate:
            new_dt = validated_data["created_datetime"]
            start = match_time_format(prev_dt, interval)
            end = match_time_format(new_dt, interval)
            gap = end - start
            if interval < gap < max_gap:
                rows = (
                    HistoryDataService._interpolate(
                        model, prev_data, validated_data, start, end, interval
                    )
                    + rows
                )

        model.objects.bulk_create(rows, ignore_conflicts=True)

    @staticmethod
    def latest_production_data_date(model, device_id):
        return (
            model.objects.filter(status=DataStatus.PRODUCTION, device_id=device_id)
            .latest()
            .created_datetime
        )

    @staticmethod
    def _insert_interpolated_data(model, interpolated_queryset):
        if interpolated_queryset:
            # i don't know if it's ok or not
            model.objects.create(**interpolated_queryset)

    @staticmethod
    def _interpolate(model, prev_data, new_data, start, end, interval):
        ignore = {
            "created_datetime",
            "device_id",
            "status",
            "is_interpolated",
            "device",
        }
        numeric_fields = [
            k
            for k in new_data
            if k not in ignore
            and k in prev_data
            and isinstance(new_data[k], (int, float))
            and isinstance(prev_data[k], (int, float))
        ]
        gap = end - start
        n_steps = int(gap // interval)
        rows = []
        for i in range(1, n_steps):
            t = start + interval * i
            frac = (t - start) / gap
            values = {
                k: prev_data[k] + (new_data[k] - prev_data[k]) * frac
                for k in numeric_fields
            }
            rows.append(
                model(
                    device_id=new_data["device_id"],
                    status=DataStatus.PRODUCTION,
                    is_interpolated=True,
                    created_datetime=t,
                    **values,
                )
            )
        return rows

    @staticmethod
    def _batch_cache_key(device_id, total_batch, batch_id, data_h, data_s):
        first_h = data_h[0]["created_datetime"].isoformat() if data_h else "none"
        last_h = data_h[-1]["created_datetime"].isoformat() if data_h else "none"
        first_s = data_s[0]["created_datetime"].isoformat() if data_s else "none"
        last_s = data_s[-1]["created_datetime"].isoformat() if data_s else "none"
        return (
            f"ospm_batch:{device_id}:{total_batch}:{batch_id}:"
            f"h({first_h}..{last_h}):s({first_s}..{last_s})"
        )

    @classmethod
    def process_batch(cls, device_info, validated_payload):
        device_id = device_info.device_id
        total_batch = validated_payload["total_batch"]
        batch_id = validated_payload["batch_id"]
        data_h = validated_payload.get("data_h") or []
        data_s = validated_payload.get("data_s") or []

        batch_key = cls._batch_cache_key(
            device_id, total_batch, batch_id, data_h, data_s
        )
        # 1. Fast-path check in Redis if this exact batch was already committed
        try:
            if cache.get(batch_key):
                return {
                    "status": "ok",
                    "device_id": device_id,
                    "batch_id": batch_id,
                    "total_batch": total_batch,
                    "duplicate_batch": True,
                    "received_h": len(data_h),
                    "received_s": len(data_s),
                }
        except Exception:
            logger.warning(
                "Redis unavailable during batch check for device %s", device_id
            )

        # 2. Build combined OSPM model instances for a single bulk INSERT ... ON CONFLICT DO NOTHING
        ospm_objects = []
        for item in data_h:
            ospm_objects.append(
                OSPM(
                    device_id=device_id,
                    created_datetime=item["created_datetime"],
                    pm10=item["pm10"],
                    pm25=item["pm25"],
                    temperature=item["temperature"],
                    humidity=item["humidity"],
                    flow=item.get("flow"),
                    error_code=item.get("error_code"),
                    status=DataStatus.PRODUCTION,
                )
            )
        for item in data_s:
            ospm_objects.append(
                OSPM(
                    device_id=device_id,
                    created_datetime=item["created_datetime"],
                    pm10=item["pm10"],
                    pm25=item["pm25"],
                    temperature=item["temperature"],
                    humidity=item["humidity"],
                    flow=item.get("flow"),
                    error_code=item.get("error_code"),
                    status=DataStatus.SUSPICIOUS,
                )
            )

        latest_h = data_h[-1] if data_h else None
        latest_s = data_s[-1] if data_s else None

        # 3. Single atomic transaction for both device_ospm and device_latest
        with transaction.atomic():
            OSPM.objects.bulk_create(ospm_objects, ignore_conflicts=True)
            LatestDataService.upsert_latest_pair_if_newer(
                device_id=device_id,
                latest_h_record=latest_h,
                latest_s_record=latest_s,
            )
            transaction.on_commit(
                lambda: cls._post_commit_hooks(
                    device_id=device_id,
                    batch_key=batch_key,
                    batch_id=batch_id,
                    total_batch=total_batch,
                    data_h=data_h,
                    data_s=data_s,
                )
            )

        return {
            "status": "ok",
            "device_id": device_id,
            "batch_id": batch_id,
            "total_batch": total_batch,
            "duplicate_batch": False,
            "received_h": len(data_h),
            "received_s": len(data_s),
        }

    @classmethod
    def _post_commit_hooks(
        cls, device_id, batch_key, batch_id, total_batch, data_h, data_s=None
    ):
        """
        Runs strictly AFTER PostgreSQL commits the transaction:
        1. Marks batch_key in Redis so retries short-circuit safely.
        2. Tracks rolling [min_ts, max_ts] for healthy data (data_h) and triggers
           CAGG refresh on the last batch (or schedules a 5-min fallback timer
           if the last batch never arrives).
        3. Tracks distinct local dates for CSV-exportable records (data_h / data_s)
           and triggers historical daily CSV export on the last batch (or schedules
           a fallback flush timer if the upload is interrupted).
        """
        from .tasks import (
            refresh_ospm_continuous_aggregates,
            flush_pending_ospm_cagg_refresh,
        )

        try:
            cache.set(batch_key, "1", timeout=BATCH_ACK_TTL_SECONDS)
        except Exception:
            logger.warning("Failed to set batch_key in Redis for device %s", device_id)

        win_key = cls._cagg_window_key(device_id)
        now = timezone.localtime(timezone.now())

        try:
            state = cache.get(win_key) or {}
        except Exception:
            state = {}

        # Update rolling [min_ts, max_ts] if this batch had healthy data
        if data_h:
            batch_min_dt = data_h[0]["created_datetime"]
            batch_max_dt = data_h[-1]["created_datetime"]

            existing_min = (
                parse_datetime(state["min_ts"]) if state.get("min_ts") else None
            )
            existing_max = (
                parse_datetime(state["max_ts"]) if state.get("max_ts") else None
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
                    "Failed to update CAGG window in Redis for device %s", device_id
                )

        # If this is the final batch, flush and trigger CAGG refresh if oldest data >= 1 hour old
        if batch_id == total_batch:
            if state.get("min_ts") and state.get("max_ts"):
                min_dt = parse_datetime(state["min_ts"])
                try:
                    cache.delete(win_key)
                except Exception:
                    pass
                if min_dt is not None and (now - min_dt) >= CAGG_MIN_AGE:
                    refresh_ospm_continuous_aggregates.delay(
                        state["min_ts"], state["max_ts"]
                    )
        else:
            # Fallback in case the device disconnects and batch_id == total_batch never arrives
            if state.get("min_ts") and state.get("max_ts"):
                min_dt = parse_datetime(state["min_ts"])
                if min_dt is not None and (now - min_dt) >= CAGG_MIN_AGE:
                    flush_pending_ospm_cagg_refresh.apply_async(
                        args=[device_id, state["version"]],
                        countdown=CAGG_FALLBACK_COUNTDOWN,
                    )

        # Schedule daily CSV export for historical batch dates (isolated from CAGG hook)
        cls._schedule_batch_csv_export(
            device_id=device_id,
            batch_id=batch_id,
            total_batch=total_batch,
            data_h=data_h or [],
            data_s=data_s or [],
        )

    @classmethod
    def _extract_batch_csv_dates(cls, data_h, data_s):
        from backend.apps.export.csv_exporter import (
            ensure_export_datetime,
            get_csv_export_statuses,
            get_csv_export_timezone,
        )

        statuses = set(get_csv_export_statuses())
        tz = get_csv_export_timezone()
        dates = set()

        if int(DataStatus.PRODUCTION) in statuses:
            for item in data_h:
                dt = item.get("created_datetime")
                if dt is not None:
                    dates.add(ensure_export_datetime(dt, tz).date().isoformat())

        if int(DataStatus.SUSPICIOUS) in statuses:
            for item in data_s:
                dt = item.get("created_datetime")
                if dt is not None:
                    dates.add(ensure_export_datetime(dt, tz).date().isoformat())

        return sorted(dates)

    @classmethod
    def _schedule_batch_csv_export(
        cls, device_id, batch_id, total_batch, data_h, data_s
    ):
        from .tasks import (
            export_station_dates_to_csv,
            flush_pending_ospm_csv_export,
        )

        batch_dates = cls._extract_batch_csv_dates(data_h, data_s)
        win_key = cls._csv_window_key(device_id)
        fallback_countdown = int(
            getattr(settings, "CSV_EXPORT_BATCH_FALLBACK_COUNTDOWN", 5 * 60)
        )

        lock_key = token = None
        dates_to_flush = None
        pending_version = None
        redis_ok = True

        try:
            lock_key, token = cls._acquire_csv_state_lock(device_id)
            state = cache.get(win_key) or {}
            merged_dates = sorted(set(state.get("dates") or []) | set(batch_dates))

            if batch_id == total_batch:
                if state:
                    cache.delete(win_key)
                if merged_dates:
                    dates_to_flush = merged_dates
            elif merged_dates:
                pending_version = int(state.get("version", 0)) + 1
                cache.set(
                    win_key,
                    {"dates": merged_dates, "version": pending_version},
                    timeout=CSV_WINDOW_TTL_SECONDS,
                )
        except Exception:
            redis_ok = False
            logger.warning(
                "Redis unavailable during batch CSV tracking for device %s; "
                "dispatching current batch dates directly.",
                device_id,
            )
        finally:
            cls._release_csv_state_lock(lock_key, token)

        try:
            if not redis_ok:
                if batch_dates:
                    export_station_dates_to_csv.delay(device_id, batch_dates)
            elif dates_to_flush:
                export_station_dates_to_csv.delay(device_id, dates_to_flush)
            elif pending_version is not None:
                flush_pending_ospm_csv_export.apply_async(
                    args=[device_id, pending_version],
                    countdown=fallback_countdown,
                )
        except Exception:
            logger.exception(
                "Failed to enqueue historical CSV export task for device %s",
                device_id,
            )
