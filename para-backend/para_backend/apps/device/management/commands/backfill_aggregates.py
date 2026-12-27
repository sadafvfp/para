from django.core.management.base import BaseCommand, CommandError
from django.utils.dateparse import parse_datetime

from para_backend.apps.device.latest_sync import (
    AIR_AGGREGATE_DEVICE_TYPES,
    ALL_AGGREGATE_DEVICE_TYPES,
    LatestAggregateSyncService,
)
from para_backend.apps.device.services import ContinuousAggregateService
from para_backend.apps.device.utils import ensure_aware_datetime


class Command(BaseCommand):
    help = (
        "Manually refresh TimescaleDB continuous aggregates, backfill rolling "
        "device_air12/device_air24 tables, and resync LatestData over a time range."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--device-type",
            choices=list(ALL_AGGREGATE_DEVICE_TYPES),
            default=None,
            help="Limit backfill to a single aggregate device type (default: all).",
        )
        parser.add_argument(
            "--start",
            type=str,
            required=True,
            help="ISO start datetime (Asia/Tehran if naive), e.g. '2026-12-20T00:00:00'.",
        )
        parser.add_argument(
            "--end",
            type=str,
            required=True,
            help="ISO end datetime (Asia/Tehran if naive).",
        )

    def handle(self, *args, **options):
        start_parsed = parse_datetime(options["start"])
        end_parsed = parse_datetime(options["end"])
        if start_parsed is None or end_parsed is None:
            raise CommandError("Both --start and --end must be valid ISO datetimes.")
        start_dt = ensure_aware_datetime(start_parsed)
        end_dt = ensure_aware_datetime(end_parsed)
        if start_dt > end_dt:
            raise CommandError("--start must be <= --end.")

        target_types = (
            (options["device_type"],)
            if options["device_type"]
            else ALL_AGGREGATE_DEVICE_TYPES
        )

        for code in target_types:
            self.stdout.write(f"Refreshing CAGGs for {code} ({start_dt} -> {end_dt})...")
            ContinuousAggregateService.refresh_for_device(code, start_dt, end_dt)
            if code in AIR_AGGREGATE_DEVICE_TYPES:
                LatestAggregateSyncService.backfill_air_rolling_range(
                    code, start_dt, end_dt
                )
            LatestAggregateSyncService.sync_for_device_type(code)
            self.stdout.write(self.style.SUCCESS(f"Finished {code}."))
