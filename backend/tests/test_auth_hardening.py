"""PR 10 hardening: TOTP replay protection, concurrent code use, device-marker expiry and
revocation (increment 3.1)."""

import threading
import time

import pyotp
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import mfa
from app.config import get_settings
from app.crypto import DEVICE_MAX_AGE_SECONDS, new_device_token
from app.db import get_engine
from app.models import User
from tests.helpers import PASSWORD, last_token, new_client, signed_in
from tests.test_mfa_recovery import code, login, with_2fa

EMAIL = "bea@example.org"


@pytest.fixture(autouse=True)
def trust_proxy(monkeypatch):
    monkeypatch.setattr(get_settings(), "trust_proxy_headers", True)


def from_ip(ip: str):
    c = new_client()
    c.headers["X-Forwarded-For"] = ip
    return c


def wrong(c, email=EMAIL):
    return c.post("/auth/login", json={"email": email, "password": "wrong-password-123"})


def distributed_attack(email=EMAIL, n=20):
    """Trips the account-wide guard: unknown browsers are refused from now on."""
    for i in range(n):
        wrong(from_ip(f"203.0.113.{i}"), email)


def password_ok(c, email=EMAIL, password=PASSWORD):
    return c.post("/auth/login", json={"email": email, "password": password}).status_code


# --- TOTP replay protection ---


def test_totp_code_accepted_once_for_login():
    _, totp, _ = with_2fa(EMAIL)
    now = code(totp)
    assert login(EMAIL, now).status_code == 200
    assert login(EMAIL, now).status_code == 401  # same code, other browser
    assert login(EMAIL, code(totp, 1)).status_code == 200


def test_older_totp_code_refused_after_a_newer_one():
    _, totp, _ = with_2fa(EMAIL)  # used the previous step
    assert login(EMAIL, code(totp, 1)).status_code == 200
    assert login(EMAIL, code(totp)).status_code == 401  # older than the last accepted step


def test_totp_code_used_for_login_cannot_switch_2fa_off():
    c, totp, _ = with_2fa(EMAIL)
    observed = code(totp)
    assert login(EMAIL, observed).status_code == 200
    r = c.post("/auth/2fa/disable", json={"password": PASSWORD, "code": observed})
    assert r.status_code == 400 and r.json()["detail"] == "invalid_code"
    assert c.get("/auth/me").json()["mfa_enabled"] is True


def test_totp_code_used_for_login_cannot_regenerate_backup_codes():
    c, totp, _ = with_2fa(EMAIL)
    observed = code(totp)
    assert login(EMAIL, observed).status_code == 200
    r = c.post("/auth/2fa/backup-codes", json={"password": PASSWORD, "code": observed})
    assert r.status_code == 400
    r = c.post("/auth/2fa/backup-codes", json={"password": PASSWORD, "code": code(totp, 1)})
    assert r.status_code == 200


def test_totp_code_used_to_regenerate_cannot_be_used_to_disable():
    c, totp, _ = with_2fa(EMAIL)
    used = code(totp)
    assert (
        c.post("/auth/2fa/backup-codes", json={"password": PASSWORD, "code": used}).status_code
        == 200
    )
    assert c.post("/auth/2fa/disable", json={"password": PASSWORD, "code": used}).status_code == 400


def test_re_enabling_2fa_starts_a_fresh_sequence():
    c, totp, _ = with_2fa(EMAIL)
    assert (
        c.post("/auth/2fa/disable", json={"password": PASSWORD, "code": code(totp, 1)}).status_code
        == 200
    )
    new = pyotp.TOTP(c.post("/auth/2fa/setup").json()["secret"])
    # The step used to switch off was the next one; a new secret may start at any step.
    assert c.post("/auth/2fa/enable", json={"code": code(new)}).status_code == 200


def _user(db: Session) -> User:
    return db.scalar(select(User).where(User.email == EMAIL))


def _race(first, second):
    """Run `first` in session A (lock held, not committed), then `second` in session B in a
    thread; B must block on the row lock until A commits. Returns (A's result, B's result)."""
    engine = get_engine()
    with Session(engine) as a, Session(engine) as b:
        result_a = first(a, _user(a))
        user_b = _user(b)  # plain read: not blocked
        out: dict[str, bool] = {}
        t = threading.Thread(target=lambda: out.setdefault("b", second(b, user_b)))
        t.start()
        t.join(timeout=1.0)
        assert t.is_alive(), "second request did not wait for the first one's row lock"
        a.commit()
        t.join(timeout=10)
        b.commit()
    return result_a, out["b"]


def test_concurrent_totp_claim_succeeds_once():
    _, totp, _ = with_2fa(EMAIL)
    step = mfa.matching_step(totp.secret, code(totp))

    def claim(db, user):
        return mfa.claim_totp_step(db, User, user.id, step)

    assert _race(claim, claim) == (True, False)


def test_concurrent_backup_code_use_succeeds_once():
    _, _, codes = with_2fa(EMAIL)

    def use(db, user):
        return mfa.use_backup_code(db, user, codes[0])

    assert _race(use, use) == (True, False)


def _parallel_logins(totp_code: str, n: int = 6) -> list[int]:
    barrier = threading.Barrier(n)
    results: list[int] = []

    def go(i):
        c = from_ip(f"198.51.100.{i}")
        barrier.wait()
        r = c.post(
            "/auth/login", json={"email": EMAIL, "password": PASSWORD, "totp_code": totp_code}
        )
        results.append(r.status_code)

    threads = [threading.Thread(target=go, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    return sorted(results)


def test_parallel_logins_with_one_backup_code_only_one_succeeds():
    c, _, codes = with_2fa(EMAIL)
    assert _parallel_logins(codes[0]) == [200] + [401] * 5
    assert c.get("/auth/me").json()["backup_codes_remaining"] == 9


def test_parallel_logins_with_one_totp_code_only_one_succeeds():
    _, totp, _ = with_2fa(EMAIL)
    assert _parallel_logins(code(totp)) == [200] + [401] * 5


# --- Known-device marker: server-side expiry and revocation ---


def known_device(ip="198.51.100.7"):
    owner = from_ip(ip)
    assert password_ok(owner) == 200
    assert "vs_device" in owner.cookies
    return owner


def test_device_cookie_lifetime_is_90_days():
    signed_in(EMAIL)
    r = from_ip("198.51.100.7").post("/auth/login", json={"email": EMAIL, "password": PASSWORD})
    header = next(h for h in r.headers.get_list("set-cookie") if h.startswith("vs_device="))
    assert f"Max-Age={DEVICE_MAX_AGE_SECONDS}" in header
    assert "HttpOnly" in header and "SameSite=strict" in header.replace("Strict", "strict")


def test_expired_device_marker_is_ignored_server_side():
    c = signed_in(EMAIL)
    user_id = c.get("/auth/me").json()["id"]
    stale = new_device_token(user_id, 0, issued=int(time.time()) - DEVICE_MAX_AGE_SECONDS - 60)
    fresh = new_device_token(user_id, 0)
    distributed_attack()
    old_browser = from_ip("198.51.100.7")
    old_browser.cookies.set("vs_device", stale)
    assert password_ok(old_browser) == 429  # treated as unknown, whatever the browser kept
    new_browser = from_ip("198.51.100.8")
    new_browser.cookies.set("vs_device", fresh)
    assert password_ok(new_browser) == 200


def test_password_reset_revokes_known_devices():
    signed_in(EMAIL)
    owner = known_device()
    stolen = owner.cookies.get("vs_device")
    owner.post("/auth/password-reset/request", json={"email": EMAIL})
    new_pw = "another-long-password-42"
    r = owner.post(
        "/auth/password-reset/confirm",
        json={"token": last_token(EMAIL, "reset-password"), "password": new_pw},
    )
    assert r.status_code == 204
    distributed_attack()
    thief = from_ip("203.0.113.250")
    thief.cookies.set("vs_device", stolen)
    assert password_ok(thief, password=new_pw) == 429  # the old marker no longer counts


def test_switching_2fa_off_revokes_known_devices():
    c, totp, _ = with_2fa(EMAIL)
    owner = from_ip("198.51.100.7")
    body = {"email": EMAIL, "password": PASSWORD, "totp_code": code(totp)}
    assert owner.post("/auth/login", json=body).status_code == 200
    marker = owner.cookies.get("vs_device")
    assert (
        c.post("/auth/2fa/disable", json={"password": PASSWORD, "code": code(totp, 1)}).status_code
        == 200
    )
    distributed_attack()
    replay = from_ip("203.0.113.250")
    replay.cookies.set("vs_device", marker)
    assert password_ok(replay) == 429


def test_operator_reset_revokes_known_devices(owner_engine):
    from app import admin
    from tests.test_mfa_recovery import answers

    with Session(owner_engine) as db, db.begin():
        a = pyotp.TOTP(admin.add_operator(db, "alice", None, ask=lambda _: ""))
    with Session(owner_engine) as db, db.begin():
        b = pyotp.TOTP(admin.add_operator(db, "bob", "alice", ask=lambda _: code(a, -1)))
    _, totp, _ = with_2fa(EMAIL)
    owner = from_ip("198.51.100.7")
    body = {"email": EMAIL, "password": PASSWORD, "totp_code": code(totp)}
    assert owner.post("/auth/login", json=body).status_code == 200
    marker = owner.cookies.get("vs_device")
    argv = ["reset-2fa", EMAIL, "--ticket", "SUP-9", "--operator", "alice", "--approved-by", "bob"]
    assert admin.main(argv, ask=answers(code(a), code(b))) == 0
    distributed_attack()
    replay = from_ip("203.0.113.250")
    replay.cookies.set("vs_device", marker)
    assert password_ok(replay) == 429


def test_new_login_after_revocation_issues_a_working_marker():
    signed_in(EMAIL)
    owner = known_device()
    with Session(get_engine()) as db, db.begin():
        mfa.revoke_known_devices(db, _user(db).id)
    assert password_ok(owner) == 200  # not under attack: password still works
    distributed_attack()
    assert password_ok(owner) == 200  # the login above issued a new, valid marker
