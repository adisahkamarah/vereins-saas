from sqlalchemy import text

from tests.helpers import PASSWORD, new_client, signed_in


def _login(c, email, password):
    return c.post("/auth/login", json={"email": email, "password": password})


def test_login_locked_after_five_failures_even_with_right_password():
    signed_in("anna@example.org")
    c = new_client()
    for _ in range(5):
        assert _login(c, "anna@example.org", "wrong-password-123").status_code == 401
    r = _login(c, "anna@example.org", PASSWORD)
    assert r.status_code == 429
    assert r.json()["detail"] == "too_many_attempts"
    assert int(r.headers["Retry-After"]) > 0


def test_lock_is_per_email():
    signed_in("anna@example.org")
    signed_in("ben@example.org")
    c = new_client()
    for _ in range(5):
        _login(c, "anna@example.org", "wrong-password-123")
    assert _login(c, "ben@example.org", PASSWORD).status_code == 200


def test_successful_login_clears_failures():
    signed_in("carl@example.org")
    c = new_client()
    for _ in range(4):
        _login(c, "carl@example.org", "wrong-password-123")
    assert _login(c, "carl@example.org", PASSWORD).status_code == 200
    for _ in range(4):
        assert _login(c, "carl@example.org", "wrong-password-123").status_code == 401


def test_lock_expires_after_window(owner_engine):
    signed_in("dora@example.org")
    c = new_client()
    for _ in range(5):
        _login(c, "dora@example.org", "wrong-password-123")
    assert _login(c, "dora@example.org", PASSWORD).status_code == 429
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE auth_attempts SET at = now() - interval '16 minutes'"))
    assert _login(c, "dora@example.org", PASSWORD).status_code == 200


def test_unknown_emails_also_limited_per_ip():
    c = new_client()
    codes = [_login(c, f"nobody{i}@example.org", "x-password-123").status_code for i in range(31)]
    assert codes[:30] == [401] * 30 and codes[30] == 429


def test_attempt_keys_are_hashed(owner_engine):
    c = new_client()
    _login(c, "secret-person@example.org", "wrong-password-123")
    with owner_engine.connect() as conn:
        keys = conn.scalars(text("SELECT key_digest FROM auth_attempts")).all()
    assert keys and all("secret-person" not in k and "testclient" not in k for k in keys)


def test_registration_limited_per_ip():
    c = new_client()
    codes = [
        c.post(
            "/auth/register", json={"email": f"u{i}@example.org", "name": "U", "password": PASSWORD}
        ).status_code
        for i in range(11)
    ]
    assert codes[:10] == [201] * 10 and codes[10] == 429
