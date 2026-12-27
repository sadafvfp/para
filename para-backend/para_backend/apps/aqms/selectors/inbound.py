"""Optimized read queries / selectors for the AQMS inbound subsystem."""

from __future__ import annotations

from django.db.models import QuerySet

from ..models import AQMSLatestMeasurement, AQMSMeasurementGranularity, AQMSStation


def get_stations_queryset() -> QuerySet[AQMSStation]:
    return AQMSStation.objects.select_related("linked_device").order_by(
        "state_name", "station_name"
    )


def get_latest_measurements_queryset(
    *,
    granularity: int = AQMSMeasurementGranularity.TWELVE_HOURS,
    state_name: str | None = None,
    company_owned_only: bool = False,
    linked_only: bool = False,
) -> QuerySet[AQMSLatestMeasurement]:
    qs = AQMSLatestMeasurement.objects.select_related(
        "station", "station__linked_device"
    ).filter(granularity=int(granularity))

    if company_owned_only:
        qs = qs.filter(station__is_company_owned=True)
    if linked_only:
        qs = qs.filter(station__linked_device__isnull=False)
    if state_name:
        qs = qs.filter(station__state_name__icontains=state_name.strip())

    return qs.order_by("station__state_name", "station__station_name")
