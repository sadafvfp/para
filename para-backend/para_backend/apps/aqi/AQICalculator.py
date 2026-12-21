"""
US EPA Air Quality Index (AQI) Calculator.

Supports two official US EPA breakpoint profiles:
- ``"legacy"`` (default): EPA-454/B-18-007 (pre-May 2024; PM2.5 Good 0.0-12.0,
  Hazardous 250.5-350.4 & 350.5-500.4; split 301-400 / 401-500 Hazardous tiers).
- ``"epa_2024"``: EPA-454/B-24-002 (May 2024; PM2.5 Good 0.0-9.0, Unhealthy
  55.5-125.4, Very Unhealthy 125.5-225.4, merged 301-500 Hazardous tiers across
  all pollutants, PM2.5 Hazardous 225.5-325.4).

Expected input units (matching stored concentrations in ``para_backend``):
- PM2.5 : µg/m³ (truncated to 1 decimal place)
- PM10  : µg/m³ (truncated to integer)
- CO    : ppb   (converted to ppm, then truncated to 1 decimal place)
- NO2   : ppb   (truncated to integer)
- SO2   : ppb   (truncated to integer; 1h for AQI 0-200, 24h for AQI >= 201)
- O3    : ppb   (truncated to integer, equivalent to ppm to 3 decimals;
                 8h for AQI 0-300, 1h >= 125 ppb for AQI 101-500+)

EPA calculation rules implemented:
- Exact ``Decimal`` truncation (``ROUND_DOWN``) to prevent float gap bugs.
- Exact ``Decimal`` rounding (``ROUND_HALF_UP``) to nearest integer.
- Official "Beyond the AQI" (AQI > 500) linear extrapolation using the top
  Hazardous breakpoint slope for pollutants that extend above 500 (PM2.5, PM10,
  CO, NO2, SO2_24h, O3_1h).
- Non-extrapolating ceilings per EPA footnotes for ``SO2_1h`` (max AQI 200) and
  ``O3_8h`` (max AQI 300).
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_DOWN, ROUND_HALF_UP
import math
from typing import Any

STANDARD_LEGACY = "legacy"
STANDARD_EPA_2024 = "epa_2024"

_STANDARD_ALIASES = {
    "legacy": STANDARD_LEGACY,
    "epa_2018": STANDARD_LEGACY,
    "2018": STANDARD_LEGACY,
    "epa_2024": STANDARD_EPA_2024,
    "2024": STANDARD_EPA_2024,
}


def _d(value: int | float | str) -> Decimal:
    return Decimal(str(value))


def _table(
    rows: list[tuple[int | float | str, int | float | str, int, int]],
) -> tuple[tuple[Decimal, Decimal, Decimal, Decimal], ...]:
    return tuple((_d(cl), _d(ch), _d(il), _d(ih)) for cl, ch, il, ih in rows)


class AQICalculator:
    STANDARD_LEGACY = STANDARD_LEGACY
    STANDARD_EPA_2024 = STANDARD_EPA_2024
    DEFAULT_STANDARD = STANDARD_LEGACY

    # Official EPA-454/B-18-007 (pre-May 2024 / legacy) breakpoints
    LEGACY_BREAKPOINTS = {
        "PM25": _table(
            [
                ("0.0", "12.0", 0, 50),
                ("12.1", "35.4", 51, 100),
                ("35.5", "55.4", 101, 150),
                ("55.5", "150.4", 151, 200),
                ("150.5", "250.4", 201, 300),
                ("250.5", "350.4", 301, 400),
                ("350.5", "500.4", 401, 500),
            ]
        ),
        "PM10": _table(
            [
                (0, 54, 0, 50),
                (55, 154, 51, 100),
                (155, 254, 101, 150),
                (255, 354, 151, 200),
                (355, 424, 201, 300),
                (425, 504, 301, 400),
                (505, 604, 401, 500),
            ]
        ),
        "NO2": _table(
            [
                (0, 53, 0, 50),
                (54, 100, 51, 100),
                (101, 360, 101, 150),
                (361, 649, 151, 200),
                (650, 1249, 201, 300),
                (1250, 1649, 301, 400),
                (1650, 2049, 401, 500),
            ]
        ),
        "SO2_1h": _table(
            [
                (0, 35, 0, 50),
                (36, 75, 51, 100),
                (76, 185, 101, 150),
                (186, 304, 151, 200),
            ]
        ),
        "SO2_24h": _table(
            [
                (305, 604, 201, 300),
                (605, 804, 301, 400),
                (805, 1004, 401, 500),
            ]
        ),
        "CO": _table(
            [
                ("0.0", "4.4", 0, 50),
                ("4.5", "9.4", 51, 100),
                ("9.5", "12.4", 101, 150),
                ("12.5", "15.4", 151, 200),
                ("15.5", "30.4", 201, 300),
                ("30.5", "40.4", 301, 400),
                ("40.5", "50.4", 401, 500),
            ]
        ),
        "O3_8h": _table(
            [
                (0, 54, 0, 50),
                (55, 70, 51, 100),
                (71, 85, 101, 150),
                (86, 105, 151, 200),
                (106, 200, 201, 300),
            ]
        ),
        "O3_1h": _table(
            [
                (125, 164, 101, 150),
                (165, 204, 151, 200),
                (205, 404, 201, 300),
                (405, 504, 301, 400),
                (505, 604, 401, 500),
            ]
        ),
    }

    # Official EPA-454/B-24-002 (May 2024) breakpoints
    EPA_2024_BREAKPOINTS = {
        "PM25": _table(
            [
                ("0.0", "9.0", 0, 50),
                ("9.1", "35.4", 51, 100),
                ("35.5", "55.4", 101, 150),
                ("55.5", "125.4", 151, 200),
                ("125.5", "225.4", 201, 300),
                ("225.5", "325.4", 301, 500),
            ]
        ),
        "PM10": _table(
            [
                (0, 54, 0, 50),
                (55, 154, 51, 100),
                (155, 254, 101, 150),
                (255, 354, 151, 200),
                (355, 424, 201, 300),
                (425, 604, 301, 500),
            ]
        ),
        "NO2": _table(
            [
                (0, 53, 0, 50),
                (54, 100, 51, 100),
                (101, 360, 101, 150),
                (361, 649, 151, 200),
                (650, 1249, 201, 300),
                (1250, 2049, 301, 500),
            ]
        ),
        "SO2_1h": LEGACY_BREAKPOINTS["SO2_1h"],
        "SO2_24h": _table(
            [
                (305, 604, 201, 300),
                (605, 1004, 301, 500),
            ]
        ),
        "CO": _table(
            [
                ("0.0", "4.4", 0, 50),
                ("4.5", "9.4", 51, 100),
                ("9.5", "12.4", 101, 150),
                ("12.5", "15.4", 151, 200),
                ("15.5", "30.4", 201, 300),
                ("30.5", "50.4", 301, 500),
            ]
        ),
        "O3_8h": LEGACY_BREAKPOINTS["O3_8h"],
        "O3_1h": _table(
            [
                (125, 164, 101, 150),
                (165, 204, 151, 200),
                (205, 404, 201, 300),
                (405, 604, 301, 500),
            ]
        ),
    }

    BREAKPOINTS_BY_STANDARD = {
        STANDARD_LEGACY: LEGACY_BREAKPOINTS,
        STANDARD_EPA_2024: EPA_2024_BREAKPOINTS,
    }

    # Backward-compatible attribute pointing to the default (legacy) table.
    BREAKPOINTS = LEGACY_BREAKPOINTS

    CATEGORIES = (
        (0, 50, "Good", "هوای پاک", "#00E400"),
        (51, 100, "Moderate", "قابل قبول", "#FFFF00"),
        (101, 150, "Unhealthy for Sensitive Groups", "ناسالم برای گروه‌های حساس", "#FF7E00"),
        (151, 200, "Unhealthy", "ناسالم", "#FF0000"),
        (201, 300, "Very Unhealthy", "بسیار ناسالم", "#8F3F97"),
        (301, 500, "Hazardous", "خطرناک", "#7E0023"),
    )

    @classmethod
    def resolve_standard(cls, standard: str | None = None) -> str:
        raw = standard
        if raw is None:
            try:
                from django.conf import settings

                raw = getattr(settings, "AQI_STANDARD", cls.DEFAULT_STANDARD)
            except Exception:
                raw = cls.DEFAULT_STANDARD

        key = str(raw).strip().lower()
        resolved = _STANDARD_ALIASES.get(key)
        if resolved is None:
            raise ValueError(
                f"Unknown AQI standard '{standard}'. Expected one of: "
                f"{sorted(cls.BREAKPOINTS_BY_STANDARD)}."
            )
        return resolved

    @staticmethod
    def _to_non_negative_decimal(value: Any) -> Decimal | None:
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, float) and not math.isfinite(value):
            return None
        try:
            dec = value if isinstance(value, Decimal) else Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            return None
        if not dec.is_finite() or dec < 0:
            return None
        return dec

    @staticmethod
    def _truncate(value: Decimal, decimals: int) -> Decimal:
        quantum = Decimal("1") if decimals == 0 else Decimal("1").scaleb(-decimals)
        return value.quantize(quantum, rounding=ROUND_DOWN)

    @staticmethod
    def _interpolate(
        value: Decimal,
        c_low: Decimal,
        c_high: Decimal,
        i_low: Decimal,
        i_high: Decimal,
    ) -> int:
        raw_aqi = (i_high - i_low) * (value - c_low) / (c_high - c_low) + i_low
        return int(raw_aqi.quantize(Decimal("1"), rounding=ROUND_HALF_UP))

    @classmethod
    def _calculate(
        cls,
        value: Decimal | None,
        pollutant: str,
        *,
        standard: str | None = None,
        allow_above_500: bool = True,
    ) -> int | None:
        if value is None or value < 0:
            return None

        resolved = cls.resolve_standard(standard)
        table = cls.BREAKPOINTS_BY_STANDARD[resolved][pollutant]

        # Below lowest defined breakpoint (e.g. SO2_24h < 305 or O3_1h < 125)
        if value < table[0][0]:
            return None

        for c_low, c_high, i_low, i_high in table:
            if c_low <= value <= c_high:
                return cls._interpolate(value, c_low, c_high, i_low, i_high)

        # Above highest breakpoint: EPA "Beyond the AQI" linear extrapolation
        c_low, c_high, i_low, i_high = table[-1]
        if allow_above_500:
            return cls._interpolate(value, c_low, c_high, i_low, i_high)
        return int(i_high)

    @classmethod
    def PM25(cls, value: Any, *, standard: str | None = None) -> int | None:
        """
        PM2.5 input: µg/m³ (24-hour average or 12-hour NowCast).
        Truncated to 1 decimal place per US EPA TAD.
        Values above the top Hazardous breakpoint extrapolate "Beyond the AQI" (> 500).
        """
        dec = cls._to_non_negative_decimal(value)
        if dec is None:
            return None
        return cls._calculate(
            cls._truncate(dec, 1),
            "PM25",
            standard=standard,
            allow_above_500=True,
        )

    @classmethod
    def PM10(cls, value: Any, *, standard: str | None = None) -> int | None:
        """
        PM10 input: µg/m³ (24-hour average or 12-hour NowCast).
        Truncated to integer per US EPA TAD.
        Values above 604 µg/m³ extrapolate "Beyond the AQI" (> 500).
        """
        dec = cls._to_non_negative_decimal(value)
        if dec is None:
            return None
        return cls._calculate(
            cls._truncate(dec, 0),
            "PM10",
            standard=standard,
            allow_above_500=True,
        )

    @classmethod
    def NO2(cls, value: Any, *, standard: str | None = None) -> int | None:
        """
        NO2 input: ppb (1-hour average).
        Truncated to integer per US EPA TAD.
        Values above 2049 ppb extrapolate "Beyond the AQI" (> 500).
        """
        dec = cls._to_non_negative_decimal(value)
        if dec is None:
            return None
        return cls._calculate(
            cls._truncate(dec, 0),
            "NO2",
            standard=standard,
            allow_above_500=True,
        )

    @classmethod
    def CO(cls, value: Any, *, standard: str | None = None) -> int | None:
        """
        CO input: ppb (8-hour average).
        Converted to ppm (value / 1000) and truncated to 1 decimal place per US EPA TAD.
        Values above 50.4 ppm extrapolate "Beyond the AQI" (> 500).
        """
        dec = cls._to_non_negative_decimal(value)
        if dec is None:
            return None
        ppm = cls._truncate(dec / Decimal("1000"), 1)
        return cls._calculate(
            ppm,
            "CO",
            standard=standard,
            allow_above_500=True,
        )

    @classmethod
    def SO2(
        cls,
        value_1h: Any = None,
        value_24h: Any = None,
        *,
        standard: str | None = None,
    ) -> int | None:
        """
        SO2 input: ppb (truncated to integer) per US EPA TAD footnote 4:

        - 1-hour SO2 defines AQI 0–200 (0–304 ppb). Values > 304 ppb do not
          define AQI > 200 on their own (capped at 200 if 24-hour SO2 is absent
          or < 305 ppb).
        - 24-hour SO2 defines AQI >= 201 (starting at 305 ppb) and extrapolates
          "Beyond the AQI" (> 500) above 1004 ppb.
        - When both are supplied, the higher applicable AQI is returned (so a
          24-hour average >= 305 ppb always takes precedence even if the latest
          1-hour reading has dropped below 304 ppb).
        """
        candidates: list[int] = []

        dec_1h = cls._to_non_negative_decimal(value_1h)
        if dec_1h is not None:
            v1 = cls._truncate(dec_1h, 0)
            aqi_1h = cls._calculate(
                v1,
                "SO2_1h",
                standard=standard,
                allow_above_500=False,
            )
            if aqi_1h is not None:
                candidates.append(aqi_1h)

        dec_24h = cls._to_non_negative_decimal(value_24h)
        if dec_24h is not None:
            v24 = cls._truncate(dec_24h, 0)
            if v24 >= Decimal("305"):
                aqi_24h = cls._calculate(
                    v24,
                    "SO2_24h",
                    standard=standard,
                    allow_above_500=True,
                )
                if aqi_24h is not None:
                    candidates.append(aqi_24h)

        return max(candidates) if candidates else None

    @classmethod
    def O3(
        cls,
        value_8h: Any = None,
        value_1h: Any = None,
        *,
        standard: str | None = None,
    ) -> int | None:
        """
        O3 input: ppb (truncated to integer, equivalent to ppm truncated to 3 decimals)
        per US EPA TAD footnotes 1 & 2:

        - 8-hour O3 defines AQI 0–300 (0–200 ppb). Above 200 ppb it floors at
          300; AQI >= 301 is calculated from 1-hour O3 (>= 405 ppb).
        - 1-hour O3 defines AQI starting at 125 ppb (101–500+, extrapolating
          "Beyond the AQI" above 604 ppb). Below 125 ppb, 1-hour O3 has no AQI.
        - When both are supplied and applicable, the higher AQI is returned.
        """
        candidates: list[int] = []

        dec_8h = cls._to_non_negative_decimal(value_8h)
        if dec_8h is not None:
            v8 = cls._truncate(dec_8h, 0)
            aqi_8h = cls._calculate(
                v8,
                "O3_8h",
                standard=standard,
                allow_above_500=False,
            )
            if aqi_8h is not None:
                candidates.append(aqi_8h)

        dec_1h = cls._to_non_negative_decimal(value_1h)
        if dec_1h is not None:
            v1 = cls._truncate(dec_1h, 0)
            if v1 >= Decimal("125"):
                aqi_1h = cls._calculate(
                    v1,
                    "O3_1h",
                    standard=standard,
                    allow_above_500=True,
                )
                if aqi_1h is not None:
                    candidates.append(aqi_1h)

        return max(candidates) if candidates else None

    @classmethod
    def get_category(cls, aqi: int | None) -> dict[str, Any] | None:
        """Return EPA category metadata (name, Persian label, hex color, beyond_aqi)."""
        if aqi is None:
            return None
        val = int(aqi)
        for low, high, name, fa_name, color in cls.CATEGORIES:
            if low <= val <= high:
                return {
                    "name": name,
                    "fa_name": fa_name,
                    "color": color,
                    "beyond_aqi": False,
                }
        if val > 500:
            _, _, name, fa_name, color = cls.CATEGORIES[-1]
            return {
                "name": name,
                "fa_name": fa_name,
                "color": color,
                "beyond_aqi": True,
            }
        return None

    @classmethod
    def calculate_all(
        cls,
        data: Any,
        *,
        standard: str | None = None,
    ) -> dict[str, Any]:
        """
        Compute all applicable EPA pollutant sub-indices, overall ``aqi``, and
        ``main_pollutant`` from a dict or model instance (e.g. ``AirNowCast``,
        ``AirRolling24h``, ``SAPADaily``, ``SATADaily``, ``OSPMDaily``, ``ESPSDaily``).
        """
        is_mapping = isinstance(data, dict)

        def has_key(key: str) -> bool:
            return (key in data) if is_mapping else hasattr(data, key)

        def get_val(key: str) -> Any:
            return data.get(key) if is_mapping else getattr(data, key, None)

        out: dict[str, Any] = {}
        valid: dict[str, int] = {}

        single_specs = (
            ("pm10", "PM10", cls.PM10),
            ("pm25", "PM2.5", cls.PM25),
            ("no2", "NO2", cls.NO2),
            ("co", "CO", cls.CO),
        )
        for field, label, calc in single_specs:
            if not has_key(field):
                continue
            sub_aqi = calc(get_val(field), standard=standard)
            out[f"{field}_aqi"] = sub_aqi
            if sub_aqi is not None:
                valid[label] = sub_aqi

        # SO2: prefer EPA paired fields (so2_1h, so2_24h); fall back to single so2
        if has_key("so2_1h") or has_key("so2_24h"):
            so2_aqi = cls.SO2(
                value_1h=get_val("so2_1h"),
                value_24h=get_val("so2_24h"),
                standard=standard,
            )
            out["so2_aqi"] = so2_aqi
            if so2_aqi is not None:
                valid["SO2"] = so2_aqi
        elif has_key("so2"):
            so2_aqi = cls.SO2(value_1h=get_val("so2"), standard=standard)
            out["so2_aqi"] = so2_aqi
            if so2_aqi is not None:
                valid["SO2"] = so2_aqi

        # O3: prefer EPA paired fields (o3_8h, o3_1h); fall back to single o3
        if has_key("o3_8h") or has_key("o3_1h"):
            o3_aqi = cls.O3(
                value_8h=get_val("o3_8h"),
                value_1h=get_val("o3_1h"),
                standard=standard,
            )
            out["o3_aqi"] = o3_aqi
            if o3_aqi is not None:
                valid["O3"] = o3_aqi
        elif has_key("o3"):
            o3_aqi = cls.O3(value_8h=get_val("o3"), standard=standard)
            out["o3_aqi"] = o3_aqi
            if o3_aqi is not None:
                valid["O3"] = o3_aqi

        if not out:
            return {}

        if valid:
            main = max(valid, key=valid.get)
            out["aqi"] = valid[main]
            out["main_pollutant"] = main
        else:
            out["aqi"] = None
            out["main_pollutant"] = None

        return out
