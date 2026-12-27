from django.core.management.base import BaseCommand, CommandError
from django.utils.dateparse import parse_datetime

from para_backend.apps.aqms.models import AQMSMeasurementGranularity
from para_backend.apps.aqms.services import AQMSImporterService
from para_backend.apps.device.utils import ensure_aware_datetime


class Command(BaseCommand):
    help = (
        "Scrape AQMS station measurements from https://aqms.doe.ir and upsert "
        "into device_aqms24 (24h), device_aqms12 (12h), and aqms_latest_measurement."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--start",
            type=str,
            default=None,
            help="Optional ISO start datetime (Asia/Tehran if naive), e.g. '2026-12-25T00:00:00'.",
        )
        parser.add_argument(
            "--end",
            type=str,
            default=None,
            help="Optional ISO end datetime (Asia/Tehran if naive).",
        )
        parser.add_argument(
            "--lookback",
            type=int,
            default=None,
            help="Number of recent hours to scrape when --start/--end are omitted.",
        )
        parser.add_argument(
            "--granularity",
            choices=["12", "24", "both"],
            default="both",
            help="Which AQMS dataset(s) to scrape (default: both).",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Run even if inbound_scraping_enabled is False in AQMSConfig.",
        )

    def handle(self, *args, **options):
        start_dt = None
        end_dt = None
        if options["start"]:
            parsed = parse_datetime(options["start"])
            if parsed is None:
                raise CommandError(f"Invalid --start datetime: {options['start']!r}")
            start_dt = ensure_aware_datetime(parsed)
        if options["end"]:
            parsed = parse_datetime(options["end"])
            if parsed is None:
                raise CommandError(f"Invalid --end datetime: {options['end']!r}")
            end_dt = ensure_aware_datetime(parsed)

        gran = options["granularity"]
        if gran == "both":
            result = AQMSImporterService.scrape_all(
                start_hour=start_dt,
                end_hour=end_dt,
                lookback_hours=options["lookback"],
                force=options["force"],
            )
            self.stdout.write(self.style.SUCCESS(f"AQMS scrape completed: {result}"))
            return

        gran_val = (
            AQMSMeasurementGranularity.TWELVE_HOURS
            if gran == "12"
            else AQMSMeasurementGranularity.TWENTY_FOUR_HOURS
        )
        res = AQMSImporterService.scrape_granularity(
            gran_val,
            start_hour=start_dt,
            end_hour=end_dt,
            lookback_hours=options["lookback"],
        )
        self.stdout.write(self.style.SUCCESS(f"AQMS {gran}h scrape completed: {res}"))
