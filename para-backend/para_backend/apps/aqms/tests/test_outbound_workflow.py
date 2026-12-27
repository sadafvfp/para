import base64
from datetime import datetime, timedelta
from unittest.mock import Mock

from cryptography.fernet import Fernet
from django.core.cache import cache
from django.utils import timezone
import pytest
import requests

from para_backend.apps.aqms.crypto import AQMSTransportCrypto
from para_backend.apps.aqms.models import (
    AQMSAuthLog,
    AQMSConfig,
    AQMSCredential,
    AQMSCredentialAssignmentHistory,
    AQMSDeviceConnection,
    AQMSPendingHour,
    AQMSScrapeLog,
    AQMSSubmissionLog,
    AuthOutcome,
    ConnectionDataSource,
    ConnectionHealth,
    CredentialAuthStatus,
    EnqueueReason,
    ErrorCategory,
    FailureStage,
    PendingHourStatus,
    SubmissionOutcome,
)
from para_backend.apps.aqms.services import (
    AQMSAggregationService,
    AQMSAuthService,
    AQMSCredentialAssignmentService,
    AQMSLogRetentionService,
    AQMSRecoveryService,
    AQMSSubmissionService,
)
from para_backend.apps.aqms.services.outbound.aggregation_service import (
    format_aqms_date_label,
    normalize_hour_bucket,
)
from para_backend.apps.device.models import Device, DeviceStatus, DeviceType


@pytest.fixture(autouse=True)
def _aqms_test_env(settings):
    cache.clear()
    settings.AQMS_ENCRYPTION_KEY = Fernet.generate_key().decode("ascii")
    settings.AQMS_ENCRYPTION_KEY_FALLBACKS = []
    settings.AQMS_LOGIN_URL = "https://aqms.test/Service/v1/login/"
    settings.AQMS_INSERT_URL = "https://aqms.test/Service/api/v2/GasHourly/Insert"
    settings.SHIRAZ_SARV_BASE_URL = "https://sarv.test/sarv"
    settings.SHIRAZ_SARV_API_TOKEN = "sarv-test-token"
    yield
    cache.clear()


def _make_credential(
    *,
    label: str,
    username: str,
    password: str = "secret_pw",
    key_bytes: bytes = b"0123456789abcdef0123456789abcdef",
    iv_bytes: bytes = b"abcdef0123456789",
    expiration_date=None,
) -> tuple[AQMSCredential, bytes, bytes]:
    cred = AQMSCredential(
        label=label,
        username=username,
        expiration_date=expiration_date or (timezone.localdate() + timedelta(days=60)),
    )
    cred.set_password(password)
    cred.set_aes_key(base64.b64encode(key_bytes).decode("ascii"))
    cred.set_aes_iv(base64.b64encode(iv_bytes).decode("ascii"))
    cred.save()
    return cred, key_bytes, iv_bytes


def _make_device(
    *,
    device_type: str = DeviceType.SAPA,
    device_id: int = 101,
    station_name: str = "Test Station",
) -> Device:
    return Device.objects.create(
        device_type=device_type,
        device_id=device_id,
        status=DeviceStatus.PRODUCTION,
        province="Tehran",
        city="Tehran",
        station_name=station_name,
    )


def _mock_login_ok(token: str = "tok_live_123", expires_in: int = 1800) -> Mock:
    resp = Mock(status_code=200, text='{"access_token":"..."}', headers={})
    resp.json.return_value = {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
    }
    return resp


def _mock_insert_ok(confirmed_dates: list[str], key: bytes, iv: bytes) -> Mock:
    enc = AQMSTransportCrypto.encrypt_json(confirmed_dates, key, iv)
    resp = Mock(status_code=200, text='{"data":"..."}', headers={})
    resp.json.return_value = {"data": enc}
    return resp


@pytest.mark.django_db
def test_normal_submission_token_reuse_and_extensible_gases(mocker):
    cred, key, iv = _make_credential(label="Cred A", username="fanpaya_a")
    dev1 = _make_device(device_type=DeviceType.SAPA, device_id=101, station_name="St 101")
    dev2 = _make_device(device_type=DeviceType.OSPM, device_id=102, station_name="St 102")

    conn1 = AQMSCredentialAssignmentService.create_connection(
        device=dev1,
        credential=cred,
        aqms_id=501,
        aqms_name="AQMS 501",
        enabled_pollutants=["PM10", "PM2_5", "SO2", "NO2", "O3", "CO"],
    )
    conn2 = AQMSCredentialAssignmentService.create_connection(
        device=dev2,
        credential=cred,
        aqms_id=502,
        aqms_name="AQMS 502",
        enabled_pollutants=["PM10", "PM2_5"],
    )

    hour1 = normalize_hour_bucket(timezone.now()) - timedelta(hours=2)
    date_str = format_aqms_date_label(hour1)
    AQMSRecoveryService.enqueue_hours(conn1, [hour1])
    AQMSRecoveryService.enqueue_hours(conn2, [hour1])

    mocker.patch.object(
        AQMSAggregationService,
        "_fetch_internal_hourly_rows",
        side_effect=[
            {
                hour1: {
                    "pm10": 45.678,
                    "pm25": 19.123,
                    "so2": 12.3,
                    "no2": 31.0,
                    "o3": None,
                    "co": 500.0,
                }
            },
            {hour1: {"pm10": 30.0, "pm25": 11.5}},
        ],
    )

    captured_posts: list[tuple[str, dict, dict]] = []

    def fake_post(self_session, url, data=None, headers=None, **kwargs):
        captured_posts.append((url, dict(data or {}), dict(headers or {})))
        if "login" in url:
            return _mock_login_ok(token="shared_bearer_token", expires_in=1800)
        return _mock_insert_ok([date_str], key, iv)

    mocker.patch("requests.Session.post", new=fake_post)

    res1 = AQMSSubmissionService.process_connection_queue(conn1.pk)
    res2 = AQMSSubmissionService.process_connection_queue(conn2.pk)

    assert res1["hours_confirmed"] == 1
    assert res2["hours_confirmed"] == 1

    # Exactly ONE login call shared across both sibling devices + 2 insert calls!
    login_calls = [c for c in captured_posts if "login" in c[0]]
    insert_calls = [c for c in captured_posts if "Insert" in c[0]]
    assert len(login_calls) == 1
    assert login_calls[0][1]["grant_type"] == "password"
    assert len(insert_calls) == 2

    # Verify encrypted payload for conn1 included gaseous pollutants & exact schema
    sent_payload_1 = AQMSTransportCrypto.decrypt_json(insert_calls[0][1]["Data"], key, iv)
    assert sent_payload_1 == [
        {
            "PM10": 45.68,
            "PM10_Percent": 100,
            "PM2_5": 19.12,
            "PM2_5_Percent": 100,
            "SO2": 12.3,
            "SO2_Percent": 100,
            "NO2": 31.0,
            "NO2_Percent": 100,
            "O3": None,
            "O3_Percent": 0,
            "CO": 500.0,
            "CO_Percent": 100,
            "Date": date_str,
        }
    ]

    # Pending queue cleared, connection watermarks updated, secrets never in logs
    assert AQMSPendingHour.objects.count() == 0
    conn1.refresh_from_db()
    assert conn1.first_data_sent is not None
    assert conn1.last_data_sent is not None
    assert conn1.last_submitted_hour == hour1
    assert conn1.connection_health == ConnectionHealth.HEALTHY

    auth_log = AQMSAuthLog.objects.get()
    assert auth_log.outcome == AuthOutcome.SUCCESS
    assert "shared_bearer_token" not in auth_log.sanitized_response
    assert "secret_pw" not in auth_log.sanitized_response

    sub_logs = list(AQMSSubmissionLog.objects.order_by("aqms_id_snapshot"))
    assert len(sub_logs) == 2
    assert sub_logs[0].credential_id == cred.pk
    assert sub_logs[0].outcome == SubmissionOutcome.SUCCESS
    assert sub_logs[0].accepted_count == 1


@pytest.mark.django_db
def test_http_404_token_expiry_refreshes_once_without_infinite_recursion(mocker):
    cred, key, iv = _make_credential(label="Cred 404", username="u404")
    dev = _make_device(device_id=103, station_name="St 103")
    conn = AQMSCredentialAssignmentService.create_connection(
        device=dev, credential=cred, aqms_id=503
    )
    hour1 = normalize_hour_bucket(timezone.now()) - timedelta(hours=2)
    date_str = format_aqms_date_label(hour1)
    AQMSRecoveryService.enqueue_hours(conn, [hour1])

    mocker.patch.object(
        AQMSAggregationService,
        "_fetch_internal_hourly_rows",
        return_value={hour1: {"pm10": 20.0, "pm25": 10.0}},
    )

    # Seed stale token in cache
    AQMSAuthService._set_cached_token(cred.pk, "stale_token", 1800)

    call_seq = []

    def fake_post(self_session, url, data=None, headers=None, **kwargs):
        call_seq.append((url, (headers or {}).get("Authorization")))
        if "login" in url:
            return _mock_login_ok(token="fresh_token")
        if (headers or {}).get("Authorization") == "Bearer stale_token":
            resp_404 = Mock(status_code=404, text="Unauthorized", headers={})
            resp_404.json.side_effect = ValueError()
            return resp_404
        return _mock_insert_ok([date_str], key, iv)

    mocker.patch("requests.Session.post", new=fake_post)

    res = AQMSSubmissionService.process_connection_queue(conn.pk)
    assert res["hours_confirmed"] == 1
    assert len(call_seq) == 3  # stale insert 404 -> 1 login -> fresh insert 200

    # Now verify repeated 404 EVEN AFTER refresh stops safely (no infinite loop!)
    hour2 = hour1 + timedelta(hours=1)
    AQMSRecoveryService.enqueue_hours(conn, [hour2])
    mocker.patch.object(
        AQMSAggregationService,
        "_fetch_internal_hourly_rows",
        return_value={hour2: {"pm10": 21.0, "pm25": 11.0}},
    )

    def always_404(self_session, url, data=None, headers=None, **kwargs):
        if "login" in url:
            return _mock_login_ok(token="fresh_token_2")
        resp_404 = Mock(status_code=404, text="Unauthorized station", headers={})
        resp_404.json.side_effect = ValueError()
        return resp_404

    mocker.patch("requests.Session.post", new=always_404)
    res2 = AQMSSubmissionService.process_connection_queue(conn.pk)
    assert res2["hours_confirmed"] == 0
    ph = AQMSPendingHour.objects.get(connection=conn, measurement_hour=hour2)
    assert ph.status == PendingHourStatus.FAILED_PERMANENT
    assert ph.last_error_category == ErrorCategory.AUTH_REJECTED


@pytest.mark.django_db
def test_remote_503_outage_preserves_hours_and_recovers_in_batches(mocker):
    AQMSConfig.objects.create(default_batch_size=3, max_batches_per_run=5)
    cred, key, iv = _make_credential(label="Cred Outage", username="u_outage")
    dev = _make_device(device_id=104, station_name="St 104")
    conn = AQMSCredentialAssignmentService.create_connection(
        device=dev, credential=cred, aqms_id=504
    )

    base_hour = normalize_hour_bucket(timezone.now()) - timedelta(hours=6)
    hours = [base_hour + timedelta(hours=i) for i in range(5)]
    AQMSRecoveryService.enqueue_hours(conn, hours)

    cagg_data = {h: {"pm10": 35.0 + i, "pm25": 15.0 + i} for i, h in enumerate(hours)}
    mocker.patch.object(
        AQMSAggregationService,
        "_fetch_internal_hourly_rows",
        return_value=cagg_data,
    )

    # Phase 1: Remote AQMS returns IIS 503 HTML
    iis_503 = Mock(
        status_code=503,
        text="<html><body>HTTP Error 503. The service is unavailable.</body></html>",
        headers={},
    )
    iis_503.json.side_effect = ValueError()

    def post_outage(self_session, url, data=None, headers=None, **kwargs):
        if "login" in url:
            return _mock_login_ok(token="tok_503")
        return iis_503

    mocker.patch("requests.Session.post", new=post_outage)
    res_fail = AQMSSubmissionService.process_connection_queue(conn.pk)
    assert res_fail["hours_confirmed"] == 0

    # Credential MUST be temporarily_unavailable, NOT expired/auth_failed!
    cred.refresh_from_db()
    assert cred.auth_status == CredentialAuthStatus.TEMPORARILY_UNAVAILABLE
    assert cred.is_submission_blocked() is False
    assert AQMSPendingHour.objects.filter(connection=conn).count() == 5

    # Simulate retry window elapsed -> AQMS recovers
    AQMSPendingHour.objects.filter(connection=conn).update(
        next_retry_at=timezone.now() - timedelta(seconds=1)
    )
    batch_sizes_sent = []

    def post_recovered(self_session, url, data=None, headers=None, **kwargs):
        if "login" in url:
            return _mock_login_ok(token="tok_503")
        sent = AQMSTransportCrypto.decrypt_json(data["Data"], key, iv)
        batch_sizes_sent.append(len(sent))
        return _mock_insert_ok([item["Date"] for item in sent], key, iv)

    mocker.patch("requests.Session.post", new=post_recovered)
    res_ok = AQMSSubmissionService.process_connection_queue(conn.pk)
    assert res_ok["hours_confirmed"] == 5
    assert batch_sizes_sent == [3, 2]  # 5 hours split into batches of 3 + 2!
    assert AQMSPendingHour.objects.filter(connection=conn).count() == 0

    cred.refresh_from_db()
    assert cred.auth_status == CredentialAuthStatus.VALID
    conn.refresh_from_db()
    assert conn.connection_health == ConnectionHealth.HEALTHY
    assert conn.last_submitted_hour == hours[-1]


@pytest.mark.django_db
def test_partial_batch_success_keeps_only_unconfirmed_hours_pending(mocker):
    cred, key, iv = _make_credential(label="Cred Partial", username="u_partial")
    dev = _make_device(device_id=105, station_name="St 105")
    conn = AQMSCredentialAssignmentService.create_connection(
        device=dev, credential=cred, aqms_id=505
    )

    base_hour = normalize_hour_bucket(timezone.now()) - timedelta(hours=5)
    hours = [base_hour + timedelta(hours=i) for i in range(4)]
    AQMSRecoveryService.enqueue_hours(conn, hours)
    mocker.patch.object(
        AQMSAggregationService,
        "_fetch_internal_hourly_rows",
        return_value={h: {"pm10": 25.0, "pm25": 12.0} for h in hours},
    )

    # AQMS confirms ONLY the first 2 of 4 hours
    confirmed_subset = [format_aqms_date_label(hours[0]), format_aqms_date_label(hours[1])]

    def post_partial(self_session, url, data=None, headers=None, **kwargs):
        if "login" in url:
            return _mock_login_ok()
        return _mock_insert_ok(confirmed_subset, key, iv)

    mocker.patch("requests.Session.post", new=post_partial)
    res = AQMSSubmissionService.process_connection_queue(conn.pk)
    assert res["hours_confirmed"] == 2
    assert res["status"] == SubmissionOutcome.PARTIAL_SUCCESS

    remaining = list(
        AQMSPendingHour.objects.filter(connection=conn)
        .order_by("measurement_hour")
        .values_list("measurement_hour", "status")
    )
    assert remaining == [
        (hours[2], PendingHourStatus.RETRY_SCHEDULED),
        (hours[3], PendingHourStatus.RETRY_SCHEDULED),
    ]
    sub_log = AQMSSubmissionLog.objects.get()
    assert sub_log.outcome == SubmissionOutcome.PARTIAL_SUCCESS
    assert sub_log.record_count == 4
    assert sub_log.accepted_count == 2


@pytest.mark.django_db
def test_expired_credential_and_reassignment_recovers_history_with_new_credential(mocker):
    cred_a, key_a, iv_a = _make_credential(
        label="Cred A (Expiring)",
        username="user_a",
        key_bytes=b"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        iv_bytes=b"1111111111111111",
    )
    cred_b, key_b, iv_b = _make_credential(
        label="Cred B (Healthy)",
        username="user_b",
        key_bytes=b"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
        iv_bytes=b"2222222222222222",
    )
    dev1 = _make_device(device_id=106, station_name="St 106")
    dev2 = _make_device(device_id=107, station_name="St 107")

    conn1 = AQMSCredentialAssignmentService.create_connection(
        device=dev1, credential=cred_a, aqms_id=506
    )
    conn2 = AQMSCredentialAssignmentService.create_connection(
        device=dev2, credential=cred_b, aqms_id=507
    )

    base_hour = normalize_hour_bucket(timezone.now()) - timedelta(hours=4)
    hours = [base_hour + timedelta(hours=i) for i in range(3)]
    AQMSRecoveryService.enqueue_hours(conn1, hours)
    AQMSRecoveryService.enqueue_hours(conn2, [hours[-1]])

    mocker.patch.object(
        AQMSAggregationService,
        "_fetch_internal_hourly_rows",
        return_value={h: {"pm10": 40.0, "pm25": 20.0} for h in hours},
    )

    login_attempts_a = 0

    def fake_post(self_session, url, data=None, headers=None, **kwargs):
        nonlocal login_attempts_a
        if "login" in url:
            if data["username"] == "user_a":
                login_attempts_a += 1
                r = Mock(
                    status_code=400,
                    text='{"error":"invalid_grant","error_description":"User Expired."}',
                    headers={},
                )
                r.json.return_value = {
                    "error": "invalid_grant",
                    "error_description": "User Expired.",
                }
                return r
            return _mock_login_ok(token="token_b")
        # Insert under Cred B uses key_b / iv_b
        sent = AQMSTransportCrypto.decrypt_json(data["Data"], key_b, iv_b)
        return _mock_insert_ok([x["Date"] for x in sent], key_b, iv_b)

    mocker.patch("requests.Session.post", new=fake_post)

    # 1. Device 106 fails with Cred A -> Cred A marked EXPIRED, pending hours PAUSED_AUTH
    AQMSSubmissionService.process_connection_queue(conn1.pk)
    cred_a.refresh_from_db()
    assert cred_a.auth_status == CredentialAuthStatus.EXPIRED
    assert (
        AQMSPendingHour.objects.filter(
            connection=conn1, status=PendingHourStatus.PAUSED_AUTH
        ).count()
        == 3
    )

    # Calling again must NOT spam login for already-expired Cred A!
    AQMSSubmissionService.process_connection_queue(conn1.pk)
    assert login_attempts_a == 1

    # 2. Unrelated Device 107 on Cred B still submits cleanly!
    res2 = AQMSSubmissionService.process_connection_queue(conn2.pk)
    assert res2["hours_confirmed"] == 1

    # 3. Reassign Device 106 from Cred A -> Cred B
    reassign = AQMSCredentialAssignmentService.reassign_credential(
        conn1.pk, cred_b, reason="Cred A expired"
    )
    assert reassign.changed is True
    assert reassign.unpaused_hours_count == 3
    assert AQMSCredentialAssignmentHistory.objects.filter(connection=conn1).count() == 2

    # 4. Pending historical hours now recover completely using Cred B!
    res1_recovered = AQMSSubmissionService.process_connection_queue(conn1.pk)
    assert res1_recovered["hours_confirmed"] == 3
    assert AQMSPendingHour.objects.filter(connection=conn1).count() == 0

    # Submission log records the ACTUAL credential used (Cred B)!
    success_log = AQMSSubmissionLog.objects.get(
        connection=conn1, outcome=SubmissionOutcome.SUCCESS
    )
    assert success_log.credential_id == cred_b.pk
    assert success_log.accepted_count == 3


@pytest.mark.django_db
def test_unknown_outcome_read_timeout_and_stale_inflight_recovery_and_bad_hour_isolation(
    mocker,
):
    cred, key, iv = _make_credential(label="Cred Edge", username="u_edge")
    dev = _make_device(device_id=108, station_name="St 108")
    conn = AQMSCredentialAssignmentService.create_connection(
        device=dev, credential=cred, aqms_id=508
    )

    base_hour = normalize_hour_bucket(timezone.now()) - timedelta(hours=4)
    h0, h1, h2 = [base_hour + timedelta(hours=i) for i in range(3)]
    AQMSRecoveryService.enqueue_hours(conn, [h0, h1, h2])

    # h1 has an invalid negative value; h0 and h2 are valid
    mocker.patch.object(
        AQMSAggregationService,
        "_fetch_internal_hourly_rows",
        return_value={
            h0: {"pm10": 15.0, "pm25": 8.0},
            h1: {"pm10": -99.0, "pm25": 5.0},
            h2: {"pm10": 22.0, "pm25": 9.0},
        },
    )

    # First attempt hits ReadTimeout -> h0 & h2 become UNKNOWN_OUTCOME; h1 becomes NEEDS_CORRECTION
    def post_read_timeout(self_session, url, data=None, headers=None, **kwargs):
        if "login" in url:
            return _mock_login_ok()
        raise requests.exceptions.ReadTimeout("read timed out after sending")

    mocker.patch("requests.Session.post", new=post_read_timeout)
    res_rt = AQMSSubmissionService.process_connection_queue(conn.pk)
    assert res_rt["status"] == "unknown_outcome"

    assert (
        AQMSPendingHour.objects.get(connection=conn, measurement_hour=h1).status
        == PendingHourStatus.NEEDS_CORRECTION
    )
    assert (
        AQMSPendingHour.objects.get(connection=conn, measurement_hour=h0).status
        == PendingHourStatus.UNKNOWN_OUTCOME
    )
    assert (
        AQMSSubmissionLog.objects.filter(
            connection=conn, outcome=SubmissionOutcome.UNKNOWN_OUTCOME
        ).count()
        == 1
    )

    # Simulate worker crash leaving h0 IN_FLIGHT for 15 minutes -> reclaimed to UNKNOWN_OUTCOME
    AQMSPendingHour.objects.filter(connection=conn, measurement_hour=h0).update(
        status=PendingHourStatus.IN_FLIGHT,
        locked_at=timezone.now() - timedelta(minutes=15),
    )
    assert AQMSRecoveryService.reclaim_stale_in_flight() == 1
    assert (
        AQMSPendingHour.objects.get(connection=conn, measurement_hour=h0).status
        == PendingHourStatus.UNKNOWN_OUTCOME
    )

    # Now AQMS succeeds on overwrite retry -> h0 & h2 confirmed, h1 still isolated in NEEDS_CORRECTION
    AQMSPendingHour.objects.filter(connection=conn, measurement_hour=h2).update(
        next_retry_at=timezone.now() - timedelta(seconds=1)
    )

    def post_ok(self_session, url, data=None, headers=None, **kwargs):
        if "login" in url:
            return _mock_login_ok()
        sent = AQMSTransportCrypto.decrypt_json(data["Data"], key, iv)
        return _mock_insert_ok([x["Date"] for x in sent], key, iv)

    mocker.patch("requests.Session.post", new=post_ok)
    res_ok = AQMSSubmissionService.process_connection_queue(conn.pk)
    assert res_ok["hours_confirmed"] == 2
    assert list(
        AQMSPendingHour.objects.filter(connection=conn).values_list(
            "measurement_hour", "status"
        )
    ) == [(h1, PendingHourStatus.NEEDS_CORRECTION)]


@pytest.mark.django_db
def test_shiraz_sarv_external_station_snapshots_and_recovers_after_outage(mocker):
    cred, key, iv = _make_credential(label="Cred Shiraz", username="fanpaya3")
    conn = AQMSCredentialAssignmentService.create_connection(
        device=None,
        credential=cred,
        aqms_id=601,
        aqms_name="Shiraz External #1",
        data_source=ConnectionDataSource.SHIRAZ_SARV,
        external_source_id="42",
        external_station_name="Shiraz External #1",
    )

    target_hour = normalize_hour_bucket(timezone.now()) - timedelta(hours=1)
    expected_date_str = format_aqms_date_label(target_hour)
    AQMSRecoveryService.enqueue_hours(conn, [target_hour])

    sarv_resp = Mock(status_code=200)
    sarv_resp.json.return_value = {
        "created_datetime": expected_date_str.replace(" ", "T"),
        "pm10": 63.4,
        "pm25": 28.9,
    }
    sarv_get = mocker.patch("requests.get", return_value=sarv_resp)

    # First run: SARV fetch succeeds & snapshots payload, but AQMS insert hits 503
    iis_503 = Mock(status_code=503, text="Service Unavailable", headers={})
    iis_503.json.side_effect = ValueError()

    def post_fail(self_session, url, data=None, headers=None, **kwargs):
        if "login" in url:
            return _mock_login_ok()
        return iis_503

    mocker.patch("requests.Session.post", new=post_fail)
    AQMSSubmissionService.process_connection_queue(conn.pk)

    ph = AQMSPendingHour.objects.get(connection=conn, measurement_hour=target_hour)
    assert ph.cached_payload is not None
    assert ph.cached_payload["PM10"] == 63.4
    assert sarv_get.call_count == 1

    # Second run after outage: uses cached SARV snapshot WITHOUT re-fetching SARV!
    ph.next_retry_at = timezone.now() - timedelta(seconds=1)
    ph.save(update_fields=["next_retry_at"])

    def post_ok(self_session, url, data=None, headers=None, **kwargs):
        if "login" in url:
            return _mock_login_ok()
        sent = AQMSTransportCrypto.decrypt_json(data["Data"], key, iv)
        return _mock_insert_ok([x["Date"] for x in sent], key, iv)

    mocker.patch("requests.Session.post", new=post_ok)
    res = AQMSSubmissionService.process_connection_queue(conn.pk)
    assert res["hours_confirmed"] == 1
    assert sarv_get.call_count == 1  # Snapshot reused!
    assert AQMSPendingHour.objects.filter(connection=conn).count() == 0


@pytest.mark.django_db
def test_log_retention_prunes_only_expired_rows():
    AQMSConfig.objects.create(
        auth_log_retention_days=30,
        submission_log_retention_days=30,
        scrape_log_retention_days=10,
    )
    cred, _, _ = _make_credential(label="Cred Retention", username="u_ret")
    dev = _make_device(device_id=109, station_name="St 109")
    conn = AQMSCredentialAssignmentService.create_connection(
        device=dev, credential=cred, aqms_id=509
    )

    now = timezone.now()
    old_auth = AQMSAuthLog.objects.create(credential=cred, outcome=AuthOutcome.SUCCESS)
    new_auth = AQMSAuthLog.objects.create(credential=cred, outcome=AuthOutcome.SUCCESS)
    AQMSAuthLog.objects.filter(pk=old_auth.pk).update(created_at=now - timedelta(days=45))

    old_sub = AQMSSubmissionLog.objects.create(
        connection=conn,
        device=dev,
        credential=cred,
        aqms_id_snapshot=509,
        outcome=SubmissionOutcome.SUCCESS,
        period_start=now - timedelta(days=45),
        period_end=now - timedelta(days=45),
        record_count=1,
        accepted_count=1,
    )
    new_sub = AQMSSubmissionLog.objects.create(
        connection=conn,
        device=dev,
        credential=cred,
        aqms_id_snapshot=509,
        outcome=SubmissionOutcome.SUCCESS,
        period_start=now - timedelta(hours=1),
        period_end=now - timedelta(hours=1),
        record_count=1,
        accepted_count=1,
    )
    AQMSSubmissionLog.objects.filter(pk=old_sub.pk).update(
        created_at=now - timedelta(days=45)
    )

    old_scrape = AQMSScrapeLog.objects.create(
        granularity=12,
        window_start=now - timedelta(days=20),
        window_end=now - timedelta(days=20),
        outcome="success",
    )
    new_scrape = AQMSScrapeLog.objects.create(
        granularity=12,
        window_start=now - timedelta(hours=1),
        window_end=now - timedelta(hours=1),
        outcome="success",
    )
    AQMSScrapeLog.objects.filter(pk=old_scrape.pk).update(
        created_at=now - timedelta(days=20)
    )

    summary = AQMSLogRetentionService.prune_all(now=now)
    assert summary == {
        "auth_logs_deleted": 1,
        "submission_logs_deleted": 1,
        "scrape_logs_deleted": 1,
    }
    assert list(AQMSAuthLog.objects.values_list("pk", flat=True)) == [new_auth.pk]
    assert list(AQMSSubmissionLog.objects.values_list("pk", flat=True)) == [new_sub.pk]
    assert list(AQMSScrapeLog.objects.values_list("pk", flat=True)) == [new_scrape.pk]
