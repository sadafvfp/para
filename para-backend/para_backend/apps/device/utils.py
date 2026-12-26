from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
import math
from typing import Iterable

from django.db import close_old_connections, connection
from django.utils import timezone

THREE_MINUTE_INTERVAL = timedelta(minutes=3)


def refresh_db_connections() -> None:
    """Clean stale DB connections in long-lived workers without breaking open transactions."""
    if not connection.in_atomic_block:
        close_old_connections()


def ensure_aware_datetime(dt: datetime | None) -> datetime | None:
    """Ensure ``dt`` is timezone-aware in the project's local timezone."""
    if dt is None:
        return None
    tz = timezone.get_current_timezone()
    if timezone.is_naive(dt):
        return timezone.make_aware(dt, tz)
    return dt.astimezone(tz)


def format_duration(delta: timedelta | None) -> str:
    """Format a timedelta as a compact human-readable string (e.g. '2h 15m', '45s')."""
    if delta is None:
        return "-"
    total_seconds = max(int(delta.total_seconds()), 0)
    days, rem = divmod(total_seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, seconds = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    if not parts or (days == 0 and hours == 0 and seconds):
        parts.append(f"{seconds}s")
    return " ".join(parts)


def parse_email_list(raw: str | Iterable[str] | None) -> list[str]:
    """Parse comma-, semicolon-, or newline-separated emails into a deduplicated list."""
    if not raw:
        return []
    if isinstance(raw, str):
        normalized = raw.replace("\n", ",").replace(";", ",")
        items = normalized.split(",")
    else:
        items = [str(item) for item in raw]
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        email = item.strip()
        if email and email not in seen:
            seen.add(email)
            result.append(email)
    return result


def build_bucket_windows(
    timestamps: Iterable[datetime],
    *,
    bucket_width: timedelta = THREE_MINUTE_INTERVAL,
    merge_gap: timedelta = timedelta(hours=1),
) -> list[tuple[datetime, datetime]]:
    """
    Merge sorted bucket timestamps into tight ``[window_start, window_end)`` intervals.
    Contiguous batches collapse into a single index range scan, while sparse batches
    with multi-day gaps avoid scanning intervening months of history.
    """
    sorted_ts = sorted(set(timestamps))
    if not sorted_ts:
        return []
    windows: list[tuple[datetime, datetime]] = []
    run_start = sorted_ts[0]
    run_end = sorted_ts[0] + bucket_width
    for ts in sorted_ts[1:]:
        if ts - run_end <= merge_gap:
            run_end = max(run_end, ts + bucket_width)
        else:
            windows.append((run_start, run_end))
            run_start = ts
            run_end = ts + bucket_width
    windows.append((run_start, run_end))
    return windows


def normalize_three_minute_datetime(dt):
    """Floor ``dt`` to the project's three-minute storage interval (Asia/Tehran)."""
    if dt is None:
        return None
    dt = ensure_aware_datetime(dt)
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
