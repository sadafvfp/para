from django.core.cache import cache
from django.db import models
from django.utils.translation import gettext_lazy as _

MUNICIPALITY_ALERT_CONFIG_CACHE_KEY = "muni_alert:config"
MUNICIPALITY_ALERT_OPEN_CACHE_KEY = "muni_alert:has_open"


class MunicipalityAlertConfig(models.Model):
    """
    Singleton configuration editable from Django Admin so operators can enable
    or disable municipality alert emails at runtime without restarting containers.
    """

    singleton_key = models.PositiveSmallIntegerField(
        default=1,
        unique=True,
        editable=False,
    )
    email_notifications_enabled = models.BooleanField(
        _("Email Notifications Enabled"),
        default=True,
        help_text=_(
            "Check to receive email alerts for Shiraz municipality forwarding "
            "errors. Unchecking pauses emails while all logs still write to disk."
        ),
    )
    notify_on_recovery = models.BooleanField(
        _("Notify on Recovery"),
        default=True,
        help_text=_(
            "Send one recovery email when forwarding succeeds again after an open outage."
        ),
    )
    recipients = models.TextField(
        _("Alert Email Recipients"),
        blank=True,
        default="",
        help_text=_(
            "Comma- or newline-separated recipient emails. Leave empty to fall back "
            "to SHRZ_MUNICIPALITY_ALERT_RECIPIENTS / ADMINS."
        ),
    )
    reminder_interval_hours = models.PositiveIntegerField(
        _("Reminder Interval (Hours)"),
        default=0,
        help_text=_(
            "0 = send only once per outage (no repeats while the error continues). "
            "Set e.g. 24 to receive at most one reminder every 24 hours."
        ),
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "device_municipality_alert_config"
        verbose_name = _("Municipality Alert Configuration")
        verbose_name_plural = _("Municipality Alert Configuration")

    def __str__(self):
        state = "Enabled" if self.email_notifications_enabled else "Disabled"
        return f"Municipality Alert Emails ({state})"

    def get_recipient_list(self) -> list[str]:
        if not self.recipients:
            return []
        raw = self.recipients.replace("\n", ",").replace(";", ",")
        seen = set()
        result = []
        for item in raw.split(","):
            email = item.strip()
            if email and email not in seen:
                seen.add(email)
                result.append(email)
        return result

    def save(self, *args, **kwargs):
        self.singleton_key = 1
        super().save(*args, **kwargs)
        try:
            cache.delete(MUNICIPALITY_ALERT_CONFIG_CACHE_KEY)
        except Exception:
            pass


class MunicipalityAlertState(models.Model):
    """
    Deduplicated outage/error state per normalized error fingerprint.
    Survives Redis restarts and gives operators live outage visibility in Django Admin.
    """

    class Status(models.TextChoices):
        OPEN = "open", _("Open")
        RESOLVED = "resolved", _("Resolved")

    fingerprint = models.CharField(
        _("Error Fingerprint"),
        max_length=255,
        unique=True,
    )
    status = models.CharField(
        _("Status"),
        max_length=16,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )
    stage = models.CharField(_("Stage"), max_length=32, db_index=True)
    category = models.CharField(_("Category"), max_length=64, db_index=True)
    status_code = models.PositiveSmallIntegerField(
        _("HTTP Status"),
        null=True,
        blank=True,
    )
    scope_device_type = models.CharField(
        _("Scope Device Type"),
        max_length=32,
        blank=True,
        default="",
        db_index=True,
        help_text=_("Blank for global upstream outages; set for device-type-specific errors."),
    )
    device_type = models.CharField(
        _("Last Device Type"),
        max_length=32,
        blank=True,
        default="",
    )
    last_device_id = models.PositiveIntegerField(
        _("Last Device ID"),
        null=True,
        blank=True,
    )
    endpoint_url = models.CharField(
        _("Endpoint URL"),
        max_length=512,
        blank=True,
        default="",
    )
    first_seen_at = models.DateTimeField(_("First Seen At"))
    last_seen_at = models.DateTimeField(_("Last Seen At"), db_index=True)
    last_notified_at = models.DateTimeField(
        _("Last Notified At"),
        null=True,
        blank=True,
    )
    resolved_at = models.DateTimeField(
        _("Resolved At"),
        null=True,
        blank=True,
    )
    occurrence_count = models.PositiveIntegerField(_("Occurrences"), default=1)
    suppressed_count = models.PositiveIntegerField(_("Suppressed Repeats"), default=0)
    email_sent_count = models.PositiveIntegerField(_("Emails Sent"), default=0)
    mute_email = models.BooleanField(
        _("Mute Email for This Error"),
        default=False,
        help_text=_("Suppress future alert/reminder emails for this specific error fingerprint."),
    )
    last_error_message = models.TextField(
        _("Last Error Message"),
        blank=True,
        default="",
    )
    last_response_excerpt = models.TextField(
        _("Last Response Excerpt"),
        blank=True,
        default="",
    )

    class Meta:
        db_table = "device_municipality_alert_state"
        verbose_name = _("Municipality Alert State")
        verbose_name_plural = _("Municipality Alert States")
        ordering = ("-last_seen_at",)
        indexes = [
            models.Index(
                fields=["status", "scope_device_type"],
                name="muni_alert_status_scope_idx",
            ),
        ]

    def __str__(self):
        return f"[{self.status.upper()}] {self.fingerprint} ({self.occurrence_count}x)"
