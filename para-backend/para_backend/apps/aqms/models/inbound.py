from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

from para_backend.apps.device.models import Device
from ..constants import AQMS_MEASUREMENT_AQI_FIELDS
from .enums import (
    AQMSMeasurementGranularity,
    ErrorCategory,
    FailureStage,
    ScrapeOutcome,
)


def normalize_persian_text(value: str | None) -> str:
    """Normalize whitespace and Arabic/Persian Yeh & Kaf variants for consistent station matching."""
    if not value:
        return ""
    cleaned = value.replace("\u064a", "\u06cc").replace("\u0643", "\u06a9")
    return " ".join(cleaned.strip().split())


def compute_overall_aqi_and_pollutant(
    values: dict[str, float | None],
) -> tuple[float | None, str]:
    """Derive overall AQI and dominant pollutant when AQMS omits them."""
    best_val: float | None = None
    best_name = ""
    for field_name, label in AQMS_MEASUREMENT_AQI_FIELDS:
        val = values.get(field_name)
        if val is None:
            continue
        if best_val is None or val > best_val:
            best_val = val
            best_name = label
    return best_val, best_name


class AQMSStation(models.Model):
    """
    External AQMS station discovered via scraping ``https://aqms.doe.ir``.
    Stored independently of internal ``device.Device`` records so scraped AQMS
    values can be compared side-by-side against our own measurements.
    """

    station_name = models.CharField(_("Station Name (FA)"), max_length=500, db_index=True)
    state_name = models.CharField(_("State / Province Name (FA)"), max_length=500, db_index=True)
    station_name_en = models.CharField(
        _("Station Name (EN)"),
        max_length=500,
        blank=True,
        default="",
    )
    state_name_en = models.CharField(
        _("State / Province Name (EN)"),
        max_length=500,
        blank=True,
        default="",
    )
    region_name = models.CharField(
        _("Region Name"),
        max_length=255,
        blank=True,
        default="",
    )
    linked_device = models.OneToOneField(
        Device,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="aqms_station",
        verbose_name=_("Linked Internal Device"),
        help_text=_(
            "Optional link to our corresponding internal Device for side-by-side comparison."
        ),
    )
    is_company_owned = models.BooleanField(
        _("Company Owned"),
        default=False,
        db_index=True,
    )
    is_active = models.BooleanField(
        _("Active on AQMS"),
        default=True,
        db_index=True,
    )
    first_seen_at = models.DateTimeField(auto_now_add=True, null=True)
    last_seen_at = models.DateTimeField(null=True, blank=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        db_table = "aqms_station"
        verbose_name = _("AQMS Station")
        verbose_name_plural = _("AQMS Stations")
        ordering = ("state_name", "station_name")
        constraints = [
            models.UniqueConstraint(
                fields=["station_name", "state_name"],
                name="unique_station_state",
            ),
        ]
        indexes = [
            models.Index(
                fields=["is_company_owned", "state_name"],
                name="aqms_station_owner_state_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.state_name} - {self.station_name}"

    @property
    def source_key(self) -> str:
        return f"{self.state_name}|{self.station_name}"

    def save(self, *args, **kwargs):
        self.station_name = normalize_persian_text(self.station_name)
        self.state_name = normalize_persian_text(self.state_name)
        self.station_name_en = (self.station_name_en or "").strip()
        self.state_name_en = (self.state_name_en or "").strip()
        self.region_name = normalize_persian_text(self.region_name)
        if self.linked_device_id is not None and not self.is_company_owned:
            self.is_company_owned = True
        super().save(*args, **kwargs)


class AQMSBaseMeasurement(models.Model):
    """
    Abstract base for unmanaged TimescaleDB hypertables ``device_aqms12`` and
    ``device_aqms24``. Uses ``db_constraint=False`` on ``station`` so TimescaleDB
    chunk compression works cleanly without FK limitations while retaining full
    Django ORM join ergonomics.
    """

    pk = models.CompositePrimaryKey("created_datetime", "station")

    created_datetime = models.DateTimeField()
    station = models.ForeignKey(
        AQMSStation,
        on_delete=models.PROTECT,
        db_constraint=False,
    )

    pm10_aqi = models.FloatField(null=True, blank=True)
    pm25_aqi = models.FloatField(null=True, blank=True)
    so2_aqi = models.FloatField(null=True, blank=True)
    no2_aqi = models.FloatField(null=True, blank=True)
    o3_aqi = models.FloatField(null=True, blank=True)
    co_aqi = models.FloatField(null=True, blank=True)

    aqi = models.FloatField(null=True, blank=True)
    pollutant = models.CharField(max_length=100, null=True, blank=True)

    class Meta:
        abstract = True


class Measurement12h(AQMSBaseMeasurement):
    """12-hour NowCast AQI measurements scraped from AQMS (remote type=2)."""

    class Meta:
        managed = False
        db_table = "device_aqms12"
        verbose_name = _("AQMS 12h Measurement")
        verbose_name_plural = _("AQMS 12h Measurements")


class Measurement24h(AQMSBaseMeasurement):
    """24-hour AQI measurements scraped from AQMS (remote type=1)."""

    class Meta:
        managed = False
        db_table = "device_aqms24"
        verbose_name = _("AQMS 24h Measurement")
        verbose_name_plural = _("AQMS 24h Measurements")


class AQMSLatestMeasurement(models.Model):
    """
    Lightweight latest-reading cache per ``(AQMSStation, granularity)`` (12h & 24h),
    mirroring ``device.LatestData``. Keeps panel dashboards and internal-vs-AQMS
    comparisons O(N) without scanning historical hypertable chunks.
    """

    station = models.ForeignKey(
        AQMSStation,
        on_delete=models.CASCADE,
        related_name="latest_measurements",
    )
    granularity = models.PositiveSmallIntegerField(
        _("Granularity"),
        choices=AQMSMeasurementGranularity.choices,
        db_index=True,
    )
    measured_at = models.DateTimeField(_("Measured At"), db_index=True)

    pm10_aqi = models.FloatField(null=True, blank=True)
    pm25_aqi = models.FloatField(null=True, blank=True)
    so2_aqi = models.FloatField(null=True, blank=True)
    no2_aqi = models.FloatField(null=True, blank=True)
    o3_aqi = models.FloatField(null=True, blank=True)
    co_aqi = models.FloatField(null=True, blank=True)

    aqi = models.FloatField(null=True, blank=True)
    pollutant = models.CharField(max_length=100, blank=True, default="")
    scraped_at = models.DateTimeField(_("Scraped At"))

    class Meta:
        db_table = "aqms_latest_measurement"
        verbose_name = _("AQMS Latest Measurement")
        verbose_name_plural = _("AQMS Latest Measurements")
        constraints = [
            models.UniqueConstraint(
                fields=["station", "granularity"],
                name="unique_aqms_latest_station_granularity",
            ),
        ]
        indexes = [
            models.Index(
                fields=["granularity", "-measured_at"],
                name="aqms_latest_gran_time_idx",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"{self.station} ({self.granularity}h) @ {self.measured_at:%Y-%m-%d %H:%M} "
            f"AQI={self.aqi}"
        )


class AQMSScrapeLog(models.Model):
    """Tracks execution health and diagnostics for inbound AQMS scraping runs."""

    granularity = models.PositiveSmallIntegerField(
        choices=AQMSMeasurementGranularity.choices,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    window_start = models.DateTimeField()
    window_end = models.DateTimeField()
    outcome = models.CharField(
        max_length=24,
        choices=ScrapeOutcome.choices,
        db_index=True,
    )
    hours_requested = models.PositiveIntegerField(default=0)
    hours_succeeded = models.PositiveIntegerField(default=0)
    stations_fetched = models.PositiveIntegerField(default=0)
    records_upserted = models.PositiveIntegerField(default=0)
    new_stations_created = models.PositiveIntegerField(default=0)

    failure_stage = models.CharField(
        max_length=32,
        choices=FailureStage.choices,
        blank=True,
        default="",
    )
    error_category = models.CharField(
        max_length=64,
        choices=ErrorCategory.choices,
        blank=True,
        default="",
    )
    error_code = models.CharField(max_length=64, blank=True, default="")
    exception_class = models.CharField(max_length=128, blank=True, default="")
    http_status = models.PositiveSmallIntegerField(null=True, blank=True)
    duration_ms = models.PositiveIntegerField(null=True, blank=True)
    sanitized_response = models.TextField(blank=True, default="")
    error_message = models.TextField(blank=True, default="")

    class Meta:
        db_table = "aqms_scrape_log"
        verbose_name = _("AQMS Scrape Log")
        verbose_name_plural = _("AQMS Scrape Logs")
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(
                fields=["granularity", "-created_at"],
                name="aqms_scrapelog_gran_time_idx",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"[{self.outcome}] AQMS Scrape {self.granularity}h "
            f"({self.records_upserted} rows) @ {self.created_at:%Y-%m-%d %H:%M:%S}"
        )
