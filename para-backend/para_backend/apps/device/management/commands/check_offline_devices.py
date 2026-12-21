from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from para_backend.apps.device.offline_monitoring import OfflineDeviceService


class Command(BaseCommand):
    help = (
        "Scan LatestData (Granularity.THREE_MINUTE, pre-interpolation) for offline "
        "devices/sub-devices (> 1 hour by default) and optionally audit historical "
        "raw tables (is_interpolated=False) for past outages."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--no-notify",
            action="store_true",
            help="Update OfflineDevice records without sending email notifications.",
        )
        parser.add_argument(
            "--reconcile-days",
            type=int,
            default=0,
            help=(
                "If > 0, also scan raw hypertables (WHERE is_interpolated = FALSE) "
                "over the last N days to backfill any historical > 1h offline gaps."
            ),
        )
        parser.add_argument(
            "--device-types",
            type=str,
            default="",
            help="Optional comma-separated device codes for --reconcile-days (e.g. SAPA,OSPM,KIT).",
        )

    def handle(self, *args, **options):
        send_notifications = not options["no_notify"]
        summary = OfflineDeviceService.scan_latest_data(
            send_notifications=send_notifications
        )
        self.stdout.write(
            self.style.SUCCESS(f"LatestData offline scan completed: {summary}")
        )

        reconcile_days = int(options["reconcile_days"] or 0)
        if reconcile_days > 0:
            now = timezone.now()
            start = now - timedelta(days=reconcile_days)
            codes = [
                c.strip()
                for c in (options["device_types"] or "").split(",")
                if c.strip()
            ] or None
            rec = OfflineDeviceService.reconcile_from_raw_history(
                start=start,
                end=now,
                device_codes=codes,
            )
            self.stdout.write(
                self.style.SUCCESS(
                    f"Raw pre-interpolation history audit ({reconcile_days}d) completed: {rec}"
                )
            )
