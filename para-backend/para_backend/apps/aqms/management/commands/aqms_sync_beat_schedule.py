from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


AQMS_BEAT_SPECS = (
    (
        "aqms-discover-and-dispatch-hourly",
        "para_backend.apps.aqms.tasks.discover_and_dispatch_aqms_submissions",
        {"minute": "5", "hour": "*", "day_of_week": "*", "day_of_month": "*", "month_of_year": "*"},
    ),
    (
        "aqms-sweep-recovery-queue",
        "para_backend.apps.aqms.tasks.sweep_aqms_recovery_queue",
        {"minute": "*/10", "hour": "*", "day_of_week": "*", "day_of_month": "*", "month_of_year": "*"},
    ),
    (
        "aqms-recheck-credentials",
        "para_backend.apps.aqms.tasks.recheck_aqms_credentials",
        {"minute": "*/15", "hour": "*", "day_of_week": "*", "day_of_month": "*", "month_of_year": "*"},
    ),
    (
        "aqms-scrape-measurements-hourly",
        "para_backend.apps.aqms.tasks.scrape_aqms_measurements",
        {"minute": "15", "hour": "*", "day_of_week": "*", "day_of_month": "*", "month_of_year": "*"},
    ),
    (
        "aqms-prune-logs-daily",
        "para_backend.apps.aqms.tasks.prune_aqms_logs",
        {"minute": "30", "hour": "3", "day_of_week": "*", "day_of_month": "*", "month_of_year": "*"},
    ),
)


class Command(BaseCommand):
    help = "Idempotently sync AQMS periodic tasks into django-celery-beat DatabaseScheduler."

    def handle(self, *args, **options):
        try:
            from django_celery_beat.models import CrontabSchedule, PeriodicTask
        except ImportError as exc:
            raise CommandError("django-celery-beat is not installed.") from exc

        tz = getattr(settings, "CELERY_TIMEZONE", "Asia/Tehran")
        queue = getattr(settings, "AQMS_CELERY_QUEUE", "aqms")

        created_count = 0
        updated_count = 0
        for name, task_path, cron_kwargs in AQMS_BEAT_SPECS:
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
                f"Synced AQMS periodic tasks into django-celery-beat "
                f"(created={created_count}, updated={updated_count}, queue={queue})."
            )
        )
