from datetime import timedelta
import json
import logging
import logging.config
from unittest.mock import Mock

from django.core import mail
from django.core.cache import cache
from django.utils import timezone
import pytest
import requests

from para_backend.apps.device.exceptions import (
    MunicipalityAPIError,
    MunicipalityClientError,
    MunicipalityConfigError,
)
from para_backend.apps.device.models import (
    MunicipalityAlertConfig,
    MunicipalityAlertState,
)
from para_backend.apps.device.municipality_monitoring import (
    MunicipalityAlertManager,
    MunicipalityFailureInfo,
    MunicipalityForwardResult,
)
from para_backend.apps.device.services import MunicipalityForwardingService
from para_backend.apps.device.tasks import forward_reading_to_municipality
from para_backend.logging_config import (
    MUNICIPALITY_ACCESS_LOGGER,
    MUNICIPALITY_ERROR_LOGGER,
    SafeRotatingFileHandler,
    build_logging_config,
    log_event,
)

SAPA_PAYLOAD = {
    "device_id": 136,
    "pm10": 30,
    "pm25": 15,
    "so2": 10,
    "no2": 20,
    "o3": 25,
    "co": 5,
    "temperature": 22,
    "humidity": 40,
    "created_datetime": "2026-12-20T10:00:00+03:30",
}


@pytest.fixture(autouse=True)
def _reset_cache_and_mail():
    cache.clear()
    mail.outbox.clear()
    yield
    cache.clear()
    mail.outbox.clear()


def _configure_municipality_settings(settings):
    settings.SHRZ_MUNICIPALITY_AUTH_TOKEN = "super-secret-token"
    settings.SHRZ_MUNICIPALITY_API_URL = "https://municipality.test/aqs/SAPA/"
    settings.SHRZ_MUNICIPALITY_API_BASE_URL = ""
    settings.SHRZ_MUNICIPALITY_API_TIMEOUT = 5
    settings.SHRZ_MUNICIPALITY_HTTP_METHOD = "POST"
    settings.SHRZ_MUNICIPALITY_VERIFY_SSL = True
    settings.SHRZ_MUNICIPALITY_EMAIL_ALERTS_ENABLED = True
    settings.SHRZ_MUNICIPALITY_ALERT_RECIPIENTS = ["ops@example.com"]
    settings.SHRZ_MUNICIPALITY_ALERT_ON_RECOVERY = True
    settings.SHRZ_MUNICIPALITY_ALERT_REMINDER_HOURS = 0
    settings.SHRZ_MUNICIPALITY_DB_FLUSH_INTERVAL_SECONDS = 0


def _close_logger_handlers(*logger_names):
    for name in logger_names:
        lg = logging.getLogger(name)
        for handler in list(lg.handlers):
            handler.flush()
            handler.close()
            lg.removeHandler(handler)


# ---------------------------------------------------------------------------
# 1. Container-separated logging, level routing, redaction, and rotation
# ---------------------------------------------------------------------------


def test_logging_separates_containers_levels_and_municipality_files(tmp_path):
    try:
        # Container 1: api_ingestion
        cfg_ing = build_logging_config(
            log_dir=str(tmp_path),
            service_name="api_ingestion",
            debug=False,
            log_to_file=True,
            log_to_console=False,
            include_municipality=True,
        )
        logging.config.dictConfig(cfg_ing)

        ing_logger = logging.getLogger("para_backend.apps.api_ingestion.views.base")
        ing_logger.info("ingestion info event")
        ing_logger.warning("ingestion warning event")
        ing_logger.error("ingestion error event with Api-Key secret123")

        muni_access = logging.getLogger(MUNICIPALITY_ACCESS_LOGGER)
        muni_error = logging.getLogger(MUNICIPALITY_ERROR_LOGGER)
        log_event(
            muni_access,
            logging.INFO,
            "OK",
            device="SAPA:136",
            status=200,
            latency_ms=85,
            authorization="Api-Key raw-secret",
        )
        log_event(
            muni_error,
            logging.ERROR,
            "delivery_failed_final",
            stage="connect",
            category="connect_timeout",
            device="SAPA:136",
            detail="Authorization Api-Key leaked123 timed out",
        )

        _close_logger_handlers(
            "para_backend",
            "para_backend.municipality",
            MUNICIPALITY_ACCESS_LOGGER,
            MUNICIPALITY_ERROR_LOGGER,
        )

        # Container 2: api_panel (must NOT create municipality handlers)
        cfg_panel = build_logging_config(
            log_dir=str(tmp_path),
            service_name="api_panel",
            debug=False,
            log_to_file=True,
            log_to_console=False,
            include_municipality=False,
        )
        assert "municipality_access_file" not in cfg_panel["handlers"]
        assert "municipality_error_file" not in cfg_panel["handlers"]
        logging.config.dictConfig(cfg_panel)
        logging.getLogger("para_backend.apps.api_panel").error("panel boom")
        _close_logger_handlers("para_backend")

        # Container 3: api_public
        cfg_public = build_logging_config(
            log_dir=str(tmp_path),
            service_name="api_public",
            debug=False,
            log_to_file=True,
            log_to_console=False,
            include_municipality=False,
        )
        logging.config.dictConfig(cfg_public)
        logging.getLogger("para_backend.apps.api_public").error("public boom")
        _close_logger_handlers("para_backend")

        # Verify exact level separation under api_ingestion/
        info_txt = (tmp_path / "api_ingestion" / "info.log").read_text(encoding="utf-8")
        warn_txt = (tmp_path / "api_ingestion" / "warning.log").read_text(encoding="utf-8")
        err_txt = (tmp_path / "api_ingestion" / "error.log").read_text(encoding="utf-8")

        assert "ingestion info event" in info_txt
        assert "ingestion warning event" not in info_txt
        assert "ingestion error event" not in info_txt

        assert "ingestion warning event" in warn_txt
        assert "ingestion info event" not in warn_txt
        assert "ingestion error event" not in warn_txt

        assert "ingestion error event" in err_txt
        assert "secret123" not in err_txt
        assert "Api-Key [REDACTED]" in err_txt
        assert "delivery_failed_final" not in err_txt  # isolated to municipality_shrz

        # Verify api_panel and api_public have their own subfolders
        assert "panel boom" in (tmp_path / "api_panel" / "error.log").read_text(encoding="utf-8")
        assert "public boom" in (tmp_path / "api_public" / "error.log").read_text(encoding="utf-8")
        assert not (tmp_path / "api_panel" / "info.log").exists()  # delay=True

        # Verify municipality_shrz/access.log and error.log + secret redaction
        access_txt = (tmp_path / "municipality_shrz" / "access.log").read_text(encoding="utf-8")
        muni_err_txt = (tmp_path / "municipality_shrz" / "error.log").read_text(encoding="utf-8")

        assert "OK" in access_txt
        assert "device=SAPA:136" in access_txt
        assert "status=200" in access_txt
        assert "raw-secret" not in access_txt
        assert "authorization=[REDACTED]" in access_txt

        assert "delivery_failed_final" in muni_err_txt
        assert "stage=connect" in muni_err_txt
        assert "category=connect_timeout" in muni_err_txt
        assert "leaked123" not in muni_err_txt
        assert "Api-Key [REDACTED]" in muni_err_txt
    finally:
        _close_logger_handlers(
            "para_backend",
            "para_backend.municipality",
            MUNICIPALITY_ACCESS_LOGGER,
            MUNICIPALITY_ERROR_LOGGER,
        )


def test_safe_rotating_file_handler_rotates_by_size_and_supports_json(tmp_path):
    log_file = tmp_path / "municipality_shrz" / "error.log"
    handler = SafeRotatingFileHandler(
        filename=str(log_file),
        maxBytes=300,
        backupCount=2,
        encoding="utf-8",
        delay=True,
    )
    cfg = build_logging_config(
        log_dir=str(tmp_path),
        service_name="worker_ingestion_api",
        log_format="json",
        max_bytes=300,
        backup_count=2,
        log_to_file=True,
        log_to_console=False,
    )
    from para_backend.logging_config import JsonFormatter

    handler.setFormatter(JsonFormatter(service_name="municipality_shrz"))
    test_logger = logging.getLogger("test.rotation.check")
    test_logger.propagate = False
    test_logger.setLevel(logging.INFO)
    test_logger.addHandler(handler)

    try:
        for i in range(10):
            log_event(
                test_logger,
                logging.ERROR,
                "delivery_failed_final",
                seq=i,
                detail="x" * 80,
                token="hidden-token",
            )
        handler.flush()
    finally:
        handler.close()
        test_logger.removeHandler(handler)

    assert cfg["handlers"]["municipality_error_file"]["maxBytes"] == 300
    assert log_file.exists()
    assert (tmp_path / "municipality_shrz" / "error.log.1").exists()
    assert (tmp_path / "municipality_shrz" / "error.log.2").exists()
    assert not (tmp_path / "municipality_shrz" / "error.log.3").exists()

    lines = [
        line for line in log_file.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    parsed = json.loads(lines[-1])
    assert parsed["service"] == "municipality_shrz"
    assert parsed["message"] == "delivery_failed_final"
    assert parsed["token"] == "[REDACTED]"


# ---------------------------------------------------------------------------
# 2. Comprehensive first-connection & sending error classification
# ---------------------------------------------------------------------------


def test_service_classifies_config_connection_and_sending_errors(mocker, settings):
    _configure_municipality_settings(settings)

    # Missing token -> config/missing_token
    settings.SHRZ_MUNICIPALITY_AUTH_TOKEN = ""
    with pytest.raises(MunicipalityConfigError) as exc_info:
        MunicipalityForwardingService.forward("SAPA", SAPA_PAYLOAD)
    assert exc_info.value.stage == "config"
    assert exc_info.value.category == "missing_token"

    # Empty URL -> config/invalid_url
    settings.SHRZ_MUNICIPALITY_AUTH_TOKEN = "secret"
    settings.SHRZ_MUNICIPALITY_API_URL = ""
    with pytest.raises(MunicipalityConfigError) as exc_info:
        MunicipalityForwardingService.forward("SAPA", SAPA_PAYLOAD)
    assert exc_info.value.stage == "config"
    assert exc_info.value.category == "invalid_url"

    settings.SHRZ_MUNICIPALITY_API_URL = "https://municipality.test/aqs/SAPA/"

    # Connect timeout (first connection)
    mocker.patch(
        "para_backend.apps.device.services.requests.Session.post",
        side_effect=requests.exceptions.ConnectTimeout("connect timed out"),
    )
    with pytest.raises(MunicipalityAPIError) as exc_info:
        MunicipalityForwardingService.forward("SAPA", SAPA_PAYLOAD)
    assert exc_info.value.stage == "connect"
    assert exc_info.value.category == "connect_timeout"
    assert exc_info.value.alert_immediately is False

    # SSL handshake error (first connection, immediate alert)
    mocker.patch(
        "para_backend.apps.device.services.requests.Session.post",
        side_effect=requests.exceptions.SSLError("certificate has expired"),
    )
    with pytest.raises(MunicipalityAPIError) as exc_info:
        MunicipalityForwardingService.forward("SAPA", SAPA_PAYLOAD)
    assert exc_info.value.stage == "connect"
    assert exc_info.value.category == "ssl_error"
    assert exc_info.value.alert_immediately is True

    # DNS failure (first connection)
    mocker.patch(
        "para_backend.apps.device.services.requests.Session.post",
        side_effect=requests.exceptions.ConnectionError(
            "Failed to resolve 'municipality.test' (NameResolutionError)"
        ),
    )
    with pytest.raises(MunicipalityAPIError) as exc_info:
        MunicipalityForwardingService.forward("SAPA", SAPA_PAYLOAD)
    assert exc_info.value.stage == "connect"
    assert exc_info.value.category == "dns_error"

    # Connection refused (first connection)
    mocker.patch(
        "para_backend.apps.device.services.requests.Session.post",
        side_effect=requests.exceptions.ConnectionError("Connection refused"),
    )
    with pytest.raises(MunicipalityAPIError) as exc_info:
        MunicipalityForwardingService.forward("SAPA", SAPA_PAYLOAD)
    assert exc_info.value.stage == "connect"
    assert exc_info.value.category == "connection_refused"

    # Read timeout (connected, sending/waiting for response)
    mocker.patch(
        "para_backend.apps.device.services.requests.Session.post",
        side_effect=requests.exceptions.ReadTimeout("read timed out"),
    )
    with pytest.raises(MunicipalityAPIError) as exc_info:
        MunicipalityForwardingService.forward("SAPA", SAPA_PAYLOAD)
    assert exc_info.value.stage == "send"
    assert exc_info.value.category == "read_timeout"

    # HTTP 429 rate limited -> retryable MunicipalityAPIError
    resp_429 = Mock(status_code=429, text="Too many requests")
    resp_429.raise_for_status.side_effect = requests.exceptions.HTTPError(
        "429 Too Many Requests", response=resp_429
    )
    mocker.patch("para_backend.apps.device.services.requests.Session.post", return_value=resp_429)
    with pytest.raises(MunicipalityAPIError) as exc_info:
        MunicipalityForwardingService.forward("SAPA", SAPA_PAYLOAD)
    assert exc_info.value.stage == "send"
    assert exc_info.value.category == "rate_limited"
    assert exc_info.value.status_code == 429
    assert exc_info.value.response_excerpt == "Too many requests"

    # HTTP 401 auth error -> MunicipalityClientError (subclass of HTTPError)
    resp_401 = Mock(status_code=401, text="Invalid API key")
    resp_401.raise_for_status.side_effect = requests.exceptions.HTTPError(
        "401 Unauthorized", response=resp_401
    )
    mocker.patch("para_backend.apps.device.services.requests.Session.post", return_value=resp_401)
    with pytest.raises(MunicipalityClientError) as exc_info:
        MunicipalityForwardingService.forward("SAPA", SAPA_PAYLOAD)
    assert isinstance(exc_info.value, requests.exceptions.HTTPError)
    assert exc_info.value.stage == "send"
    assert exc_info.value.category == "auth_error"
    assert exc_info.value.status_code == 401
    assert exc_info.value.response_excerpt == "Invalid API key"


# ---------------------------------------------------------------------------
# 3. Deduplicated alerting, admin toggle, multi-day suppression & recovery
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_deduplicated_email_alerts_across_repeated_errors_and_recovery(
    settings, django_assert_num_queries
):
    _configure_municipality_settings(settings)

    failure = MunicipalityFailureInfo(
        stage="connect",
        category="connect_timeout",
        message="HTTPSConnectionPool(host='municipality.test'): Connect timeout",
        retryable=True,
        alert_immediately=False,
        url="https://municipality.test/aqs/SAPA/",
        http_method="POST",
        latency_ms=5002,
    )

    # 1st occurrence opens outage and sends exactly 1 email
    MunicipalityAlertManager.record_failure(
        failure,
        device_type="SAPA",
        device_id=136,
        reading_dt="2026-12-20T10:00:00+03:30",
    )
    assert len(mail.outbox) == 1
    assert "[SHRZ Municipality][ERROR] connect/connect_timeout" in mail.outbox[0].subject
    assert mail.outbox[0].to == ["ops@example.com"]

    # Repeated failures over days (different devices, same outage) send 0 extra emails
    state = MunicipalityAlertState.objects.get(fingerprint="connect:connect_timeout")
    state.first_seen_at = timezone.now() - timedelta(days=3)
    state.last_notified_at = timezone.now() - timedelta(days=3)
    state.save(update_fields=["first_seen_at", "last_notified_at"])

    for dev_id in (136, 137, 138, 139):
        MunicipalityAlertManager.record_failure(
            failure,
            device_type="OSPM",
            device_id=dev_id,
            reading_dt="2026-12-23T10:00:00+03:30",
        )

    assert len(mail.outbox) == 1  # STILL only 1 email after 3 days & 5 total failures!
    state.refresh_from_db()
    assert state.status == MunicipalityAlertState.Status.OPEN
    assert state.occurrence_count == 5
    assert state.suppressed_count == 4
    assert state.email_sent_count == 1

    # A DIFFERENT error (401 auth_error) still alerts once!
    auth_failure = MunicipalityFailureInfo(
        stage="send",
        category="auth_error",
        message="401 Unauthorized",
        retryable=False,
        alert_immediately=True,
        status_code=401,
        url="https://municipality.test/aqs/SAPA/",
        http_method="POST",
    )
    MunicipalityAlertManager.record_failure(
        auth_failure,
        device_type="SAPA",
        device_id=136,
        reading_dt="2026-12-23T10:03:00+03:30",
    )
    assert len(mail.outbox) == 2
    assert "send/auth_error HTTP 401" in mail.outbox[1].subject

    # Recovery resolves both global open outages and sends recovery emails
    MunicipalityAlertManager.record_success(device_type="SAPA", device_id=136)
    state.refresh_from_db()
    assert state.status == MunicipalityAlertState.Status.RESOLVED
    assert state.resolved_at is not None
    assert len(mail.outbox) == 4
    assert any("[RECOVERED] connect/connect_timeout" in m.subject for m in mail.outbox)

    # Healthy fast-path executes 0 DB queries
    with django_assert_num_queries(0):
        MunicipalityAlertManager.record_success(device_type="SAPA", device_id=136)

    # New outage after recovery alerts once again
    MunicipalityAlertManager.record_failure(
        failure,
        device_type="SAPA",
        device_id=136,
        reading_dt="2026-12-24T10:00:00+03:30",
    )
    assert len(mail.outbox) == 5
    state.refresh_from_db()
    assert state.status == MunicipalityAlertState.Status.OPEN
    assert state.occurrence_count == 1
    assert state.suppressed_count == 0


@pytest.mark.django_db
def test_admin_config_toggle_controls_email_notifications_live(settings):
    _configure_municipality_settings(settings)
    cfg = MunicipalityAlertConfig.objects.create(
        email_notifications_enabled=False,
        notify_on_recovery=True,
        recipients="custom1@example.com, custom2@example.com",
        reminder_interval_hours=0,
    )

    failure = MunicipalityFailureInfo(
        stage="send",
        category="server_error",
        message="503 Service Unavailable",
        retryable=True,
        alert_immediately=False,
        status_code=503,
        url="https://municipality.test/aqs/SAPA/",
    )

    # Disabled in Admin -> DB state is still tracked, but 0 emails sent
    MunicipalityAlertManager.record_failure(
        failure,
        device_type="SAPA",
        device_id=136,
        reading_dt="2026-12-20T10:00:00+03:30",
    )
    assert len(mail.outbox) == 0
    state = MunicipalityAlertState.objects.get(fingerprint="send:server_error:503")
    assert state.status == MunicipalityAlertState.Status.OPEN
    assert state.last_notified_at is None

    # Recovery while never notified sends 0 recovery emails
    MunicipalityAlertManager.record_success(device_type="SAPA", device_id=136)
    assert len(mail.outbox) == 0

    # Operator checks "Email Notifications Enabled" in Admin -> cache clears immediately
    cfg.email_notifications_enabled = True
    cfg.save()

    MunicipalityAlertManager.record_failure(
        failure,
        device_type="SAPA",
        device_id=136,
        reading_dt="2026-12-20T10:15:00+03:30",
    )
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["custom1@example.com", "custom2@example.com"]

    # Env master switch overrides Admin checkbox
    settings.SHRZ_MUNICIPALITY_EMAIL_ALERTS_ENABLED = False
    MunicipalityAlertManager.record_success(device_type="SAPA", device_id=136)
    assert len(mail.outbox) == 1  # recovery email blocked by env master switch


@pytest.mark.django_db
def test_optional_reminder_interval_and_per_error_mute(settings):
    _configure_municipality_settings(settings)
    MunicipalityAlertConfig.objects.create(
        email_notifications_enabled=True,
        notify_on_recovery=True,
        reminder_interval_hours=24,
    )
    failure = MunicipalityFailureInfo(
        stage="connect",
        category="dns_error",
        message="DNS failed",
        retryable=True,
        alert_immediately=False,
    )

    MunicipalityAlertManager.record_failure(
        failure, device_type="SAPA", device_id=1, reading_dt="-"
    )
    assert len(mail.outbox) == 1

    # 12h later -> no reminder yet
    state = MunicipalityAlertState.objects.get(fingerprint="connect:dns_error")
    state.last_notified_at = timezone.now() - timedelta(hours=12)
    state.save(update_fields=["last_notified_at"])
    MunicipalityAlertManager.record_failure(
        failure, device_type="SAPA", device_id=1, reading_dt="-"
    )
    assert len(mail.outbox) == 1

    # 25h later -> 1 reminder sent
    state.last_notified_at = timezone.now() - timedelta(hours=25)
    state.save(update_fields=["last_notified_at"])
    MunicipalityAlertManager.record_failure(
        failure, device_type="SAPA", device_id=1, reading_dt="-"
    )
    assert len(mail.outbox) == 2
    assert "[STILL DOWN]" in mail.outbox[1].subject

    # Muting this specific error in Admin stops further reminders
    state.refresh_from_db()
    state.mute_email = True
    state.last_notified_at = timezone.now() - timedelta(hours=30)
    state.save(update_fields=["mute_email", "last_notified_at"])
    MunicipalityAlertManager.record_failure(
        failure, device_type="SAPA", device_id=1, reading_dt="-"
    )
    assert len(mail.outbox) == 2


@pytest.mark.django_db
def test_task_alerts_on_final_retry_exhaustion_and_immediate_ssl_error(mocker, settings):
    _configure_municipality_settings(settings)

    # 1) Normal retryable 503 on attempt 1 -> schedules retry, 0 emails
    mocker.patch(
        "para_backend.apps.device.tasks.MunicipalityForwardingService.forward",
        side_effect=MunicipalityAPIError(
            "503 Service Unavailable",
            status_code=503,
            stage="send",
            category="server_error",
        ),
    )
    retry_mock = mocker.patch.object(
        forward_reading_to_municipality,
        "retry",
        side_effect=RuntimeError("retry-scheduled"),
    )
    with pytest.raises(RuntimeError, match="retry-scheduled"):
        forward_reading_to_municipality.run("SAPA", SAPA_PAYLOAD)
    retry_mock.assert_called_once()
    assert len(mail.outbox) == 0

    # 2) Same 503 on final exhausted attempt -> raises without retry and sends 1 email
    retry_mock.reset_mock()
    forward_reading_to_municipality.push_request(retries=forward_reading_to_municipality.max_retries)
    try:
        with pytest.raises(MunicipalityAPIError):
            forward_reading_to_municipality.run("SAPA", SAPA_PAYLOAD)
    finally:
        forward_reading_to_municipality.pop_request()
    retry_mock.assert_not_called()
    assert len(mail.outbox) == 1
    assert "send/server_error HTTP 503" in mail.outbox[0].subject

    # 3) SSL error alerts immediately even on attempt 1, and doesn't duplicate on retries
    mocker.patch(
        "para_backend.apps.device.tasks.MunicipalityForwardingService.forward",
        side_effect=MunicipalityAPIError(
            "SSL cert expired",
            stage="connect",
            category="ssl_error",
            alert_immediately=True,
        ),
    )
    for _ in range(3):
        with pytest.raises(RuntimeError, match="retry-scheduled"):
            forward_reading_to_municipality.run("SAPA", SAPA_PAYLOAD)
    assert len(mail.outbox) == 2
    assert "connect/ssl_error" in mail.outbox[1].subject

    # 4) Successful forward clears open outages and sends recovery emails
    mocker.patch(
        "para_backend.apps.device.tasks.MunicipalityForwardingService.forward",
        return_value=MunicipalityForwardResult(
            url="https://municipality.test/aqs/SAPA/",
            http_method="POST",
            status_code=200,
            latency_ms=42,
        ),
    )
    forward_reading_to_municipality.run("SAPA", SAPA_PAYLOAD)
    assert not MunicipalityAlertState.objects.filter(
        status=MunicipalityAlertState.Status.OPEN
    ).exists()


@pytest.mark.django_db
def test_smtp_failure_never_crashes_alert_manager(mocker, settings):
    _configure_municipality_settings(settings)
    mocker.patch(
        "para_backend.apps.device.municipality_monitoring.send_mail",
        side_effect=OSError("SMTP server unreachable"),
    )
    failure = MunicipalityFailureInfo(
        stage="connect",
        category="connection_refused",
        message="Connection refused",
        retryable=True,
        alert_immediately=False,
    )
    # Must not raise even when SMTP fails
    MunicipalityAlertManager.record_failure(
        failure, device_type="SAPA", device_id=136, reading_dt="-"
    )
    state = MunicipalityAlertState.objects.get(fingerprint="connect:connection_refused")
    assert state.status == MunicipalityAlertState.Status.OPEN
    assert state.email_sent_count == 0
    assert state.last_notified_at is None


@pytest.mark.django_db
def test_alert_manager_proceeds_when_redis_returns_none_and_caches_empty_config(
    mocker, settings, django_assert_num_queries
):
    _configure_municipality_settings(settings)

    # First config lookup with empty DB table populates negative cache; second hits 0 DB queries
    MunicipalityAlertManager.get_effective_config()
    with django_assert_num_queries(0):
        cfg = MunicipalityAlertManager.get_effective_config()
    assert cfg.email_enabled is True

    # Simulate django-redis IGNORE_EXCEPTIONS=True returning None on cache.add during Redis outage
    mocker.patch(
        "para_backend.apps.device.municipality_monitoring.cache.add", return_value=None
    )
    failure = MunicipalityFailureInfo(
        stage="connect",
        category="connect_timeout",
        message="timeout while redis down",
        retryable=True,
        alert_immediately=False,
    )
    MunicipalityAlertManager.record_failure(
        failure, device_type="SAPA", device_id=136, reading_dt="-"
    )
    assert MunicipalityAlertState.objects.filter(
        fingerprint="connect:connect_timeout",
        status=MunicipalityAlertState.Status.OPEN,
    ).exists()
    assert len(mail.outbox) == 1
