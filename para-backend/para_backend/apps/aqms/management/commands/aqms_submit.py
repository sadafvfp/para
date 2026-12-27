from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils.dateparse import parse_datetime

from para_backend.apps.aqms.models import AQMSDeviceConnection, EnqueueReason
from para_backend.apps.aqms.services import AQMSRecoveryService, AQMSSubmissionService
from para_backend.apps.aqms.services.outbound.aggregation_service import (
    format_aqms_date_label,
    normalize_hour_bucket,
)
from para_backend.apps.aqms.tasks import process_device_aqms_queue
from para_backend.apps.device.utils import ensure_aware_datetime


class Command(BaseCommand):
    help = "Trigger outbound AQMS hourly discovery or historical backfill submission."

    def add_arguments(self, parser):
        parser.add_argument(
            "--aqms-id",
            type=int,
            default=None,
            help="Limit operation to a single AQMS station ID.",
        )
        parser.add_argument(
            "--start",
            type=str,
            default=None,
            help=(
                "Optional ISO start hour for manual backfill (AQMS end-of-hour "
                "convention by default, e.g. '2026-12-27T08:00:00' sends the "
                "07:00-08:00 average labeled '08:00:00'; pass --bucket-start to "
                "use raw CAGG bucket start timestamps)."
            ),
        )
        parser.add_argument(
            "--end",
            type=str,
            default=None,
            help="Optional ISO end hour for manual backfill (same convention as --start).",
        )
        parser.add_argument(
            "--bucket-start",
            action="store_true",
            help="Interpret --start/--end as raw TimescaleDB CAGG bucket start timestamps instead of AQMS end-of-hour labels.",
        )
        parser.add_argument(
            "--sync",
            action="store_true",
            help="Execute synchronously in this process instead of enqueuing Celery tasks.",
        )

    def handle(self, *args, **options):
        start_dt = None
        end_dt = None
        if options["start"]:
            parsed = parse_datetime(options["start"])
            if parsed is None:
                raise CommandError(f"Invalid --start datetime: {options['start']!r}")
            start_dt = normalize_hour_bucket(ensure_aware_datetime(parsed))
        if options["end"]:
            parsed = parse_datetime(options["end"])
            if parsed is None:
                raise CommandError(f"Invalid --end datetime: {options['end']!r}")
            end_dt = normalize_hour_bucket(ensure_aware_datetime(parsed))

        if (start_dt is None) != (end_dt is None):
            raise CommandError("Provide both --start and --end together for backfill.")

        aqms_id = options["aqms_id"]
        if start_dt and end_dt:
            if not options["bucket_start"]:
                start_dt = start_dt - timedelta(hours=1)
                end_dt = end_dt - timedelta(hours=1)

            if start_dt > end_dt:
                raise CommandError("--start must be less than or equal to --end.")

            latest_closed = AQMSRecoveryService.latest_closed_hour()
            if end_dt > latest_closed:
                raise CommandError(
                    "Cannot backfill an unclosed or future hour. "
                    f"Latest closed AQMS hour is '{format_aqms_date_label(latest_closed)}'."
                )

            qs = AQMSDeviceConnection.objects.filter(is_active=True)
            if aqms_id is not None:
                qs = qs.filter(aqms_id=aqms_id)
            connections = list(qs)
            if not connections:
                raise CommandError("No matching active AQMSDeviceConnection found.")

            conn_ids = []
            for conn in connections:
                cnt = AQMSRecoveryService.enqueue_range(
                    conn, start_dt, end_dt, reason=EnqueueReason.MANUAL_BACKFILL
                )
                self.stdout.write(
                    f"Enqueued {cnt} hour(s) for AQMS #{conn.aqms_id} "
                    f"(AQMS range {format_aqms_date_label(start_dt)} .. {format_aqms_date_label(end_dt)})."
                )
                conn_ids.append(conn.pk)
        else:
            summary = AQMSRecoveryService.discover_hourly_work()
            conn_ids = list(summary["connection_ids_to_dispatch"])
            if aqms_id is not None:
                conn_ids = list(
                    AQMSDeviceConnection.objects.filter(
                        pk__in=conn_ids, aqms_id=aqms_id
                    ).values_list("pk", flat=True)
                )
            self.stdout.write(f"Discovery summary: {summary}")

        for conn_id in conn_ids:
            if options["sync"]:
                res = AQMSSubmissionService.process_connection_queue(conn_id)
                self.stdout.write(self.style.SUCCESS(f"Connection {conn_id}: {res}"))
            else:
                process_device_aqms_queue.delay(conn_id)
                self.stdout.write(f"Dispatched Celery task for connection {conn_id}.")
