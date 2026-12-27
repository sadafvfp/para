"""Optimized read queries / selectors for the AQMS outbound management panel."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.db.models import Count, Max, Q, QuerySet
from django.utils import timezone

from ..models import (
    AQMSAuthLog,
    AQMSConfig,
    AQMSCredential,
    AQMSDeviceConnection,
    AQMSPendingHour,
    AQMSScrapeLog,
    AQMSSubmissionLog,
    ConnectionHealth,
    CredentialAuthStatus,
    PendingHourStatus,
    SubmissionOutcome,
)


def get_credentials_queryset() -> QuerySet[AQMSCredential]:
    """Annotate credentials with active device count and pending historical hours."""
    return AQMSCredential.objects.annotate(
        connected_devices_count=Count(
            "device_connections",
            filter=Q(device_connections__is_active=True),
            distinct=True,
        ),
        total_devices_count=Count("device_connections", distinct=True),
        pending_hours_count=Count(
            "device_connections__pending_hours",
            filter=Q(device_connections__is_active=True),
            distinct=True,
        ),
    ).order_by("label", "id")


def get_connections_queryset() -> QuerySet[AQMSDeviceConnection]:
    """Annotate device connections with pending hour counts and select related objects."""
    return (
        AQMSDeviceConnection.objects.select_related("device", "credential")
        .annotate(
            pending_hours_count=Count("pending_hours", distinct=True),
            failed_permanent_count=Count(
                "pending_hours",
                filter=Q(
                    pending_hours__status__in=(
                        PendingHourStatus.FAILED_PERMANENT,
                        PendingHourStatus.NEEDS_CORRECTION,
                    )
                ),
                distinct=True,
            ),
            paused_auth_count=Count(
                "pending_hours",
                filter=Q(pending_hours__status=PendingHourStatus.PAUSED_AUTH),
                distinct=True,
            ),
            unknown_outcome_count=Count(
                "pending_hours",
                filter=Q(pending_hours__status=PendingHourStatus.UNKNOWN_OUTCOME),
                distinct=True,
            ),
        )
        .order_by("aqms_id")
    )


def get_outbound_dashboard_summary(*, warning_days: int | None = None) -> dict[str, Any]:
    """Build high-level diagnostics summary for the management panel overview."""
    cfg = AQMSConfig.get_effective()
    eff_warning_days = (
        int(warning_days) if warning_days is not None else int(cfg["expiry_warning_days"])
    )
    today = timezone.localdate()
    now = timezone.now()
    last_24h = now - timedelta(hours=24)

    credentials = list(AQMSCredential.objects.all())
    cred_summary = {
        "total": len(credentials),
        "active": 0,
        "valid": 0,
        "expiring_soon": 0,
        "expired": 0,
        "auth_failed": 0,
        "temporarily_unavailable": 0,
        "requiring_attention": 0,
    }
    for c in credentials:
        if c.is_active:
            cred_summary["active"] += 1
        exp_status = c.get_expiry_status(warning_days=eff_warning_days, today=today)
        if exp_status == "expiring_soon":
            cred_summary["expiring_soon"] += 1
        elif exp_status == "expired" or c.auth_status == CredentialAuthStatus.EXPIRED:
            cred_summary["expired"] += 1
        if c.auth_status == CredentialAuthStatus.VALID:
            cred_summary["valid"] += 1
        elif c.auth_status == CredentialAuthStatus.AUTH_FAILED:
            cred_summary["auth_failed"] += 1
        elif c.auth_status == CredentialAuthStatus.TEMPORARILY_UNAVAILABLE:
            cred_summary["temporarily_unavailable"] += 1
        if c.requires_attention(warning_days=eff_warning_days, today=today):
            cred_summary["requiring_attention"] += 1

    conn_agg = AQMSDeviceConnection.objects.aggregate(
        total=Count("id"),
        active=Count("id", filter=Q(is_active=True)),
        healthy=Count(
            "id",
            filter=Q(is_active=True, connection_health=ConnectionHealth.HEALTHY),
        ),
        degraded=Count(
            "id",
            filter=Q(is_active=True, connection_health=ConnectionHealth.DEGRADED),
        ),
        auth_blocked=Count(
            "id",
            filter=Q(is_active=True, connection_health=ConnectionHealth.AUTH_BLOCKED),
        ),
        error=Count(
            "id",
            filter=Q(is_active=True, connection_health=ConnectionHealth.ERROR),
        ),
        last_data_sent=Max("last_data_sent"),
    )

    pending_by_status = {
        row["status"]: row["cnt"]
        for row in AQMSPendingHour.objects.values("status").annotate(cnt=Count("id"))
    }
    total_pending = sum(pending_by_status.values())

    recent_sub = AQMSSubmissionLog.objects.filter(created_at__gte=last_24h).aggregate(
        total=Count("id"),
        success=Count("id", filter=Q(outcome=SubmissionOutcome.SUCCESS)),
        partial_success=Count("id", filter=Q(outcome=SubmissionOutcome.PARTIAL_SUCCESS)),
        failed=Count("id", filter=Q(outcome=SubmissionOutcome.FAILED)),
        unknown_outcome=Count("id", filter=Q(outcome=SubmissionOutcome.UNKNOWN_OUTCOME)),
    )

    last_comm = AQMSCredential.objects.aggregate(
        last_connection_success=Max("last_connection_success_at"),
        last_auth_success=Max("last_auth_success_at"),
    )
    last_failure_sub = (
        AQMSSubmissionLog.objects.exclude(outcome=SubmissionOutcome.SUCCESS)
        .select_related("connection", "credential")
        .order_by("-created_at")
        .first()
    )
    last_scrape_12 = (
        AQMSScrapeLog.objects.filter(granularity=12).order_by("-created_at").first()
    )
    last_scrape_24 = (
        AQMSScrapeLog.objects.filter(granularity=24).order_by("-created_at").first()
    )
    recent_auth_failures_24h = (
        AQMSAuthLog.objects.filter(created_at__gte=last_24h)
        .exclude(outcome="success")
        .count()
    )

    return {
        "warning_days_threshold": eff_warning_days,
        "outbound_enabled": cfg["outbound_enabled"],
        "inbound_scraping_enabled": cfg["inbound_scraping_enabled"],
        "credentials": cred_summary,
        "connections": {
            "total": conn_agg["total"] or 0,
            "active": conn_agg["active"] or 0,
            "healthy": conn_agg["healthy"] or 0,
            "degraded": conn_agg["degraded"] or 0,
            "auth_blocked": conn_agg["auth_blocked"] or 0,
            "error": conn_agg["error"] or 0,
        },
        "pending_hours": {
            "total": total_pending,
            "by_status": pending_by_status,
        },
        "submissions_last_24h": recent_sub,
        "auth_failures_last_24h": recent_auth_failures_24h,
        "last_successful_connection_at": last_comm["last_connection_success"],
        "last_successful_auth_at": last_comm["last_auth_success"],
        "last_successful_submission_at": conn_agg["last_data_sent"],
        "most_recent_submission_failure": (
            {
                "id": last_failure_sub.pk,
                "created_at": last_failure_sub.created_at,
                "aqms_id": last_failure_sub.aqms_id_snapshot,
                "credential_label": (
                    last_failure_sub.credential.label
                    if last_failure_sub.credential_id
                    else None
                ),
                "outcome": last_failure_sub.outcome,
                "failure_stage": last_failure_sub.failure_stage,
                "error_category": last_failure_sub.error_category,
                "http_status": last_failure_sub.http_status,
                "error_message": last_failure_sub.error_message,
            }
            if last_failure_sub is not None
            else None
        ),
        "last_scrape": {
            "12h": (
                {
                    "created_at": last_scrape_12.created_at,
                    "outcome": last_scrape_12.outcome,
                    "records_upserted": last_scrape_12.records_upserted,
                    "error_category": last_scrape_12.error_category,
                }
                if last_scrape_12 is not None
                else None
            ),
            "24h": (
                {
                    "created_at": last_scrape_24.created_at,
                    "outcome": last_scrape_24.outcome,
                    "records_upserted": last_scrape_24.records_upserted,
                    "error_category": last_scrape_24.error_category,
                }
                if last_scrape_24 is not None
                else None
            ),
        },
    }
