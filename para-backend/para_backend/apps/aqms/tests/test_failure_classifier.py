import socket
from unittest.mock import Mock

import requests

from para_backend.apps.aqms.models import ErrorCategory, FailureStage
from para_backend.apps.aqms.services.outbound.failure_classifier import (
    AQMSFailureClassifier,
    compute_retry_delay_seconds,
    parse_retry_after,
    sanitize_text,
)


IIS_503_HTML = """<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01//EN""http://www.w3.org/TR/html4/strict.dtd">
<HTML><HEAD><TITLE>Service Unavailable</TITLE>
<META HTTP-EQUIV="Content-Type" Content="text/html; charset=us-ascii"></HEAD>
<BODY><h2>Service Unavailable</h2>
<hr><p>HTTP Error 503. The service is unavailable.</p>
</BODY></HTML>"""


def test_classifies_dns_connect_tls_and_read_timeout_stages_distinctly():
    dns_exc = requests.exceptions.ConnectionError(
        socket.gaierror(-2, "Name or service not known")
    )
    f_dns = AQMSFailureClassifier.classify_requests_exception(
        dns_exc, stage_context="submit", request_path="/Service/api/v2/GasHourly/Insert"
    )
    assert f_dns.failure_stage == FailureStage.NETWORK_DNS
    assert f_dns.error_category == ErrorCategory.DNS_RESOLUTION_FAILED
    assert f_dns.is_transient is True
    assert f_dns.is_unknown_outcome is False

    refused_exc = requests.exceptions.ConnectionError("Connection refused")
    f_ref = AQMSFailureClassifier.classify_requests_exception(
        refused_exc, stage_context="submit"
    )
    assert f_ref.failure_stage == FailureStage.NETWORK_CONNECT
    assert f_ref.error_category == ErrorCategory.CONNECTION_REFUSED
    assert f_ref.is_transient is True
    assert f_ref.is_unknown_outcome is False

    ct_exc = requests.exceptions.ConnectTimeout("connect timed out")
    f_ct = AQMSFailureClassifier.classify_requests_exception(
        ct_exc, stage_context="submit"
    )
    assert f_ct.failure_stage == FailureStage.NETWORK_CONNECT
    assert f_ct.error_category == ErrorCategory.CONNECT_TIMEOUT
    assert f_ct.is_unknown_outcome is False

    tls_exc = requests.exceptions.SSLError("CERTIFICATE_VERIFY_FAILED")
    f_tls = AQMSFailureClassifier.classify_requests_exception(
        tls_exc, stage_context="submit"
    )
    assert f_tls.failure_stage == FailureStage.NETWORK_TLS
    assert f_tls.error_category == ErrorCategory.TLS_CERTIFICATE_ERROR
    assert f_tls.is_transient is False
    assert f_tls.requires_attention is True

    rt_exc = requests.exceptions.ReadTimeout("Read timed out.")
    f_rt = AQMSFailureClassifier.classify_requests_exception(
        rt_exc, stage_context="submit"
    )
    assert f_rt.failure_stage == FailureStage.NETWORK_READ
    assert f_rt.error_category == ErrorCategory.READ_TIMEOUT
    assert f_rt.is_transient is True
    assert f_rt.is_unknown_outcome is True


def test_classifies_aqms_expired_user_and_iis_503_html_and_429_and_404():
    # Exact AQMS expired user response on login
    resp_expired = Mock(
        status_code=400,
        text='{"error":"invalid_grant","error_description":"User Expired."}',
        headers={},
    )
    resp_expired.json.return_value = {
        "error": "invalid_grant",
        "error_description": "User Expired.",
    }
    f_exp = AQMSFailureClassifier.classify_http_response(
        resp_expired, stage_context="auth", request_path="/Service/v1/login/"
    )
    assert f_exp.failure_stage == FailureStage.HTTP_AUTH
    assert f_exp.error_category == ErrorCategory.CREDENTIAL_EXPIRED
    assert f_exp.is_credential_expired is True
    assert f_exp.is_auth_failure is True
    assert f_exp.is_transient is False

    # Exact IIS HTML 503 seen on auth AND insert
    resp_503 = Mock(status_code=503, text=IIS_503_HTML, headers={})
    resp_503.json.side_effect = ValueError("not json")
    for ctx, expected_stage in (
        ("auth", FailureStage.HTTP_AUTH),
        ("submit", FailureStage.HTTP_SUBMIT),
    ):
        f_503 = AQMSFailureClassifier.classify_http_response(
            resp_503, stage_context=ctx
        )
        assert f_503.failure_stage == expected_stage
        assert f_503.error_category == ErrorCategory.REMOTE_SERVER_ERROR
        assert f_503.is_transient is True
        assert f_503.is_auth_failure is False
        assert f_503.is_credential_expired is False
        assert "<HTML>" not in f_503.sanitized_response
        assert "Service Unavailable" in f_503.sanitized_response

    # HTTP 404 on Insert -> expired token
    resp_404 = Mock(status_code=404, text="Unauthorized", headers={})
    resp_404.json.side_effect = ValueError()
    f_404 = AQMSFailureClassifier.classify_http_response(
        resp_404, stage_context="submit"
    )
    assert f_404.error_category == ErrorCategory.TOKEN_EXPIRED
    assert f_404.is_auth_failure is True

    # HTTP 429 respects Retry-After
    resp_429 = Mock(
        status_code=429,
        text="Too Many Requests",
        headers={"Retry-After": "120"},
    )
    resp_429.json.side_effect = ValueError()
    f_429 = AQMSFailureClassifier.classify_http_response(
        resp_429, stage_context="submit"
    )
    assert f_429.error_category == ErrorCategory.RATE_LIMITED
    assert f_429.is_transient is True
    assert f_429.retry_after_seconds == 120
    assert parse_retry_after("120") == 120
    assert 120 <= compute_retry_delay_seconds(1, retry_after_seconds=120) <= 135


def test_sanitize_text_redacts_secrets_and_strips_html():
    raw = (
        'Bearer abc.def.ghi {"access_token":"secret_tok","password":"pw123"} '
        "password=mysecret&aes_key=xyz"
    )
    cleaned = sanitize_text(raw)
    assert "abc.def.ghi" not in cleaned
    assert "secret_tok" not in cleaned
    assert "pw123" not in cleaned
    assert "mysecret" not in cleaned
    assert "xyz" not in cleaned
    assert "[REDACTED]" in cleaned
