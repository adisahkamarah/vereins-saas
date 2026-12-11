import time

import pyotp

from tests.helpers import PASSWORD, new_client, signed_in


def test_register_login_me_logout():
    c = signed_in("anna@example.org", "Anna")
    me = c.get("/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "anna@example.org"
    assert c.post("/auth/logout").status_code == 204
    assert c.get("/auth/me").status_code == 401


def test_email_is_case_insensitive_and_unique():
    c = new_client()
    body = {"email": "Ben@Example.org", "name": "Ben", "password": PASSWORD}
    assert c.post("/auth/register", json=body).status_code == 201
    body["email"] = "ben@example.org"
    assert c.post("/auth/register", json=body).status_code == 409


def test_wrong_password_and_unknown_user_give_same_error():
    signed_in("carla@example.org")
    c = new_client()
    r1 = c.post("/auth/login", json={"email": "carla@example.org", "password": "wrong-password!"})
    r2 = c.post("/auth/login", json={"email": "nobody@example.org", "password": PASSWORD})
    assert r1.status_code == r2.status_code == 401
    assert r1.json() == r2.json() == {"detail": "invalid_credentials"}


def test_short_password_rejected():
    c = new_client()
    r = c.post("/auth/register", json={"email": "d@example.org", "name": "D", "password": "short"})
    assert r.status_code == 422


def test_unauthenticated_requests_rejected():
    c = new_client()
    assert c.get("/auth/me").status_code == 401
    assert c.get("/orgs").status_code == 401


def test_csrf_header_required_for_writes():
    c = new_client()
    del c.headers["X-Requested-With"]
    r = c.post("/auth/register", json={"email": "e@example.org", "name": "E", "password": PASSWORD})
    assert r.status_code == 403
    assert r.json()["detail"] == "csrf_header_missing"


def test_two_factor_flow():
    c = signed_in("fritz@example.org")
    setup = c.post("/auth/2fa/setup").json()
    totp = pyotp.TOTP(setup["secret"])
    assert (
        c.post(
            "/auth/2fa/enable", json={"code": "000000" if totp.now() != "000000" else "111111"}
        ).status_code
        == 400
    )
    enable_code = totp.now()
    assert c.post("/auth/2fa/enable", json={"code": enable_code}).json()["mfa_enabled"] is True

    fresh = new_client()
    r = fresh.post("/auth/login", json={"email": "fritz@example.org", "password": PASSWORD})
    assert r.status_code == 401 and r.json()["detail"] == "mfa_required"
    # The code that switched 2FA on is used up (TOTP replay protection, increment 3.1);
    # the next 30-second step's code is accepted.
    login_body = {"email": "fritz@example.org", "password": PASSWORD, "totp_code": enable_code}
    assert fresh.post("/auth/login", json=login_body).status_code == 401
    login_body["totp_code"] = totp.at(time.time() + 30)
    r = fresh.post("/auth/login", json=login_body)
    assert r.status_code == 200


def test_session_token_not_stored_in_plain_text(owner_engine):
    from sqlalchemy import text

    c = signed_in("gina@example.org")
    token = c.cookies.get("vs_session")
    with owner_engine.connect() as conn:
        digests = conn.scalars(text("SELECT token_digest FROM sessions")).all()
    assert token and token not in digests


def test_totp_secret_encrypted_at_rest(owner_engine):
    from sqlalchemy import text

    c = signed_in("hans@example.org")
    secret = c.post("/auth/2fa/setup").json()["secret"]
    with owner_engine.connect() as conn:
        stored = conn.scalar(text("SELECT totp_secret_enc FROM users"))
    assert stored and secret not in stored


def test_security_headers_on_api_responses():
    r = new_client().get("/health")
    assert r.headers["Cache-Control"] == "no-store"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
