from sqlalchemy import text

from app import mail
from tests.helpers import PASSWORD, last_token, new_client, signed_in

NEW_PASSWORD = "an-entirely-new-passphrase"


def test_reset_flow_changes_password_and_revokes_sessions():
    old_session = signed_in("anna@example.org")
    anon = new_client()
    r = anon.post("/auth/password-reset/request", json={"email": "Anna@example.org"})
    assert r.status_code == 202
    token = last_token("anna@example.org", "reset-password")
    assert "http://web.test/reset-password#token=" in mail.OUTBOX[-1].body

    r = anon.post("/auth/password-reset/confirm", json={"token": token, "password": NEW_PASSWORD})
    assert r.status_code == 204
    assert old_session.get("/auth/me").status_code == 401  # all sessions revoked

    c = new_client()
    assert (
        c.post("/auth/login", json={"email": "anna@example.org", "password": PASSWORD}).status_code
        == 401
    )
    assert (
        c.post(
            "/auth/login", json={"email": "anna@example.org", "password": NEW_PASSWORD}
        ).status_code
        == 200
    )


def test_unknown_email_gets_same_answer_and_no_mail():
    anon = new_client()
    r = anon.post("/auth/password-reset/request", json={"email": "ghost@example.org"})
    assert r.status_code == 202 and r.json() == {"status": "accepted"}
    assert mail.OUTBOX == []


def test_token_single_use_and_older_tokens_invalidated():
    signed_in("ben@example.org")
    anon = new_client()
    anon.post("/auth/password-reset/request", json={"email": "ben@example.org"})
    first = last_token("ben@example.org", "reset-password")
    anon.post("/auth/password-reset/request", json={"email": "ben@example.org"})
    second = last_token("ben@example.org", "reset-password")
    assert first != second
    body = {"token": second, "password": NEW_PASSWORD}
    assert anon.post("/auth/password-reset/confirm", json=body).status_code == 204
    assert anon.post("/auth/password-reset/confirm", json=body).status_code == 400
    body["token"] = first
    assert anon.post("/auth/password-reset/confirm", json=body).status_code == 400


def test_expired_token_and_weak_password(owner_engine):
    signed_in("carl@example.org")
    anon = new_client()
    anon.post("/auth/password-reset/request", json={"email": "carl@example.org"})
    token = last_token("carl@example.org", "reset-password")
    r = anon.post("/auth/password-reset/confirm", json={"token": token, "password": "short"})
    assert r.status_code == 422
    with owner_engine.begin() as c:
        c.execute(text("UPDATE password_reset_tokens SET expires_at = now() - interval '1 s'"))
    r = anon.post("/auth/password-reset/confirm", json={"token": token, "password": NEW_PASSWORD})
    assert r.status_code == 400


def test_reset_tokens_stored_hashed(owner_engine):
    signed_in("dora@example.org")
    new_client().post("/auth/password-reset/request", json={"email": "dora@example.org"})
    token = last_token("dora@example.org", "reset-password")
    with owner_engine.connect() as c:
        stored = c.scalars(text("SELECT token_digest FROM password_reset_tokens")).all()
    assert token not in stored


def test_reset_requests_per_email_are_limited_silently():
    signed_in("eve@example.org")
    anon = new_client()
    for _ in range(5):
        assert (
            anon.post("/auth/password-reset/request", json={"email": "eve@example.org"}).status_code
            == 202
        )
    assert len([m for m in mail.OUTBOX if m.to == "eve@example.org"]) == 3
