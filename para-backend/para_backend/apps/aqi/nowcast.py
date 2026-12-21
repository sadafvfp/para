from datetime import datetime
import math
from typing import Mapping, Sequence

from para_backend.apps.device.utils import apply_resolution

PM_NOWCAST_WINDOW_HOURS = 12
PM_NOWCAST_RECENT_HOURS = 3
PM_NOWCAST_MIN_RECENT_VALID = 2
PM_NOWCAST_MIN_WEIGHT = 0.5

GAS_8H_WINDOW_HOURS = 8
GAS_8H_MIN_VALID = 6

GAS_24H_WINDOW_HOURS = 24
GAS_24H_MIN_VALID = 18


def _is_valid_concentration(value) -> bool:
    if value is None or isinstance(value, bool):
        return False
    if not isinstance(value, (int, float)):
        return False
    return math.isfinite(value) and value >= 0.0


def calculate_pm_nowcast(hourly_by_lag: Mapping[int, float | None]) -> float | None:
    """
    Calculate the US EPA 12-hour NowCast concentration for PM2.5 or PM10.

    ``hourly_by_lag`` maps hour lag ``0..11`` (where ``0`` is the most recent
    completed hour and ``11`` is 11 hours prior) to its hourly average concentration.

    EPA validity & weighting rules:
    1. At least 2 of the 3 most recent hours (lags 0, 1, 2) must be valid;
       otherwise returns ``None``.
    2. ``w = max(0.5, min(1.0, c_min / c_max))`` across all valid values in lags 0..11.
       If ``c_max == 0``, returns ``0.0``.
    3. ``NowCast = sum(c_i * w^i) / sum(w^i)`` over valid hours ``i in 0..11``.
    """
    recent_valid = sum(
        1
        for lag in range(PM_NOWCAST_RECENT_HOURS)
        if _is_valid_concentration(hourly_by_lag.get(lag))
    )
    if recent_valid < PM_NOWCAST_MIN_RECENT_VALID:
        return None

    valid_pairs = [
        (lag, float(hourly_by_lag[lag]))
        for lag in range(PM_NOWCAST_WINDOW_HOURS)
        if _is_valid_concentration(hourly_by_lag.get(lag))
    ]
    if not valid_pairs:
        return None

    values = [val for _, val in valid_pairs]
    c_max = max(values)
    c_min = min(values)

    if c_max == 0.0:
        return 0.0

    scaled_rate = (c_max - c_min) / c_max
    weight = max(PM_NOWCAST_MIN_WEIGHT, min(1.0, 1.0 - scaled_rate))

    weighted_sum = 0.0
    weight_total = 0.0
    for lag, val in valid_pairs:
        w_pow = weight**lag
        weighted_sum += val * w_pow
        weight_total += w_pow

    if weight_total == 0.0:
        return None
    return weighted_sum / weight_total


def calculate_trailing_average(
    hourly_by_lag: Mapping[int, float | None],
    *,
    window_hours: int,
    min_valid: int,
) -> float | None:
    """
    Compute the arithmetic mean over lags ``0..(window_hours - 1)`` requiring
    at least ``min_valid`` valid hourly values (EPA 75% completeness rule).
    """
    values = [
        float(hourly_by_lag[lag])
        for lag in range(window_hours)
        if _is_valid_concentration(hourly_by_lag.get(lag))
    ]
    if len(values) < min_valid:
        return None
    return sum(values) / len(values)


def _round_optional(value: float | None, resolution: float | int | None) -> float | None:
    if value is None:
        return None
    return apply_resolution(value, resolution)


def compute_air_nowcast_payload(
    device_id: int,
    hourly_rows: Sequence[Mapping[str, object]],
    anchor_hour: datetime,
    *,
    include_gases: bool,
    resolutions: Mapping[str, float | int] | None = None,
) -> dict | None:
    """
    Compute the EPA NowCast payload for one air station anchored at ``anchor_hour``.

    - PM10, PM2.5: 12-hour EPA NowCast (requires >= 2 valid among lags 0, 1, 2).
    - When ``include_gases=True`` (SAPA / SATA):
      - CO: 8-hour trailing average (requires >= 6 valid of last 8 hours).
      - O3: 8-hour trailing average (``o3_8h``, >= 6/8h) + current 1h (``o3_1h``).
      - SO2: current 1h (``so2_1h``) + 24-hour trailing average (``so2_24h``, >= 18/24h).
      - NO2: current 1h (``no2``).

    Returns ``None`` if no pollutant has a valid value at ``anchor_hour``.
    """
    res = resolutions or {}

    pm10_by_lag: dict[int, float | None] = {}
    pm25_by_lag: dict[int, float | None] = {}
    co_by_lag: dict[int, float | None] = {}
    o3_by_lag: dict[int, float | None] = {}
    so2_by_lag: dict[int, float | None] = {}
    no2_by_lag: dict[int, float | None] = {}

    for row in hourly_rows:
        row_hour = row["hour"]
        delta_seconds = (anchor_hour - row_hour).total_seconds()
        if delta_seconds < 0:
            continue
        lag = int(round(delta_seconds / 3600.0))
        if lag < 0 or lag >= GAS_24H_WINDOW_HOURS:
            continue

        if lag < PM_NOWCAST_WINDOW_HOURS:
            pm10_by_lag[lag] = row.get("pm10")
            pm25_by_lag[lag] = row.get("pm25")

        if include_gases:
            so2_by_lag[lag] = row.get("so2")
            if lag < GAS_8H_WINDOW_HOURS:
                co_by_lag[lag] = row.get("co")
                o3_by_lag[lag] = row.get("o3")
            if lag == 0:
                no2_by_lag[0] = row.get("no2")

    metrics: dict[str, float | None] = {
        "pm10": _round_optional(calculate_pm_nowcast(pm10_by_lag), res.get("pm10")),
        "pm25": _round_optional(calculate_pm_nowcast(pm25_by_lag), res.get("pm25")),
    }

    if include_gases:
        so2_1h_raw = so2_by_lag.get(0)
        no2_1h_raw = no2_by_lag.get(0)
        o3_1h_raw = o3_by_lag.get(0)

        metrics["co"] = _round_optional(
            calculate_trailing_average(
                co_by_lag,
                window_hours=GAS_8H_WINDOW_HOURS,
                min_valid=GAS_8H_MIN_VALID,
            ),
            res.get("co"),
        )
        metrics["no2"] = _round_optional(
            float(no2_1h_raw) if _is_valid_concentration(no2_1h_raw) else None,
            res.get("no2"),
        )
        metrics["so2_1h"] = _round_optional(
            float(so2_1h_raw) if _is_valid_concentration(so2_1h_raw) else None,
            res.get("so2"),
        )
        metrics["so2_24h"] = _round_optional(
            calculate_trailing_average(
                so2_by_lag,
                window_hours=GAS_24H_WINDOW_HOURS,
                min_valid=GAS_24H_MIN_VALID,
            ),
            res.get("so2"),
        )
        metrics["o3_8h"] = _round_optional(
            calculate_trailing_average(
                o3_by_lag,
                window_hours=GAS_8H_WINDOW_HOURS,
                min_valid=GAS_8H_MIN_VALID,
            ),
            res.get("o3"),
        )
        metrics["o3_1h"] = _round_optional(
            float(o3_1h_raw) if _is_valid_concentration(o3_1h_raw) else None,
            res.get("o3"),
        )

    if not any(v is not None for v in metrics.values()):
        return None

    return {"device_id": device_id, **metrics}
