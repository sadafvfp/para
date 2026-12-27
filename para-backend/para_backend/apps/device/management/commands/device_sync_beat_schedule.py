from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

DEVICE_BEAT_SPECS = (
    (
        "detect-offline-devices",
        "para_backend.apps.device.tasks.detect_offline_devices",
        {"minute": "*/5", "hour": "*", "day_of_week": "*", "day_of_month": "*", "month_of_year": "*"},
        "ingestion_db",
    ),
    (
        "sync-latest-thirty-min-sound",
        "para_backend.apps.device.tasks.sync_latest_thirty_min_sound",
        {"minute": "2,32", "hour": "*", "day_of_week": "*", "day_of_month": "*", "month_of_year": "*"},
        "ingestion_cagg",
    ),
    (
        "sync-latest-hourly-and-nowcast",
        "para_backend.apps.device.tasks.sync_latest_hourly_and_nowcast",
        {"minute": "3", "hour": "*", "day_of_week": "*", "day_of_month": "*", "month_of_year": "*"},
        "ingestion_cagg",
    ),
    (
        "sync-latest-daily-air",
        "para_backend.apps.device.tasks.sync_latest_daily_air",
        {"minute": "6", "hour": "10", "day_of_week": "*", "day_of_month": "*", "month_of_year": "*"},
        "ingestion_cagg",
    ),
    (
        "sync-latest-daily-sound",
        "para_backend.apps.device.tasks.sync_latest_daily_sound",
        {"minute": "6", "hour": "7,22", "day_of_week": "*", "day_of_month": "*", "month_of_year": "*"},
        "ingestion_cagg",
    ),
    (
        "sync-latest-daily-temperature",
        "para_backend.apps.device.tasks.sync_latest_daily_temperature",
        {"minute": "6", "hour": "0", "day_of_week": "*", "day_of_month": "*", "month_of_year": "*"},
        "ingestion_cagg",
    ),
)


class Command(BaseCommand):
    help = "Idempotently sync device periodic tasks into django-celery-beat DatabaseScheduler."

    def handle(self, *args, **options):
        try:
            from django_celery_beat.models import CrontabSchedule, PeriodicTask
        except ImportError as exc:
            raise CommandError("django-celery-beat is not installed.") from exc

        tz = getattr(settings, "CELERY_TIMEZONE", "Asia/Tehran")
        created_count = 0
        updated_count = 0

        for name, task_path, cron_kwargs, queue in DEVICE_BEAT_SPECS:
            schedule = CrontabSchedule.objects.filter(
                timezone=tz, **cron_kwargs
            ).first()
            if schedule is None:
                schedule = CrontabSchedule.objects.create(
                    timezone=tz, **cron_kwargs
                )
            _, created = PeriodicTask.objects.update_or_create(
                name=name,
                defaults={
                    "task": task_path,
                    "crontab": schedule,
                    "queue": queue,
                    "enabled": True,
                },
            )
            if created:
                created_count += 1
            else:
                updated_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Synced device periodic tasks into django-celery-beat "
                f"(created={created_count}, updated={updated_count})."
            )
        )
