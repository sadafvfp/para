import math
from django.core.exceptions import ValidationError

from .calibration import DIVIDE, MULTIPLY

ALLOWED_CALIBRATION_OPS = {MULTIPLY, DIVIDE}


def _validate_single_rule(field_name, rule):
    if rule is None:
        return
    if isinstance(rule, bool):
        raise ValidationError(
            f"Calibration rule for '{field_name}' cannot be a boolean."
        )
    if isinstance(rule, (int, float, str)):
        try:
            factor = float(rule)
        except (TypeError, ValueError) as exc:
            raise ValidationError(
                f"Calibration factor for '{field_name}' must be numeric."
            ) from exc
        if not math.isfinite(factor):
            raise ValidationError(
                f"Calibration factor for '{field_name}' must be finite."
            )
        return

    if not isinstance(rule, dict):
        raise ValidationError(
            f"Calibration rule for '{field_name}' must be a number, object, or list of objects."
        )

    operation = rule.get("operation", MULTIPLY)
    if operation not in ALLOWED_CALIBRATION_OPS:
        raise ValidationError(
            f"Unsupported calibration operation '{operation}' for '{field_name}'. "
            f"Allowed: {sorted(ALLOWED_CALIBRATION_OPS)}."
        )

    if "value" not in rule or isinstance(rule["value"], bool):
        raise ValidationError(
            f"Calibration rule for '{field_name}' requires a numeric 'value'."
        )
    try:
        factor = float(rule["value"])
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            f"Calibration 'value' for '{field_name}' must be numeric."
        ) from exc
    if not math.isfinite(factor):
        raise ValidationError(
            f"Calibration 'value' for '{field_name}' must be finite."
        )
    if operation == DIVIDE and factor == 0:
        raise ValidationError(
            f"Calibration division factor for '{field_name}' cannot be zero."
        )

    value_range = rule.get("range")
    if value_range is not None:
        if (
            not isinstance(value_range, (list, tuple))
            or len(value_range) != 2
            or any(isinstance(bound, bool) for bound in value_range)
        ):
            raise ValidationError(
                f"Calibration 'range' for '{field_name}' must be a 2-element [min, max] list."
            )
        try:
            low, high = float(value_range[0]), float(value_range[1])
        except (TypeError, ValueError) as exc:
            raise ValidationError(
                f"Calibration 'range' bounds for '{field_name}' must be numeric."
            ) from exc
        if not (math.isfinite(low) and math.isfinite(high)) or low >= high:
            raise ValidationError(
                f"Calibration 'range' for '{field_name}' must satisfy min < max with finite numbers."
            )


def validate_calibration_factors(value):
    if value is None or value == {}:
        return
    if not isinstance(value, dict):
        raise ValidationError("calibration_factors must be a JSON object.")

    for field_name, rule in value.items():
        if not isinstance(field_name, str) or not field_name.strip():
            raise ValidationError("Calibration factor keys must be non-empty strings.")
        if isinstance(rule, list):
            if not rule:
                raise ValidationError(
                    f"Calibration rule list for '{field_name}' cannot be empty."
                )
            for sub_rule in rule:
                if not isinstance(sub_rule, dict):
                    raise ValidationError(
                        f"Each conditional rule for '{field_name}' must be a JSON object."
                    )
                _validate_single_rule(field_name, sub_rule)
        else:
            _validate_single_rule(field_name, rule)
