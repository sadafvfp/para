from django.apps import AppConfig


class DeviceConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "para_backend.apps.device"

    def ready(self):
        print("device signals loaded")
        from . import signals
