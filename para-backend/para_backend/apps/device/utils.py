from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
import math

from django.utils import timezone

THREE_MINUTE_INTERVAL = timedelta(minutes=3)


def normalize_three_minute_datetime(dt):
    """Floor ``dt`` to the project's three-minute storage interval (Asia/Tehran)."""
    if dt is None:
        return None
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone.get_current_timezone())
    else:
        dt = dt.astimezone(timezone.get_current_timezone())
    minute = (dt.minute // 3) * 3
    return dt.replace(minute=minute, second=0, microsecond=0)


def match_time_format(dt, interval):
    if dt is None:
        return None
    interval_seconds = interval.total_seconds()
    remainder = dt.timestamp() % interval_seconds
    return dt - timedelta(seconds=remainder)


def check_threshold(value, valid_range):
    min_value, max_value = valid_range
    if min_value <= value <= max_value:
        return True
    return False


def apply_resolution(value, resolution):
    """
    Round a finite numeric value to the nearest multiple of ``resolution`` using
    Decimal ROUND_HALF_UP (e.g. resolution=0.1 turns 20.14 -> 20.1, 20.15 -> 20.2).
    """
    if value is None or resolution is None or isinstance(value, bool):
        return value
    if not isinstance(value, (int, float, Decimal)):
        return value
    if isinstance(value, float) and not math.isfinite(value):
        return value
    if isinstance(resolution, bool):
        raise ValueError(f"Resolution must be a positive number, got {resolution!r}")

    step = Decimal(str(resolution))
    if step <= 0:
        raise ValueError(f"Resolution must be positive, got {resolution!r}")

    quantized = (Decimal(str(value)) / step).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    ) * step
    result = float(quantized)
    return 0.0 if result == 0.0 else result


def apply_device_resolution(spec, data):
    """
    Return a shallow copy of ``data`` with measurement fields quantized according
    to ``spec.resolutions``. Never mutates the input dictionary.
    """
    result = dict(data)
    if spec is None or not spec.resolutions:
        return result

    for field_name in spec.measurement_fields:
        if field_name not in result:
            continue
        resolution = spec.resolutions.get(field_name)
        if resolution is not None:
            result[field_name] = apply_resolution(result[field_name], resolution)
    return result
