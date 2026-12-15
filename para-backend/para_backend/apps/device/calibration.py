MULTIPLY = "*"
DIVIDE = "/"


def apply_calibration_rule(value, rule):
    if rule is None:
        return value

    if isinstance(rule, dict):
        rules = [rule]
    elif isinstance(rule, list):
        rules = rule
    else:
        return value * float(rule)

    for sub_rule in rules:
        value_range = sub_rule.get("range")
        if value_range is not None:
            min_value, max_value = value_range
            if not min_value <= value < max_value:
                continue

        operation = sub_rule.get("operation", MULTIPLY)
        factor = float(sub_rule["value"])

        if operation == MULTIPLY:
            return value * factor
        if operation == DIVIDE:
            return value / factor

        raise ValueError(f"Unsupported calibration operation: {operation}")

    return value


def apply_device_calibration(device_info, data):
    """Return a calibrated copy of ``data`` without mutating the caller's dict."""
    calibrated = dict(data)
    factors = getattr(device_info, "calibration_factors", None) or {}

    for field, rule in factors.items():
        value = calibrated.get(field)
        if value is not None and not isinstance(value, bool):
            calibrated[field] = apply_calibration_rule(value, rule)

    return calibrated
