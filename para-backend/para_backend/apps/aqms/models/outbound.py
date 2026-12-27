from __future__ import annotations

from datetime import date
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from para_backend.apps.device.models import Device, DeviceCategory
from ..constants import (
    AQMS_CONFIG_CACHE_KEY,
    AQMS_CONFIG_CACHE_TTL_SECONDS,
    AQMS_CRED_COOLDOWN_PREFIX,
    AQMS_HOURLY_CAGG_BY_DEVICE_TYPE,
    AQMS_POLLUTANT_SPECS,
    AQMS_TOKEN_CACHE_PREFIX,
    DEFAULT_ENABLED_POLLUTANTS,
)
from ..crypto import CredentialVault, validate_aes_iv_b64, validate_aes_key_b64
from .enums import (
    AuthOutcome,
    AuthTrigger,
    ConnectionDataSource,
    ConnectionHealth,
    CredentialAuthStatus,
    EnqueueReason,
    ErrorCategory,
    FailureStage,
    PendingHourStatus,
    SubmissionOutcome,
)


def default_enabled_pollutants() -> list[str]:
    return list(DEFAULT_ENABLED_POLLUTANTS)


class AQMSConfig(models.Model):
    """
    Singleton operational configuration for AQMS outbound & inbound subsystems.
    Editable at runtime via Panel API or Django Admin without restarting workers;
    falls back to ``settings.AQMS_*`` when no DB row exists.
    """

    singleton_key = models.PositiveSmallIntegerField(
        default=1,
        unique=True,
        editable=False,
    )
    expiry_warning_days = models.PositiveSmallIntegerField(
        _("Credential Expiration Warning Threshold (Days)"),
        default=14,
        validators=[MinValueValidator(1), MaxValueValidator(365)],
        help_text=_(
            "Credentials expiring within this many days are flagged with an "
            "expiration warning in the management panel."
        ),
    )
    default_batch_size = models.PositiveSmallIntegerField(
        _("Default Historical Batch Size (Hours)"),
        default=24,
        validators=[MinValueValidator(1), MaxValueValidator(168)],
        help_text=_(
            "Maximum number of hourly records submitted in a single AQMS JSON request."
        ),
    )
    max_batches_per_run = models.PositiveSmallIntegerField(
        _("Max Batches per Worker Run"),
        default=10,
        validators=[MinValueValidator(1), MaxValueValidator(100)],
        help_text=_(
            "Maximum batches drained per device in a single Celery task invocation "
            "before yielding a continuation task."
        ),
    )
    auth_recheck_interval_minutes = models.PositiveSmallIntegerField(
        _("Auth Recheck Interval (Minutes)"),
        default=60,
        validators=[MinValueValidator(5), MaxValueValidator(1440)],
        help_text=_(
            "Base interval between authentication rechecks for expired or failing credentials."
        ),
    )
    auth_log_retention_days = models.PositiveSmallIntegerField(
        _("Auth Log Retention (Days)"),
        default=90,
        validators=[MinValueValidator(1), MaxValueValidator(3650)],
    )
    submission_log_retention_days = models.PositiveSmallIntegerField(
        _("Submission Log Retention (Days)"),
        default=90,
        validators=[MinValueValidator(1), MaxValueValidator(3650)],
    )
    scrape_log_retention_days = models.PositiveSmallIntegerField(
        _("Scrape Log Retention (Days)"),
        default=30,
        validators=[MinValueValidator(1), MaxValueValidator(3650)],
    )
    scrape_lookback_hours = models.PositiveSmallIntegerField(
        _("Scrape Lookback Window (Hours)"),
        default=3,
        validators=[MinValueValidator(1), MaxValueValidator(72)],
        help_text=_(
            "Number of recent hours scraped per scheduled hourly run to catch delayed AQMS updates."
        ),
    )
    outbound_enabled = models.BooleanField(
        _("Outbound Submission Enabled"),
        default=True,
    )
    inbound_scraping_enabled = models.BooleanField(
        _("Inbound Scraping Enabled"),
        default=True,
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "aqms_config"
        verbose_name = _("AQMS Configuration")
        verbose_name_plural = _("AQMS Configuration")

    def __str__(self) -> str:
        out_state = "ON" if self.outbound_enabled else "OFF"
        in_state = "ON" if self.inbound_scraping_enabled else "OFF"
        return (
            f"AQMS Config (outbound={out_state}, inbound={in_state}, "
            f"warn={self.expiry_warning_days}d, batch={self.default_batch_size}h)"
        )

    def save(self, *args, **kwargs):
        self.singleton_key = 1
        super().save(*args, **kwargs)
        try:
            cache.delete(AQMS_CONFIG_CACHE_KEY)
        except Exception:
            pass

    def delete(self, *args, **kwargs):
        result = super().delete(*args, **kwargs)
        try:
            cache.delete(AQMS_CONFIG_CACHE_KEY)
        except Exception:
            pass
        return result

    @classmethod
    def get_effective(cls) -> dict[str, Any]:
        """Return effective runtime config (DB singleton cached 30s -> settings defaults)."""
        try:
            cached = cache.get(AQMS_CONFIG_CACHE_KEY)
            if isinstance(cached, dict):
                return cached
        except Exception:
            pass

        defaults = {
            "expiry_warning_days": int(getattr(settings, "AQMS_EXPIRY_WARNING_DAYS", 14)),
            "default_batch_size": int(getattr(settings, "AQMS_DEFAULT_BATCH_SIZE", 24)),
            "max_batches_per_run": int(getattr(settings, "AQMS_MAX_BATCHES_PER_RUN", 10)),
            "auth_recheck_interval_minutes": int(
                getattr(settings, "AQMS_AUTH_RECHECK_INTERVAL_MINUTES", 60)
            ),
            "auth_log_retention_days": int(
                getattr(settings, "AQMS_AUTH_LOG_RETENTION_DAYS", 90)
            ),
            "submission_log_retention_days": int(
                getattr(settings, "AQMS_SUBMISSION_LOG_RETENTION_DAYS", 90)
            ),
            "scrape_log_retention_days": int(
                getattr(settings, "AQMS_SCRAPE_LOG_RETENTION_DAYS", 30)
            ),
            "scrape_lookback_hours": int(getattr(settings, "AQMS_SCRAPE_LOOKBACK_HOURS", 3)),
            "outbound_enabled": True,
            "inbound_scraping_enabled": True,
        }

        try:
            row = cls.objects.filter(singleton_key=1).first()
            if row is not None:
                defaults.update(
                    {
                        "expiry_warning_days": row.expiry_warning_days,
                        "default_batch_size": row.default_batch_size,
                        "max_batches_per_run": row.max_batches_per_run,
                        "auth_recheck_interval_minutes": row.auth_recheck_interval_minutes,
                        "auth_log_retention_days": row.auth_log_retention_days,
                        "submission_log_retention_days": row.submission_log_retention_days,
                        "scrape_log_retention_days": row.scrape_log_retention_days,
                        "scrape_lookback_hours": row.scrape_lookback_hours,
                        "outbound_enabled": row.outbound_enabled,
                        "inbound_scraping_enabled": row.inbound_scraping_enabled,
                    }
                )
        except Exception:
            pass

        try:
            cache.set(AQMS_CONFIG_CACHE_KEY, defaults, timeout=AQMS_CONFIG_CACHE_TTL_SECONDS)
        except Exception:
            pass
        return defaults


class AQMSCredential(models.Model):
    """
    Shared AQMS API credential account. One credential can serve multiple devices
    (e.g. ~20 monitoring stations). Recoverable secrets (password, AES-256 key,
    AES IV) are stored exclusively as authenticated ``MultiFernet`` ciphertext and
    are never auto-decrypted on ORM load or exposed in API/admin/logs.
    """

    label = models.CharField(
        _("Label"),
        max_length=120,
        unique=True,
        help_text=_("Human-readable account identifier displayed in the management panel."),
    )
    username = models.CharField(
        _("AQMS Username"),
        max_length=150,
        unique=True,
    )
    password_encrypted = models.TextField(
        _("Encrypted Password"),
        editable=False,
        blank=True,
        default="",
    )
    aes_key_encrypted = models.TextField(
        _("Encrypted AES Key"),
        editable=False,
        blank=True,
        default="",
    )
    aes_iv_encrypted = models.TextField(
        _("Encrypted AES IV"),
        editable=False,
        blank=True,
        default="",
    )
    encryption_key_version = models.PositiveSmallIntegerField(
        _("Encryption Key Version"),
        default=1,
    )
    expiration_date = models.DateField(
        _("Expiration Date"),
        null=True,
        blank=True,
        db_index=True,
    )
    is_active = models.BooleanField(
        _("Active"),
        default=True,
        db_index=True,
    )

    # Authentication & remote health tracking
    auth_status = models.CharField(
        _("Authentication Status"),
        max_length=32,
        choices=CredentialAuthStatus.choices,
        default=CredentialAuthStatus.UNKNOWN,
        db_index=True,
    )
    last_auth_attempt_at = models.DateTimeField(
        _("Last Auth Attempt"),
        null=True,
        blank=True,
    )
    last_auth_success_at = models.DateTimeField(
        _("Last Successful Auth"),
        null=True,
        blank=True,
    )
    last_connection_success_at = models.DateTimeField(
        _("Last Successful AQMS Communication"),
        null=True,
        blank=True,
    )
    last_failure_at = models.DateTimeField(
        _("Last Failure At"),
        null=True,
        blank=True,
    )
    last_failure_stage = models.CharField(
        _("Last Failure Stage"),
        max_length=32,
        choices=FailureStage.choices,
        blank=True,
        default="",
    )
    last_error_category = models.CharField(
        _("Last Error Category"),
        max_length=64,
        choices=ErrorCategory.choices,
        blank=True,
        default="",
    )
    last_http_status = models.PositiveSmallIntegerField(
        _("Last HTTP Status"),
        null=True,
        blank=True,
    )
    last_error_message = models.TextField(
        _("Last Sanitized Error"),
        blank=True,
        default="",
    )
    consecutive_auth_failures = models.PositiveIntegerField(
        _("Consecutive Auth Failures"),
        default=0,
    )
    next_auth_recheck_at = models.DateTimeField(
        _("Next Scheduled Auth Recheck"),
        null=True,
        blank=True,
        db_index=True,
    )
    notes = models.TextField(_("Notes"), blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "aqms_credential"
        verbose_name = _("AQMS Credential")
        verbose_name_plural = _("AQMS Credentials")
        ordering = ("label", "id")

    def __str__(self) -> str:
        return f"{self.label} ({self.username})"

    def __repr__(self) -> str:
        return (
            f"<AQMSCredential id={self.pk} label={self.label!r} "
            f"username={self.username!r} auth_status={self.auth_status!r}>"
        )

    # --- Secret setters & presence indicators (never expose plaintext) ---

    def set_password(self, raw_password: str) -> None:
        if not isinstance(raw_password, str) or not raw_password:
            raise ValidationError({"password": _("Password cannot be empty.")})
        self.password_encrypted = CredentialVault.encrypt_secret(raw_password)

    def set_aes_key(self, raw_key_b64: str) -> None:
        try:
            validate_aes_key_b64(raw_key_b64)
        except ValueError as exc:
            raise ValidationError({"aes_key": str(exc)}) from exc
        self.aes_key_encrypted = CredentialVault.encrypt_secret(raw_key_b64.strip())

    def set_aes_iv(self, raw_iv_b64: str) -> None:
        try:
            validate_aes_iv_b64(raw_iv_b64)
        except ValueError as exc:
            raise ValidationError({"aes_iv": str(exc)}) from exc
        self.aes_iv_encrypted = CredentialVault.encrypt_secret(raw_iv_b64.strip())

    def rotate_encrypted_fields(self, *, new_version: int | None = None) -> bool:
        """Re-encrypt stored ciphertexts with the current primary Fernet key."""
        changed = False
        for attr in ("password_encrypted", "aes_key_encrypted", "aes_iv_encrypted"):
            val = getattr(self, attr)
            if val:
                setattr(self, attr, CredentialVault.rotate_ciphertext(val))
                changed = True
        if changed and new_version is not None:
            self.encryption_key_version = new_version
        return changed

    def reset_auth_state_after_secret_change(self) -> None:
        self.auth_status = CredentialAuthStatus.UNKNOWN
        self.consecutive_auth_failures = 0
        self.next_auth_recheck_at = None
        self.clear_runtime_caches()

    def clear_runtime_caches(self) -> None:
        if self.pk is None:
            return
        try:
            cache.delete(f"{AQMS_TOKEN_CACHE_PREFIX}:{self.pk}")
            cache.delete(f"{AQMS_CRED_COOLDOWN_PREFIX}:{self.pk}")
        except Exception:
            pass

    @property
    def has_password(self) -> bool:
        return bool(self.password_encrypted)

    @property
    def has_aes_key(self) -> bool:
        return bool(self.aes_key_encrypted)

    @property
    def has_aes_iv(self) -> bool:
        return bool(self.aes_iv_encrypted)

    @property
    def has_complete_secrets(self) -> bool:
        return self.has_password and self.has_aes_key and self.has_aes_iv

    # --- Dynamic expiration helpers (configurable threshold) ---

    def days_until_expiration(self, *, today: date | None = None) -> int | None:
        if self.expiration_date is None:
            return None
        ref_today = today or timezone.localdate()
        return (self.expiration_date - ref_today).days

    def is_date_expired(self, *, today: date | None = None) -> bool:
        days = self.days_until_expiration(today=today)
        return days is not None and days < 0

    def get_expiry_status(
        self, *, warning_days: int | None = None, today: date | None = None
    ) -> str:
        days = self.days_until_expiration(today=today)
        if days is None:
            return "no_expiry"
        if days < 0:
            return "expired"
        threshold = (
            warning_days
            if warning_days is not None
            else AQMSConfig.get_effective()["expiry_warning_days"]
        )
        if days <= threshold:
            return "expiring_soon"
        return "ok"

    def is_submission_blocked(self, *, today: date | None = None) -> bool:
        """
        True when submissions must pause because this credential is inactive,
        known invalid/expired, or missing secrets.
        A ``temporarily_unavailable`` credential is NOT blocked permanently.
        """
        if not self.is_active or not self.has_complete_secrets:
            return True
        if self.auth_status in (
            CredentialAuthStatus.EXPIRED,
            CredentialAuthStatus.AUTH_FAILED,
        ):
            return True
        return self.is_date_expired(today=today)

    def requires_attention(
        self, *, warning_days: int | None = None, today: date | None = None
    ) -> bool:
        if not self.is_active:
            return False
        if not self.has_complete_secrets:
            return True
        if self.auth_status in (
            CredentialAuthStatus.EXPIRED,
            CredentialAuthStatus.AUTH_FAILED,
        ):
            return True
        if self.last_error_category == ErrorCategory.TLS_CERTIFICATE_ERROR:
            return True
        return self.get_expiry_status(warning_days=warning_days, today=today) in (
            "expired",
            "expiring_soon",
        )


class AQMSDeviceConnection(models.Model):
    """
    Represents a device's current outbound AQMS connection.

    Enforces:
    - At most ONE AQMS connection (and therefore strictly ONE active credential)
      per internal ``Device`` via ``OneToOneField``.
    - Every active connection MUST have an assigned ``credential`` via DB
      ``CheckConstraint``.
    - Supports both internal TimescaleDB devices (``INTERNAL_DB``) and external
      Shiraz municipality SARV stations (``SHIRAZ_SARV``).
    """

    device = models.OneToOneField(
        Device,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="aqms_connection",
        verbose_name=_("Internal Device"),
    )
    credential = models.ForeignKey(
        AQMSCredential,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="device_connections",
        verbose_name=_("Active AQMS Credential"),
    )
    aqms_id = models.PositiveBigIntegerField(
        _("AQMS Station ID"),
        unique=True,
        validators=[MinValueValidator(1)],
    )
    aqms_name = models.CharField(
        _("AQMS Station Name"),
        max_length=255,
        blank=True,
        default="",
    )
    data_source = models.CharField(
        _("Data Source"),
        max_length=24,
        choices=ConnectionDataSource.choices,
        default=ConnectionDataSource.INTERNAL_DB,
        db_index=True,
    )
    external_source_id = models.CharField(
        _("External Source Station ID"),
        max_length=64,
        blank=True,
        default="",
        help_text=_(
            "Optional cached upstream station identifier for external sources (e.g. Shiraz SARV ID)."
        ),
    )
    external_station_name = models.CharField(
        _("External Source Station Name"),
        max_length=255,
        blank=True,
        default="",
        help_text=_(
            "Station name on the external source (e.g. Shiraz SARV) used for matching if external_source_id is blank."
        ),
    )
    enabled_pollutants = models.JSONField(
        _("Enabled Pollutants"),
        default=default_enabled_pollutants,
        help_text=_(
            "List of AQMS pollutant keys to submit, e.g. ['PM10', 'PM2_5'] or "
            "['PM10', 'PM2_5', 'SO2', 'NO2', 'O3', 'CO']."
        ),
    )
    is_active = models.BooleanField(
        _("Active"),
        default=True,
        db_index=True,
    )
    connected_at = models.DateField(
        _("Onboarding / Connection Date"),
        null=True,
        blank=True,
    )

    # Submission watermarks & timestamps
    first_data_sent = models.DateTimeField(
        _("First Successful Submission"),
        null=True,
        blank=True,
    )
    last_data_sent = models.DateTimeField(
        _("Most Recent Successful Submission"),
        null=True,
        blank=True,
        db_index=True,
    )
    last_submitted_hour = models.DateTimeField(
        _("Latest Confirmed Measurement Hour"),
        null=True,
        blank=True,
    )
    last_discovered_hour = models.DateTimeField(
        _("Latest Discovered Hour"),
        null=True,
        blank=True,
        help_text=_(
            "Watermark of the most recent completed hourly bucket scanned into AQMSPendingHour."
        ),
    )
    last_attempt_at = models.DateTimeField(
        _("Last Submission Attempt"),
        null=True,
        blank=True,
    )

    # Health & failure diagnostics
    connection_health = models.CharField(
        _("Connection Health"),
        max_length=24,
        choices=ConnectionHealth.choices,
        default=ConnectionHealth.UNKNOWN,
        db_index=True,
    )
    last_failure_at = models.DateTimeField(
        _("Last Failure At"),
        null=True,
        blank=True,
    )
    last_failure_stage = models.CharField(
        _("Last Failure Stage"),
        max_length=32,
        choices=FailureStage.choices,
        blank=True,
        default="",
    )
    last_error_category = models.CharField(
        _("Last Error Category"),
        max_length=64,
        choices=ErrorCategory.choices,
        blank=True,
        default="",
    )
    last_http_status = models.PositiveSmallIntegerField(
        _("Last HTTP Status"),
        null=True,
        blank=True,
    )
    last_error_message = models.TextField(
        _("Last Sanitized Error"),
        blank=True,
        default="",
    )
    consecutive_failures = models.PositiveIntegerField(
        _("Consecutive Failures"),
        default=0,
    )
    next_retry_at = models.DateTimeField(
        _("Next Scheduled Retry"),
        null=True,
        blank=True,
        db_index=True,
    )
    credential_assigned_at = models.DateTimeField(
        _("Credential Assigned At"),
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "aqms_device_connection"
        verbose_name = _("AQMS Device Connection")
        verbose_name_plural = _("AQMS Device Connections")
        ordering = ("aqms_id",)
        constraints = [
            models.CheckConstraint(
                condition=Q(is_active=False) | Q(credential__isnull=False),
                name="aqms_conn_active_requires_credential",
            ),
            models.CheckConstraint(
                condition=(
                    Q(data_source=ConnectionDataSource.SHIRAZ_SARV)
                    | Q(device__isnull=False)
                ),
                name="aqms_conn_internal_requires_device",
            ),
        ]
        indexes = [
            models.Index(
                fields=["is_active", "credential"],
                name="aqms_conn_active_cred_idx",
            ),
            models.Index(
                fields=["connection_health", "is_active"],
                name="aqms_conn_health_active_idx",
            ),
        ]

    def __str__(self) -> str:
        name = self.aqms_name or self.external_station_name or (
            self.device.station_name if self.device_id and self.device else ""
        )
        suffix = f" - {name}" if name else ""
        return f"AQMS #{self.aqms_id}{suffix}"

    @property
    def display_station_name(self) -> str:
        if self.aqms_name:
            return self.aqms_name
        if self.device_id and self.device and self.device.station_name:
            return self.device.station_name
        if self.external_station_name:
            return self.external_station_name
        return f"AQMS #{self.aqms_id}"

    @property
    def includes_gases(self) -> bool:
        return any(
            p in {"SO2", "NO2", "O3", "CO", "NO", "NOx"}
            for p in (self.enabled_pollutants or ())
        )

    def clean(self) -> None:
        super().clean()
        errors: dict[str, Any] = {}

        if self.is_active and self.credential_id is None:
            errors["credential"] = _(
                "An active AQMS device connection must be assigned a credential."
            )

        if (
            self.data_source == ConnectionDataSource.INTERNAL_DB
            and self.device_id is None
        ):
            errors["device"] = _(
                "Internal DB connections must reference an internal Device."
            )

        if self.device_id is not None and self.device is not None:
            if self.device.category != DeviceCategory.AIR:
                errors["device"] = _(
                    "Only air-quality monitoring devices can be connected to AQMS."
                )

        # Validate enabled_pollutants
        pollutants = self.enabled_pollutants
        if not isinstance(pollutants, list) or not pollutants:
            errors["enabled_pollutants"] = _(
                "enabled_pollutants must be a non-empty list of AQMS pollutant codes."
            )
        else:
            invalid = [p for p in pollutants if p not in AQMS_POLLUTANT_SPECS]
            if invalid:
                errors["enabled_pollutants"] = _(
                    f"Unsupported AQMS pollutant code(s): {', '.join(map(str, invalid))}."
                )
            elif (
                self.data_source == ConnectionDataSource.INTERNAL_DB
                and self.device_id is not None
                and self.device is not None
            ):
                cagg_cfg = AQMS_HOURLY_CAGG_BY_DEVICE_TYPE.get(self.device.device_type)
                if cagg_cfg is None:
                    errors["device"] = _(
                        f"Device type '{self.device.device_type}' does not have an hourly air aggregate."
                    )
                else:
                    supported_cols = cagg_cfg[1]
                    unsupported_for_device = [
                        p
                        for p in pollutants
                        if AQMS_POLLUTANT_SPECS[p].db_column not in supported_cols
                    ]
                    if unsupported_for_device:
                        errors["enabled_pollutants"] = _(
                            f"Pollutant(s) {', '.join(unsupported_for_device)} are not "
                            f"supported by device type '{self.device.device_type}'."
                        )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if isinstance(self.enabled_pollutants, list):
            # Preserve order while deduplicating
            self.enabled_pollutants = list(dict.fromkeys(self.enabled_pollutants))
        if not self.is_active:
            self.connection_health = ConnectionHealth.INACTIVE
        super().save(*args, **kwargs)


class AQMSCredentialAssignmentHistory(models.Model):
    """
    Append-only audit trail of credential assignments and reassignments.
    NEVER consulted at runtime to choose the credential for submissions or recovery.
    """

    connection = models.ForeignKey(
        AQMSDeviceConnection,
        on_delete=models.CASCADE,
        related_name="assignment_history",
    )
    device = models.ForeignKey(
        Device,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="aqms_credential_history",
    )
    previous_credential = models.ForeignKey(
        AQMSCredential,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    new_credential = models.ForeignKey(
        AQMSCredential,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    reason = models.CharField(_("Reason"), max_length=255, blank=True, default="")
    assigned_at = models.DateTimeField(auto_now_add=True, db_index=True)
    unassigned_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "aqms_credential_assignment_history"
        verbose_name = _("AQMS Credential Assignment History")
        verbose_name_plural = _("AQMS Credential Assignment History")
        ordering = ("-assigned_at", "-id")
        indexes = [
            models.Index(
                fields=["connection", "-assigned_at"],
                name="aqms_assign_hist_conn_idx",
            ),
        ]

    def __str__(self) -> str:
        prev_lbl = self.previous_credential.label if self.previous_credential_id else "None"
        new_lbl = self.new_credential.label if self.new_credential_id else "None"
        return f"AQMS #{self.connection.aqms_id}: {prev_lbl} -> {new_lbl}"


class AQMSPendingHour(models.Model):
    """
    Device-centric tracker for unsent, retrying, paused, or uncertain hourly
    measurement buckets.

    CRITICAL INVARIANTS:
    - Intentionally has NO credential ForeignKey. The active credential is always
      resolved from ``connection.credential`` right before sending each batch.
    - For internal DB devices, ``cached_payload`` remains ``NULL`` so hourly
      averages are always read fresh from ``hourly_*`` CAGGs (avoiding stale
      overwrites if measurements were corrected).
    - For external sources without historical query APIs (e.g. Shiraz SARV),
      ``cached_payload`` preserves the captured hourly snapshot so it is never
      lost during an AQMS outage.
    - Rows are removed once AQMS explicitly confirms the hour's timestamp in
      the decrypted HTTP 200 response.
    """

    connection = models.ForeignKey(
        AQMSDeviceConnection,
        on_delete=models.CASCADE,
        related_name="pending_hours",
    )
    measurement_hour = models.DateTimeField(
        _("Measurement Hour (Bucket Start)"),
        db_index=True,
        help_text=_(
            "Start of the 1-hour bucket (Asia/Tehran aligned); sent to AQMS with "
            "end-of-hour label (measurement_hour + 1h)."
        ),
    )
    status = models.CharField(
        _("Status"),
        max_length=24,
        choices=PendingHourStatus.choices,
        default=PendingHourStatus.PENDING,
        db_index=True,
    )
    source_reason = models.CharField(
        _("Enqueue Reason"),
        max_length=24,
        choices=EnqueueReason.choices,
        default=EnqueueReason.SCHEDULED,
    )
    cached_payload = models.JSONField(
        _("Cached External Payload"),
        null=True,
        blank=True,
        help_text=_(
            "Only populated for external non-historical sources (e.g. Shiraz SARV). "
            "Always NULL for internal TimescaleDB devices."
        ),
    )
    attempt_count = models.PositiveIntegerField(_("Attempts"), default=0)
    first_enqueued_at = models.DateTimeField(auto_now_add=True)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    next_retry_at = models.DateTimeField(null=True, blank=True, db_index=True)
    locked_at = models.DateTimeField(null=True, blank=True)
    last_failure_stage = models.CharField(
        max_length=32,
        choices=FailureStage.choices,
        blank=True,
        default="",
    )
    last_error_category = models.CharField(
        max_length=64,
        choices=ErrorCategory.choices,
        blank=True,
        default="",
    )
    last_http_status = models.PositiveSmallIntegerField(null=True, blank=True)
    last_error_message = models.TextField(blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "aqms_pending_hour"
        verbose_name = _("AQMS Pending Hour")
        verbose_name_plural = _("AQMS Pending Hours")
        ordering = ("measurement_hour", "id")
        constraints = [
            models.UniqueConstraint(
                fields=["connection", "measurement_hour"],
                name="unique_aqms_pending_connection_hour",
            ),
        ]
        indexes = [
            models.Index(
                fields=["connection", "status", "next_retry_at", "measurement_hour"],
                name="aqms_pending_dispatch_idx",
            ),
            models.Index(
                fields=["status", "next_retry_at"],
                name="aqms_pending_status_retry_idx",
            ),
            models.Index(
                fields=["status", "locked_at"],
                name="aqms_pending_inflight_idx",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"AQMS #{self.connection.aqms_id} @ {self.measurement_hour:%Y-%m-%d %H:%M} "
            f"[{self.status}]"
        )


class AQMSAuthLog(models.Model):
    """
    Structured authentication-level audit & diagnostic log (replaces legacy AQMSLog1).
    Never stores passwords, encryption keys, IVs, or Bearer tokens.
    """

    credential = models.ForeignKey(
        AQMSCredential,
        on_delete=models.CASCADE,
        related_name="auth_logs",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    outcome = models.CharField(
        max_length=32,
        choices=AuthOutcome.choices,
        db_index=True,
    )
    trigger = models.CharField(
        max_length=24,
        choices=AuthTrigger.choices,
        default=AuthTrigger.SUBMISSION,
    )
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
        db_index=True,
    )
    error_code = models.CharField(max_length=64, blank=True, default="")
    exception_class = models.CharField(max_length=128, blank=True, default="")
    is_transient = models.BooleanField(null=True, blank=True)
    http_status = models.PositiveSmallIntegerField(null=True, blank=True)
    request_path = models.CharField(max_length=255, blank=True, default="")
    duration_ms = models.PositiveIntegerField(null=True, blank=True)
    token_expires_in = models.PositiveIntegerField(null=True, blank=True)
    sanitized_response = models.TextField(blank=True, default="")
    error_message = models.TextField(blank=True, default="")

    class Meta:
        db_table = "aqms_auth_log"
        verbose_name = _("AQMS Authentication Log")
        verbose_name_plural = _("AQMS Authentication Logs")
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(
                fields=["credential", "-created_at"],
                name="aqms_authlog_cred_time_idx",
            ),
            models.Index(
                fields=["outcome", "-created_at"],
                name="aqms_authlog_outcome_time_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"[{self.outcome}] {self.credential.label} @ {self.created_at:%Y-%m-%d %H:%M:%S}"


class AQMSSubmissionLog(models.Model):
    """
    Structured data-submission-level audit & diagnostic log (replaces legacy AQMSLog2).
    Records the exact credential used for each attempt, measurement window, record counts,
    structured failure classification, and sanitized response excerpts.
    """

    connection = models.ForeignKey(
        AQMSDeviceConnection,
        on_delete=models.CASCADE,
        related_name="submission_logs",
    )
    device = models.ForeignKey(
        Device,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="aqms_submission_logs",
    )
    credential = models.ForeignKey(
        AQMSCredential,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="submission_logs",
        help_text=_("Exact credential actually used for this submission attempt."),
    )
    aqms_id_snapshot = models.PositiveBigIntegerField(_("AQMS ID Snapshot"))
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    outcome = models.CharField(
        max_length=24,
        choices=SubmissionOutcome.choices,
        db_index=True,
    )
    period_start = models.DateTimeField(db_index=True)
    period_end = models.DateTimeField()
    record_count = models.PositiveIntegerField(default=0)
    accepted_count = models.PositiveIntegerField(default=0)
    is_backfill = models.BooleanField(default=False, db_index=True)
    retry_attempt = models.PositiveSmallIntegerField(default=1)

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
        db_index=True,
    )
    error_code = models.CharField(max_length=64, blank=True, default="")
    exception_class = models.CharField(max_length=128, blank=True, default="")
    is_transient = models.BooleanField(null=True, blank=True)
    http_status = models.PositiveSmallIntegerField(null=True, blank=True)
    request_path = models.CharField(max_length=255, blank=True, default="")
    duration_ms = models.PositiveIntegerField(null=True, blank=True)
    sanitized_response = models.TextField(blank=True, default="")
    error_message = models.TextField(blank=True, default="")
    submitted_hours_summary = models.JSONField(
        null=True,
        blank=True,
        help_text=_("Non-sensitive summary of submitted/confirmed hours."),
    )

    class Meta:
        db_table = "aqms_submission_log"
        verbose_name = _("AQMS Submission Log")
        verbose_name_plural = _("AQMS Submission Logs")
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(
                fields=["connection", "-created_at"],
                name="aqms_sublog_conn_time_idx",
            ),
            models.Index(
                fields=["credential", "-created_at"],
                name="aqms_sublog_cred_time_idx",
            ),
            models.Index(
                fields=["outcome", "-created_at"],
                name="aqms_sublog_outcome_time_idx",
            ),
            models.Index(
                fields=["error_category", "-created_at"],
                name="aqms_sublog_errcat_time_idx",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"[{self.outcome}] AQMS #{self.aqms_id_snapshot} "
            f"({self.accepted_count}/{self.record_count}) @ {self.created_at:%Y-%m-%d %H:%M:%S}"
        )
