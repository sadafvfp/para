from django.conf import settings
from rest_framework.exceptions import ValidationError

from .constants import MAX_ERROR_CODE


def _mapping():
    return (
        getattr(settings, "SENSOR_ERROR_CODES", None)
        or getattr(settings, "OSPM_SENSOR_ERROR_CODES", None)
        or {}
    )


def parse_error_code(raw):
    """
    Parse ingestion/API ``error_code`` as a non-negative SMALLINT (0..32767).
    Returns None when raw is missing/blank (legacy clients).
    """
    if raw is None or raw == "":
        return None
    if isinstance(raw, bool):
        raise ValidationError({"error_code": "Must be a non-negative integer."})
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        if not text.isdigit():
            raise ValidationError({"error_code": "Must be a non-negative integer."})
        value = int(text)
    else:
        raise ValidationError({"error_code": "Must be a non-negative integer."})

    if value < 0:
        raise ValidationError({"error_code": "Must be a non-negative integer."})
    if value > MAX_ERROR_CODE:
        raise ValidationError(
            {"error_code": f"Must be less than or equal to {MAX_ERROR_CODE}."}
        )
    return value


def normalize_error_code(raw):
    return parse_error_code(raw)


def has_sensor_error(raw):
    code = parse_error_code(raw)
    return code is not None and code != 0


def sensor_error_code_label(raw):
    """Human-readable label for a stored error code."""
    code = parse_error_code(raw)
    if code is None or code == 0:
        return None
    mapping = _mapping()
    return mapping.get(code, str(code))


# Backward-compatible aliases
sensor_code_labels = sensor_error_code_label
parse_sensor_code_string = parse_error_code
normalize_sensor_code_string = normalize_error_code
