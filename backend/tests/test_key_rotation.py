"""Data keys carry a version; old values stay readable and can be re-encrypted (decision D4)."""

import base64
import hashlib

import pyotp
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import text

from app import crypto, key_rotation
from app.config import get_settings
from tests.test_mfa_recovery import code, login, with_2fa

ROOT = get_settings().encryption_key


@pytest.fixture
def keys(monkeypatch):
    def configure(data_keys: str, current: int | None = None) -> None:
        monkeypatch.setattr(get_settings(), "data_keys", data_keys)
        monkeypatch.setattr(get_settings(), "data_key_current", current)

    return configure


def legacy_encrypt(value: str) -> str:
    """How values were stored before key versions (3.1 and earlier)."""
    key = base64.urlsafe_b64encode(hashlib.sha256(ROOT.encode()).digest())
    return Fernet(key).encrypt(value.encode()).decode()


def test_default_is_version_1_from_the_root_secret():
    stored = crypto.encrypt("geheim")
    assert stored.startswith("v1$")
    assert crypto.decrypt(stored) == "geheim"
    assert crypto.current_key_version() == 1


def test_values_from_before_key_versions_are_version_1_and_readable(keys):
    old = legacy_encrypt("alt")
    assert crypto.key_version_of(old) == 1
    assert crypto.decrypt(old) == "alt"
    keys(f"1:{ROOT},2:neu-neu-neu")
    assert crypto.decrypt(old) == "alt"
    assert crypto.needs_rotation(old)


def test_new_values_use_the_current_version(keys):
    keys(f"1:{ROOT},2:zweiter-schluessel")
    stored = crypto.encrypt("x")
    assert stored.startswith("v2$") and crypto.decrypt(stored) == "x"
    # Roll-out order: every instance knows key 2 while version 1 is still current.
    keys(f"1:{ROOT},2:zweiter-schluessel", current=1)
    assert crypto.encrypt("x").startswith("v1$")
    assert crypto.decrypt(stored) == "x"


def test_a_value_names_its_key_so_a_wrong_key_cannot_be_used_silently(keys):
    keys(f"1:{ROOT},2:zweiter-schluessel")
    stored = crypto.encrypt("x")
    keys(f"1:{ROOT}")
    with pytest.raises(crypto.UnknownKeyVersion):
        crypto.decrypt(stored)


@pytest.mark.parametrize(
    "data_keys,current",
    [("2", None), ("x:abc", None), ("0:abc", None), ("1:a,1:b", None), ("1:abc", 2)],
)
def test_broken_key_configuration_is_refused(keys, data_keys, current):
    keys(data_keys, current)
    with pytest.raises(ValueError):
        crypto.current_key_version()


def _user_with_2fa(email: str) -> pyotp.TOTP:
    return with_2fa(email)[1]


def _login_works(email: str, totp: pyotp.TOTP) -> bool:
    return login(email, code(totp)).status_code == 200


def test_rotation_reencrypts_everything_and_logins_keep_working(keys, owner_engine):
    totp = _user_with_2fa("rot@example.org")
    with owner_engine.begin() as c:
        # One value from before key versions as well.
        c.execute(
            text("INSERT INTO support_operators (name, totp_secret_enc) VALUES ('op', :v)"),
            {"v": legacy_encrypt(pyotp.random_base32())},
        )
    assert key_rotation.report(owner_engine) == {
        "users.totp_secret_enc": {1: 1},
        "support_operators.totp_secret_enc": {1: 1},
    }

    keys(f"1:{ROOT},2:zweiter-schluessel")
    assert key_rotation.rotate(owner_engine) == {
        "users.totp_secret_enc": 1,
        "support_operators.totp_secret_enc": 1,
    }
    assert key_rotation.report(owner_engine) == {
        "users.totp_secret_enc": {2: 1},
        "support_operators.totp_secret_enc": {2: 1},
    }
    # Running again finds nothing to do.
    assert set(key_rotation.rotate(owner_engine).values()) == {0}

    # The old key can now go.
    keys("2:zweiter-schluessel")
    assert _login_works("rot@example.org", totp)
    with owner_engine.connect() as c:
        event = c.execute(
            text("SELECT entity, action, diff FROM audit_events WHERE entity = 'data_key'")
        ).first()
    assert event.action == "rotate" and event.diff["rotated"]["users.totp_secret_enc"] == 1


def test_rotation_never_overwrites_a_value_changed_while_it_runs(keys, owner_engine, monkeypatch):
    _user_with_2fa("race@example.org")
    keys(f"1:{ROOT},2:zweiter-schluessel")
    changed = crypto.encrypt("NEUER-SCHLUESSEL")
    real_decrypt = key_rotation.decrypt

    def decrypt_while_user_changes_2fa(stored: str) -> str:
        # Between reading and writing, the user sets up 2FA again (separate transaction).
        with owner_engine.begin() as c:
            c.execute(text("UPDATE users SET totp_secret_enc = :v"), {"v": changed})
        return real_decrypt(stored)

    monkeypatch.setattr(key_rotation, "decrypt", decrypt_while_user_changes_2fa)
    assert key_rotation.rotate(owner_engine)["users.totp_secret_enc"] == 0
    with owner_engine.connect() as c:
        assert c.scalar(text("SELECT totp_secret_enc FROM users")) == changed


def test_rotation_pages_through_many_rows(keys, owner_engine):
    with owner_engine.begin() as c:
        for i in range(7):
            c.execute(
                text("INSERT INTO support_operators (name, totp_secret_enc) VALUES (:n, :v)"),
                {"n": f"op{i}", "v": crypto.encrypt(f"s{i}")},
            )
    keys(f"1:{ROOT},2:zweiter-schluessel")
    assert key_rotation.rotate(owner_engine, batch=3)["support_operators.totp_secret_enc"] == 7
    assert key_rotation.report(owner_engine)["support_operators.totp_secret_enc"] == {2: 7}


def test_rotation_cli_reports(capsys, owner_engine, monkeypatch):
    monkeypatch.setattr(key_rotation, "owner_engine", lambda: owner_engine)
    monkeypatch.setattr(owner_engine, "dispose", lambda: None)
    assert key_rotation.main(["x", "report"]) == 0
    assert "current key version: 1" in capsys.readouterr().out
    assert key_rotation.main(["x", "nonsense"]) == 2
