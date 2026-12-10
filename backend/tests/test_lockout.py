"""Lockout abuse and distributed guessing (increment 3.1, security backlog item 5).

Clients set X-Forwarded-For to act from different IPs (APP_TRUST_PROXY_HEADERS in tests).
"""

import pytest
from sqlalchemy import text

from app import mail
from app.config import get_settings
from tests.helpers import PASSWORD, new_client, signed_in

EMAIL = "owner@example.org"


@pytest.fixture(autouse=True)
def trust_proxy(monkeypatch):
    monkeypatch.setattr(get_settings(), "trust_proxy_headers", True)


def from_ip(ip: str):
    c = new_client()
    c.headers["X-Forwarded-For"] = ip
    return c


def attempt(c, password="wrong-password-123", email=EMAIL):
    return c.post("/auth/login", json={"email": email, "password": password}).status_code


def test_attacker_cannot_lock_owner_from_another_ip():
    signed_in(EMAIL)
    attacker = from_ip("203.0.113.9")
    assert [attempt(attacker) for _ in range(6)] == [401] * 5 + [429]
    owner_new_browser = from_ip("198.51.100.7")
    assert attempt(owner_new_browser, PASSWORD) == 200


def test_distributed_guessing_is_capped_per_account():
    signed_in(EMAIL)
    # 20 wrong guesses spread over 10 IPs, two each: no single IP gets locked...
    for i in range(10):
        c = from_ip(f"203.0.113.{i}")
        assert [attempt(c), attempt(c)] == [401, 401]
    # ...but the account-wide guard now refuses every unknown browser, even with the
    # right password, so guessing cannot go on from fresh IPs.
    assert attempt(from_ip("203.0.113.200")) == 429
    assert attempt(from_ip("198.51.100.7"), PASSWORD) == 429


def test_owner_known_device_still_gets_in_during_distributed_attack():
    owner = from_ip("198.51.100.7")
    signed_in_owner = signed_in(EMAIL)  # registers the account
    del signed_in_owner
    assert attempt(owner, PASSWORD) == 200  # this browser is now a known device
    assert "vs_device" in owner.cookies
    for i in range(25):
        attempt(from_ip(f"203.0.113.{i}"))
    assert attempt(from_ip("198.51.100.99"), PASSWORD) == 429  # unknown browser: blocked
    # The known device is counted on its own and is not affected.
    assert attempt(owner, PASSWORD) == 200


def test_known_device_is_still_limited_for_guessing():
    owner = from_ip("198.51.100.7")
    signed_in(EMAIL)
    assert attempt(owner, PASSWORD) == 200
    assert [attempt(owner) for _ in range(6)] == [401] * 5 + [429]


def test_device_cookie_of_another_account_does_not_count():
    signed_in(EMAIL)
    signed_in("other@example.org")
    c = from_ip("203.0.113.5")
    assert attempt(c, PASSWORD, email="other@example.org") == 200  # device of "other"
    for i in range(20):
        attempt(from_ip(f"203.0.113.{i + 50}"))
    assert attempt(c, PASSWORD) == 429  # not a known device of EMAIL


def test_forged_device_cookie_is_ignored():
    signed_in(EMAIL)
    for i in range(20):
        attempt(from_ip(f"203.0.113.{i}"))
    c = from_ip("198.51.100.7")
    c.cookies.set("vs_device", "forged.0000")
    assert attempt(c, PASSWORD) == 429


def test_owner_told_once_about_repeated_failures():
    signed_in(EMAIL)
    mail.OUTBOX.clear()
    for i in range(30):
        attempt(from_ip(f"203.0.113.{i}"))
    notices = [m for m in mail.OUTBOX if m.subject == "Wiederholte fehlgeschlagene Anmeldeversuche"]
    assert len(notices) == 1 and notices[0].to == EMAIL


def test_unknown_email_sends_no_notice():
    mail.OUTBOX.clear()
    for i in range(25):
        attempt(from_ip(f"203.0.113.{i}"), email="nobody@example.org")
    assert mail.OUTBOX == []


def test_password_reset_lifts_the_account_wide_guard():
    from tests.helpers import last_token

    signed_in(EMAIL)
    for i in range(20):
        attempt(from_ip(f"203.0.113.{i}"))
    c = from_ip("198.51.100.7")
    assert attempt(c, PASSWORD) == 429
    c.post("/auth/password-reset/request", json={"email": EMAIL})
    token = last_token(EMAIL, "reset-password")
    new_pw = "another-long-password-42"
    r = c.post("/auth/password-reset/confirm", json={"token": token, "password": new_pw})
    assert r.status_code == 204
    assert attempt(c, new_pw) == 200


def test_account_guard_expires_after_an_hour(owner_engine):
    signed_in(EMAIL)
    for i in range(20):
        attempt(from_ip(f"203.0.113.{i}"))
    assert attempt(from_ip("198.51.100.7"), PASSWORD) == 429
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE auth_attempts SET at = now() - interval '61 minutes'"))
    assert attempt(from_ip("198.51.100.7"), PASSWORD) == 200
