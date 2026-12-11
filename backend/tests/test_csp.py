"""API Content-Security-Policy and the violation report endpoint (increment 3.1)."""

import logging

from app.main import API_CSP
from tests.helpers import new_client, signed_in


def test_api_responses_carry_strict_csp():
    r = new_client().get("/health")
    assert r.headers["Content-Security-Policy"] == API_CSP
    assert "default-src 'none'" in API_CSP and "frame-ancestors 'none'" in API_CSP


def test_error_responses_carry_csp_too():
    r = new_client().get("/auth/me")
    assert r.status_code == 401 and r.headers["Content-Security-Policy"] == API_CSP


def test_csp_report_accepted_without_csrf_header_and_logged_without_secrets(caplog):
    c = signed_in("anna@example.org")
    del c.headers["X-Requested-With"]
    report = {
        "csp-report": {
            "document-uri": "https://app.example.org/reset-password?x=1#token=SECRET",
            "effective-directive": "script-src-elem",
            "blocked-uri": "https://evil.example.com/x.js?session=SECRET",
        }
    }
    with caplog.at_level(logging.WARNING, logger="vereins.csp"):
        r = c.post(
            "/csp-report",
            content=str(report).replace("'", '"'),
            headers={"Content-Type": "application/csp-report"},
        )
    assert r.status_code == 204
    line = caplog.text
    assert "script-src-elem" in line and "https://evil.example.com/x.js" in line
    assert "SECRET" not in line


def test_csrf_still_required_elsewhere():
    c = new_client()
    del c.headers["X-Requested-With"]
    assert c.post("/auth/logout").status_code == 403


def test_csp_report_tolerates_junk_and_large_bodies():
    c = new_client()
    assert c.post("/csp-report", content=b"not json").status_code == 204
    assert c.post("/csp-report", content=b'[1, 2, {"body": 3}]').status_code == 204
    assert c.post("/csp-report", content=b"x" * 20000).status_code == 204


def test_csp_reports_are_rate_limited_per_ip(caplog):
    c = new_client()
    body = b'{"csp-report": {"effective-directive": "img-src", "blocked-uri": "data"}}'
    with caplog.at_level(logging.WARNING, logger="vereins.csp"):
        for _ in range(65):
            assert c.post("/csp-report", content=body).status_code == 204
    assert caplog.text.count("CSP violation") == 60
