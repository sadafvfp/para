"""Chunked log retention cleanup for AQMS auth, submission, and scrape logs."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging

from django.utils import timezone

from ...models import AQMSAuthLog, AQMSConfig, AQMSScrapeLog, AQMSSubmissionLog

logger = logging.getLogger("para_backend.aqms")

DEFAULT_DELETE_CHUNK_SIZE = 5000


class AQMSLogRetentionService:
    """
    Prunes expired rows from standard PostgreSQL AQMS log tables in bounded
    batches to prevent table bloat without holding long locks.
    """

    @staticmethod
    def _delete_older_than(
        model,
        cutoff: datetime,
        *,
        chunk_size: int = DEFAULT_DELETE_CHUNK_SIZE,
    ) -> int:
        total_deleted = 0
        while True:
            ids = list(
                model.objects.filter(created_at__lt=cutoff)
                .order_by("id")
                .values_list("id", flat=True)[:chunk_size]
            )
            if not ids:
                break
            deleted, _ = model.objects.filter(id__in=ids).delete()
            total_deleted += deleted
            if len(ids) < chunk_size:
                break
        return total_deleted

    @classmethod
    def prune_all(
        cls,
        *,
        now: datetime | None = None,
        chunk_size: int = DEFAULT_DELETE_CHUNK_SIZE,
    ) -> dict[str, int]:
        ref_now = now or timezone.now()
        cfg = AQMSConfig.get_effective()

        auth_cutoff = ref_now - timedelta(days=int(cfg["auth_log_retention_days"]))
        sub_cutoff = ref_now - timedelta(days=int(cfg["submission_log_retention_days"]))
        scrape_cutoff = ref_now - timedelta(days=int(cfg["scrape_log_retention_days"]))

        auth_deleted = cls._delete_older_than(
            AQMSAuthLog, auth_cutoff, chunk_size=chunk_size
        )
        sub_deleted = cls._delete_older_than(
            AQMSSubmissionLog, sub_cutoff, chunk_size=chunk_size
        )
        scrape_deleted = cls._delete_older_than(
            AQMSScrapeLog, scrape_cutoff, chunk_size=chunk_size
        )

        summary = {
            "auth_logs_deleted": auth_deleted,
            "submission_logs_deleted": sub_deleted,
            "scrape_logs_deleted": scrape_deleted,
        }
        logger.info("Pruned aged AQMS logs: %s", summary)
        return summary
