"""
Edge-case, isolation, Celery task, Admin security, key-rotation CLI, and DB
constraint tests for the AQMS app.
"""

import base64
from datetime import timedelta
from io import StringIO
from unittest.mock import Mock

from cryptography.fernet import Fernet
from django.apps import apps
from django.core.cache import cache
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.utils import timezone
import pytest

from para_backend.apps.aqms.crypto import AQMSTransportCrypto, CredentialVault
from para_backend.apps.aqms.models import (
    AQMSCredential,
    AQMSDeviceConnection,
    AQMSPendingHour,
    ConnectionHealth,
    CredentialAuthStatus,
    EnqueueReason,
    PendingHourStatus,
)
from para_backend.apps.aqms.services import (
    AQMSCredentialAssignmentService,
    AQMSRecoveryService,
    AQMSSubmissionService,
)
from para_backend.apps.aqms.services.outbound.aggregation_service import (
    format_aqms_date_label,
    normalize_hour_bucket,
)
from para_backend.apps.aqms.tasks import (
    discover_and_dispatch_aqms_submissions,
    recheck_aqms_credentials,
    sweep_aqms_recovery_queue,
)
from para_backend.apps.device.models import Device, DeviceStatus, DeviceType


@pytest.fixture(autouse=True)
def _aqms_edges_env(settings):
    cache.clear()
    settings.AQMS_ENCRYPTION_KEY = Fernet.generate_key().decode("ascii")
    settings.AQMS_ENCRYPTION_KEY_FALLBACKS = []
    settings.AQMS_LOGIN_URL = "https://aqms.test/Service/v1/login/"
    settings.AQMS_INSERT_URL = "https://aqms.test/Service/api/v2/GasHourly/Insert"
    yield
    cache.clear()


def _make_credential(label: str, username: str) -> tuple[AQMSCredential, bytes, bytes]:
    key = b"0123456789abcdef0123456789abcdef"
    iv = b"abcdef0123456789"
    cred = AQMSCredential(
        label=label,
        username=username,
        expiration_date=timezone.localdate() + timedelta(days=45),
    )
    cred.set_password("pw_secret_987")
    cred.set_aes_key(base64.b64encode(key).decode("ascii"))
    cred.set_aes_iv(base64.b64encode(iv).decode("ascii"))
    cred.save()
    return cred, key, iv


def _make_device(device_id: int, station_name: str) -> Device:
    return Device.objects.create(
        device_type=DeviceType.SAPA,
        device_id=device_id,
        status=DeviceStatus.PRODUCTION,
        province="Tehran",
        city="Tehran",
        station_name=station_name,
    )


def _mock_login_ok(token: str = "tok_edge_1") -> Mock:
    resp = Mock(status_code=200, text='{"access_token":"..."}', headers={})
    resp.json.return_value = {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": 1800,
    }
    return resp


def _mock_insert_ok(confirmed_dates: list[str], key: bytes, iv: bytes) -> Mock:
    enc = AQMSTransportCrypto.encrypt_json(confirmed_dates, key, iv)
    resp = Mock(status_code=200, text='{"data":"..."}', headers={})
    resp.json.return_value = {"data": enc}
    return resp


@pytest.mark.django_db
def test_beat_downtime_gap_discovery_and_task_dispatch(mocker):
    cred, _, _ = _make_credential("Gap Cred", "gap_user")
    dev = _make_device(501, "Gap Station")
    conn = AQMSCredentialAssignmentService.create_connection(
        device=dev,
        credential=cred,
        aqms_id=9501,
        aqms_name="AQMS 9501",
    )

    latest_closed = AQMSRecoveryService.latest_closed_hour()
    # Simulate Beat being offline for 4 hours
    conn.last_discovered_hour = latest_closed - timedelta(hours=4)
    conn.save(update_fields=["last_discovered_hour"])

    delay_mock = mocker.patch(
        "para_backend.apps.aqms.tasks.process_device_aqms_queue.delay"
    )
    summary = discover_and_dispatch_aqms_submissions.run()

    assert summary["outbound_enabled"] is True
    assert summary["hours_enqueued"] == 4
    assert conn.pk in summary["connection_ids_to_dispatch"]
    delay_mock.assert_called_once_with(conn.pk)

    pending = list(
        AQMSPendingHour.objects.filter(connection=conn).order_by("measurement_hour")
    )
    assert len(pending) == 4
    assert all(p.source_reason == EnqueueReason.GAP_RECOVERY for p in pending)

    conn.refresh_from_db()
    assert normalize_hour_bucket(conn.last_discovered_hour) == latest_closed


@pytest.mark.django_db
def test_sibling_device_and_other_credential_isolation(mocker):
    """
    1. A bad-station 400 failure on Device 1 MUST NOT block sibling Device 2
       sharing Credential A.
    2. Credential A expiring MUST NOT block unrelated Credential B.
    """
    cred_a, key_a, iv_a = _make_credential("Cred A", "user_a")
    cred_b, key_b, iv_b = _make_credential("Cred B", "user_b")

    dev1 = _make_device(511, "Bad Station")
    dev2 = _make_device(512, "Good Sibling Station")
    dev3 = _make_device(513, "Independent Cred B Station")

    conn1 = AQMSCredentialAssignmentService.create_connection(
        device=dev1, credential=cred_a, aqms_id=9511, aqms_name="Bad 9511"
    )
    conn2 = AQMSCredentialAssignmentService.create_connection(
        device=dev2, credential=cred_a, aqms_id=9512, aqms_name="Good 9512"
    )
    conn3 = AQMSCredentialAssignmentService.create_connection(
        device=dev3, credential=cred_b, aqms_id=9513, aqms_name="Cred B 9513"
    )

    hour = normalize_hour_bucket(timezone.now()) - timedelta(hours=2)
    label = format_aqms_date_label(hour)
    for c in (conn1, conn2, conn3):
        AQMSRecoveryService.enqueue_hours(c, [hour])

    mocker.patch(
        "para_backend.apps.aqms.services.outbound.aggregation_service."
        "AQMSAggregationService._fetch_internal_hourly_rows",
        return_value={hour: {"pm10": 50.0, "pm25": 20.0}},
    )

    bad_400 = Mock(status_code=400, text="Invalid StationId", headers={})
    bad_400.json.side_effect = ValueError()

    def post_router(self_session, url, data=None, headers=None, **kwargs):
        if "login" in url:
            if data and data.get("username") == "user_a":
                return _mock_login_ok("tok_a")
            return _mock_login_ok("tok_b")
        if data and data.get("StationId") == 9511:
            return bad_400
        if data and data.get("StationId") == 9512:
            return _mock_insert_ok([label], key_a, iv_a)
        return _mock_insert_ok([label], key_b, iv_b)

    mocker.patch("requests.Session.post", new=post_router)

    r1 = AQMSSubmissionService.process_connection_queue(conn1.pk)
    r2 = AQMSSubmissionService.process_connection_queue(conn2.pk)
    r3 = AQMSSubmissionService.process_connection_queue(conn3.pk)

    assert r1["status"] == "failed"
    assert r2["hours_confirmed"] == 1
    assert r3["hours_confirmed"] == 1

    conn1.refresh_from_db()
    conn2.refresh_from_db()
    conn3.refresh_from_db()
    assert conn1.connection_health == ConnectionHealth.ERROR
    assert conn2.connection_health == ConnectionHealth.HEALTHY
    assert conn3.connection_health == ConnectionHealth.HEALTHY
    assert AQMSPendingHour.objects.get(connection=conn1).status == PendingHourStatus.FAILED_PERMANENT
    assert AQMSPendingHour.objects.filter(connection=conn2).count() == 0
    assert AQMSPendingHour.objects.filter(connection=conn3).count() == 0

    # Now mark Cred A expired and verify Cred B still processes cleanly
    cred_a.auth_status = CredentialAuthStatus.EXPIRED
    cred_a.save(update_fields=["auth_status"])
    hour2 = hour + timedelta(hours=1)
    label2 = format_aqms_date_label(hour2)
    AQMSRecoveryService.enqueue_hours(conn2, [hour2])
    AQMSRecoveryService.enqueue_hours(conn3, [hour2])

    mocker.patch(
        "para_backend.apps.aqms.services.outbound.aggregation_service."
        "AQMSAggregationService._fetch_internal_hourly_rows",
        return_value={hour2: {"pm10": 42.0, "pm25": 17.0}},
    )

    def post_router_2(self_session, url, data=None, json=None, headers=None, **kwargs):
        if "login" in url:
            return _mock_login_ok("tok_b2")
        return _mock_insert_ok([label2], key_b, iv_b)

    mocker.patch("requests.Session.post", new=post_router_2)

    r2_blocked = AQMSSubmissionService.process_connection_queue(conn2.pk)
    r3_ok = AQMSSubmissionService.process_connection_queue(conn3.pk)
    assert r2_blocked["status"] == "auth_blocked"
    assert r3_ok["hours_confirmed"] == 1


@pytest.mark.django_db
def test_periodic_credential_recheck_recovers_and_dispatches(mocker):
    cred, _, _ = _make_credential("Recheck Cred", "recheck_user")
    cred.auth_status = CredentialAuthStatus.EXPIRED
    cred.next_auth_recheck_at = timezone.now() - timedelta(minutes=5)
    cred.save(update_fields=["auth_status", "next_auth_recheck_at"])

    dev = _make_device(521, "Recheck St")
    conn = AQMSCredentialAssignmentService.create_connection(
        device=dev, credential=cred, aqms_id=9521, aqms_name="AQMS 9521"
    )
    hour = normalize_hour_bucket(timezone.now()) - timedelta(hours=2)
    AQMSPendingHour.objects.create(
        connection=conn,
        measurement_hour=hour,
        status=PendingHourStatus.PAUSED_AUTH,
    )

    mocker.patch("requests.Session.post", return_value=_mock_login_ok("tok_recovered"))
    delay_mock = mocker.patch(
        "para_backend.apps.aqms.tasks.process_device_aqms_queue.delay"
    )

    summary = recheck_aqms_credentials.run()

    assert summary["checked"] == 1
    assert summary["recovered_credentials"] == 1
    assert summary["connection_ids_to_dispatch"] == [conn.pk]
    delay_mock.assert_called_once_with(conn.pk)

    cred.refresh_from_db()
    assert cred.auth_status == CredentialAuthStatus.VALID
    assert (
        AQMSPendingHour.objects.get(connection=conn, measurement_hour=hour).status
        == PendingHourStatus.PENDING
    )


@pytest.mark.django_db
def test_single_flight_device_lock_and_recovery_sweep_task(mocker):
    cred, _, _ = _make_credential("Lock Cred", "lock_user")
    dev = _make_device(531, "Lock St")
    conn = AQMSCredentialAssignmentService.create_connection(
        device=dev, credential=cred, aqms_id=9531, aqms_name="AQMS 9531"
    )
    hour = normalize_hour_bucket(timezone.now()) - timedelta(hours=2)
    AQMSPendingHour.objects.create(
        connection=conn,
        measurement_hour=hour,
        status=PendingHourStatus.IN_FLIGHT,
        locked_at=timezone.now() - timedelta(minutes=30),
    )

    # Simulate another worker holding the per-device lock
    lock_key = AQMSSubmissionService._device_lock_key(conn.pk)
    cache.set(lock_key, "other-worker-token", timeout=120)
    res_locked = AQMSSubmissionService.process_connection_queue(conn.pk)
    assert res_locked["status"] == "locked"
    cache.delete(lock_key)

    delay_mock = mocker.patch(
        "para_backend.apps.aqms.tasks.process_device_aqms_queue.delay"
    )
    sweep_summary = sweep_aqms_recovery_queue.run()
    assert sweep_summary["reclaimed_in_flight"] == 1
    assert sweep_summary["dispatched_connections"] == 1
    delay_mock.assert_called_once_with(conn.pk)


@pytest.mark.django_db
def test_rotate_key_management_command(settings):
    old_key = Fernet.generate_key().decode("ascii")
    new_key = Fernet.generate_key().decode("ascii")
    settings.AQMS_ENCRYPTION_KEY = old_key
    settings.AQMS_ENCRYPTION_KEY_FALLBACKS = []

    cred, raw_key, raw_iv = _make_credential("Rotate Cred", "rotate_user")

    # Rotate encryption key via management command
    settings.AQMS_ENCRYPTION_KEY = new_key
    settings.AQMS_ENCRYPTION_KEY_FALLBACKS = [old_key]

    out = StringIO()
    call_command("aqms_rotate_key", "--key-version", "2", stdout=out)
    assert "rotated encryption keys for 1" in out.getvalue().lower()

    # Now remove old fallback key and verify secrets still decrypt cleanly
    settings.AQMS_ENCRYPTION_KEY_FALLBACKS = []
    cred.refresh_from_db()
    assert cred.encryption_key_version == 2
    secrets = CredentialVault.decrypt_credential(cred)
    assert secrets.password == "pw_secret_987"
    assert secrets.aes_key_bytes == raw_key
    assert secrets.aes_iv_bytes == raw_iv


@pytest.mark.django_db
def test_admin_form_never_exposes_secrets():
    if not apps.is_installed("django.contrib.admin"):
        pytest.skip("django.contrib.admin is only installed under panel settings.")

    from para_backend.apps.aqms.admin import AQMSCredentialAdminForm

    cred, raw_key, raw_iv = _make_credential("Admin Cred", "admin_user")

    # Admin form MUST NOT render stored plaintext or ciphertext into inputs
    form = AQMSCredentialAdminForm(instance=cred)
    html = form.as_p()
    assert "pw_secret_987" not in html
    assert cred.password_encrypted not in html
    assert base64.b64encode(raw_key).decode("ascii") not in html
    assert base64.b64encode(raw_iv).decode("ascii") not in html


@pytest.mark.django_db
def test_0805_discovery_selects_0700_bucket_and_sends_0800_date_label(mocker):
    """
    At 08:05 Asia/Tehran:
    - TimescaleDB hourly CAGG holds the completed [07:00, 08:00) bucket under hour=07:00.
    - Discovery MUST enqueue measurement_hour=07:00 (not 08:00).
    - Submission MUST query hour=07:00 and send "Date": "YYYY-MM-DD 08:00:00" to AQMS.
    """
    cred, key, iv = _make_credential("0805 Cred", "user_0805")
    dev = _make_device(555, "Station 0805")
    conn = AQMSCredentialAssignmentService.create_connection(
        device=dev, credential=cred, aqms_id=9555, aqms_name="AQMS 9555"
    )

    tz = timezone.get_current_timezone()
    at_0805 = timezone.datetime(2026, 12, 27, 8, 5, 0, tzinfo=tz)
    bucket_0700 = timezone.datetime(2026, 12, 27, 7, 0, 0, tzinfo=tz)

    summary = AQMSRecoveryService.discover_hourly_work(now=at_0805)
    assert summary["hours_enqueued"] == 1

    ph = AQMSPendingHour.objects.get(connection=conn)
    assert normalize_hour_bucket(ph.measurement_hour) == bucket_0700

    fetch_mock = mocker.patch(
        "para_backend.apps.aqms.services.outbound.aggregation_service."
        "AQMSAggregationService._fetch_internal_hourly_rows",
        return_value={bucket_0700: {"pm10": 48.5, "pm25": 19.2}},
    )

    sent_payloads = []

    def post_router(self_session, url, data=None, headers=None, **kwargs):
        if "login" in url:
            return _mock_login_ok("tok_0805")
        decrypted = AQMSTransportCrypto.decrypt_json(data["Data"], key, iv)
        sent_payloads.extend(decrypted)
        return _mock_insert_ok(["2026-12-27 08:00:00"], key, iv)

    mocker.patch("requests.Session.post", new=post_router)

    res = AQMSSubmissionService.process_connection_queue(conn.pk)
    assert res["hours_confirmed"] == 1
    assert fetch_mock.call_args[0][1] == [bucket_0700]
    assert len(sent_payloads) == 1
    assert sent_payloads[0]["Date"] == "2026-12-27 08:00:00"
    assert AQMSPendingHour.objects.filter(connection=conn).count() == 0


@pytest.mark.django_db
def test_db_enforces_single_connection_per_device():
    cred1, _, _ = _make_credential("Unique Cred 1", "uniq_1")
    cred2, _, _ = _make_credential("Unique Cred 2", "uniq_2")
    dev = _make_device(541, "Single Connection St")

    AQMSCredentialAssignmentService.create_connection(
        device=dev, credential=cred1, aqms_id=9541, aqms_name="AQMS 9541"
    )
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            AQMSDeviceConnection.objects.create(
                device=dev,
                credential=cred2,
                aqms_id=9542,
                aqms_name="Duplicate Device Conn",
            )
