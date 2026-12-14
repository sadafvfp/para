import os


def get_env_var(key, default=None):
    return os.environ.get(key, default)


def get_aqms_field(credential_id, field):
    return get_env_var(f"AQMS_{credential_id}_{field.upper()}")
