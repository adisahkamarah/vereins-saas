"""2FA backup codes, deactivation, operator reset and 2FA-only permissions (increment 3.1)."""

import time

import pyotp
import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import admin, mail, permissions
from app.db import get_engine
from app.permissions import Perm
from tests.helpers import PASSWORD, add_user, create_org, new_client, signed_in


def code(totp: pyotp.TOTP, steps: int = 0) -> str:
    """Code for the current 30-second step, or one step before or after (all accepted)."""
    return totp.at(time.time() + 30 * steps)


def with_2fa(email: str):
    """Signed-in client with 2FA on. Returns (client, totp, backup codes).

    Enabled with the PREVIOUS step's code, so a test can still use code(totp) and then
    code(totp, 1) afterwards: every TOTP code is accepted only once (replay protection).
    """
    c = signed_in(email)
    totp = pyotp.TOTP(c.post("/auth/2fa/setup").json()["secret"])
    r = c.post("/auth/2fa/enable", json={"code": code(totp, -1)})
    assert r.status_code == 200, r.text
    return c, totp, r.json()["backup_codes"]


def login(email: str, code: str | None = None, client=None):
    c = client or new_client()
    body = {"email": email, "password": PASSWORD}
    if code is not None:
        body["totp_code"] = code
    return c.post("/auth/login", json=body)


def test_enabling_2fa_returns_ten_distinct_backup_codes_once():
    c, _, codes = with_2fa("bea@example.org")
    assert len(codes) == 10 and len(set(codes)) == 10
    assert all(len(code) == 11 and code[5] == "-" for code in codes)
    assert c.get("/auth/me").json()["backup_codes_remaining"] == 10
    # Shown once: nothing else returns them.
    assert "backup_codes" not in c.get("/auth/me").json()


def test_backup_codes_stored_only_as_keyed_digest(owner_engine):
    _, _, codes = with_2fa("bea@example.org")
    with owner_engine.connect() as conn:
        stored = conn.scalars(text("SELECT code_digest FROM mfa_backup_codes")).all()
    assert len(stored) == 10
    flat = " ".join(stored)
    for code in codes:
        assert code not in flat and code.replace("-", "") not in flat


def test_login_with_backup_code_works_once_and_notifies():
    _, _, codes = with_2fa("bea@example.org")
    mail.OUTBOX.clear()
    # Typed loosely: upper case and without the dash still counts.
    r = login("bea@example.org", codes[0].upper().replace("-", ""))
    assert r.status_code == 200, r.text
    assert login("bea@example.org", codes[0]).status_code == 401
    notices = [m for m in mail.OUTBOX if m.subject == "Backup-Code verwendet"]
    assert len(notices) == 1 and "noch 9 unbenutzte" in notices[0].body


def test_backup_code_of_another_user_is_useless():
    _, _, codes_a = with_2fa("bea@example.org")
    with_2fa("carl@example.org")
    assert login("carl@example.org", codes_a[0]).status_code == 401


def test_backup_code_use_is_audited(owner_engine):
    _, _, codes = with_2fa("bea@example.org")
    login("bea@example.org", codes[0])
    with owner_engine.connect() as conn:
        rows = conn.execute(
            text("SELECT diff FROM audit_events WHERE action = 'mfa_backup_code_used'")
        ).all()
    assert len(rows) == 1 and rows[0][0] == {"remaining": 9}


def test_wrong_backup_codes_count_towards_lockout():
    with_2fa("bea@example.org")
    c = new_client()
    for i in range(5):
        assert login("bea@example.org", f"wrong-code{i}", c).status_code == 401
    assert login("bea@example.org", "abcde-fghjk", c).status_code == 429


def test_regenerating_codes_needs_password_and_code_and_voids_old_ones():
    c, totp, old = with_2fa("bea@example.org")
    url = "/auth/2fa/backup-codes"
    assert c.post(url, json={"password": "wrong-password", "code": code(totp)}).status_code == 400
    assert c.post(url, json={"password": PASSWORD, "code": "123-not-a-code"}).status_code == 400
    r = c.post(url, json={"password": PASSWORD, "code": code(totp)})
    assert r.status_code == 200
    new = r.json()["backup_codes"]
    assert len(new) == 10 and not set(new) & set(old)
    assert login("bea@example.org", old[1]).status_code == 401
    assert login("bea@example.org", new[0]).status_code == 200


def test_disable_needs_password_and_code_then_login_without_code():
    c, _, codes = with_2fa("bea@example.org")
    r = c.post("/auth/2fa/disable", json={"password": PASSWORD, "code": "zzzzz-zzzzz"})
    assert r.status_code == 400 and r.json()["detail"] == "invalid_code"
    mail.OUTBOX.clear()
    # A backup code is accepted too (the authenticator may be the thing that was lost).
    r = c.post("/auth/2fa/disable", json={"password": PASSWORD, "code": codes[3]})
    assert r.status_code == 200 and r.json()["mfa_enabled"] is False
    assert login("bea@example.org").status_code == 200
    assert login("bea@example.org", codes[4]).status_code == 200  # code ignored, 2FA off
    assert [m.subject for m in mail.OUTBOX] == ["Zwei-Faktor-Anmeldung ausgeschaltet"]
    with get_engine().connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM mfa_backup_codes")) == 0
    # Can be set up again from scratch.
    assert c.post("/auth/2fa/setup").status_code == 200


def test_disable_and_regenerate_are_rate_limited():
    c, _, _ = with_2fa("bea@example.org")
    body = {"password": "wrong-password", "code": "zzzzz-zzzzz"}
    statuses = [c.post("/auth/2fa/disable", json=body).status_code for _ in range(4)]
    statuses += [c.post("/auth/2fa/backup-codes", json=body).status_code for _ in range(2)]
    # One budget per user for enable, regenerate and disable: the 2FA enable used one.
    assert statuses == [400] * 4 + [429] * 2


def test_disable_without_2fa_is_refused():
    c = signed_in("bea@example.org")
    r = c.post("/auth/2fa/disable", json={"password": PASSWORD, "code": "123456"})
    assert r.status_code == 409


# --- Operator 2FA reset: two distinct, verified operators ---


@pytest.fixture
def operators(owner_engine):
    """Two enrolled operators (alice, bob). Returns their authenticators by name."""
    with Session(owner_engine) as db, db.begin():
        alice = admin.add_operator(db, "alice", None, ask=lambda _: "")
    alice_totp = pyotp.TOTP(alice)
    with Session(owner_engine) as db, db.begin():
        bob = admin.add_operator(db, "bob", "alice", ask=lambda _: code(alice_totp, -1))
    return {"alice": alice_totp, "bob": pyotp.TOTP(bob)}


def answers(*codes: str):
    it = iter(codes)
    return lambda _prompt: next(it)


def reset(argv, ask):
    return admin.main(["reset-2fa", *argv], ask=ask)


def test_operator_reset_turns_off_2fa_revokes_and_is_audited(owner_engine, operators):
    c, _, _ = with_2fa("bea@example.org")
    mail.OUTBOX.clear()
    argv = ["Bea@example.org", "--ticket", "SUP-1", "--operator", "alice", "--approved-by", "bob"]
    assert reset(argv, answers(code(operators["alice"]), code(operators["bob"]))) == 0
    assert c.get("/auth/me").status_code == 401  # session ended
    assert login("bea@example.org").status_code == 200  # no second factor any more
    assert [m.subject for m in mail.OUTBOX] == ["Zwei-Faktor-Anmeldung zurückgesetzt"]
    with owner_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT actor_user_id, diff FROM audit_events "
                "WHERE action = 'mfa_reset_by_operator'"
            )
        ).one()
    diff = row[1]
    assert row[0] is None
    assert (diff["ticket"], diff["operator"], diff["approved_by"]) == ("SUP-1", "alice", "bob")
    assert "@" in diff["server_account"]


def test_operator_reset_refused_without_two_distinct_valid_operators(operators):
    with_2fa("bea@example.org")
    a, b = operators["alice"], operators["bob"]
    base = ["bea@example.org", "--ticket", "SUP-2"]
    # Same person twice.
    assert reset([*base, "--operator", "alice", "--approved-by", "alice"], answers()) == 1
    # Unknown approver.
    assert reset([*base, "--operator", "alice", "--approved-by", "mallory"], answers()) == 1
    # Wrong code for the approver (alice's code typed for bob).
    assert (
        reset([*base, "--operator", "alice", "--approved-by", "bob"], answers(code(a), code(a)))
        == 1
    )
    # Malformed ticket.
    bad = ["bea@example.org", "--ticket", "whatever", "--operator", "alice", "--approved-by", "bob"]
    assert reset(bad, answers(code(a), code(b))) == 1
    # Nothing changed: 2FA still on.
    assert login("bea@example.org").json()["detail"] == "mfa_required"


def test_operator_code_cannot_be_replayed(operators):
    with_2fa("bea@example.org")
    with_2fa("carl@example.org")
    a, b = code(operators["alice"]), code(operators["bob"])
    argv = ["--ticket", "SUP-3", "--operator", "alice", "--approved-by", "bob"]
    assert reset(["bea@example.org", *argv], answers(a, b)) == 0
    assert reset(["carl@example.org", *argv], answers(a, b)) == 1
    assert login("carl@example.org").json()["detail"] == "mfa_required"


def test_deactivated_operator_cannot_approve(owner_engine, operators):
    with_2fa("bea@example.org")
    with Session(owner_engine) as db, db.begin():
        admin.deactivate_operator(db, "bob", "alice", ask=lambda _: code(operators["alice"]))
    argv = ["bea@example.org", "--ticket", "SUP-4", "--operator", "alice", "--approved-by", "bob"]
    assert reset(argv, answers(code(operators["alice"], 1), code(operators["bob"]))) == 1


def test_operator_reset_needs_account_with_2fa_and_ticket(operators):
    signed_in("carl@example.org")
    with pytest.raises(SystemExit):
        admin.main(["reset-2fa", "carl@example.org", "--operator", "alice", "--approved-by", "bob"])
    argv = ["--ticket", "SUP-5", "--operator", "alice", "--approved-by", "bob"]
    a, b = operators["alice"], operators["bob"]
    assert reset(["carl@example.org", *argv], answers(code(a), code(b))) == 1
    assert reset(["nobody@example.org", *argv], answers(code(a, 1), code(b, 1))) == 1


def test_adding_an_operator_needs_an_existing_operators_code(owner_engine, operators):
    with Session(owner_engine) as db, db.begin(), pytest.raises(admin.AdminError):
        admin.add_operator(db, "carol", None, ask=lambda _: "")
    with Session(owner_engine) as db, db.begin(), pytest.raises(admin.AdminError):
        admin.add_operator(db, "carol", "alice", ask=lambda _: "000000")
    with owner_engine.connect() as conn:
        actions = conn.scalars(
            text("SELECT action FROM audit_events WHERE entity = 'support_operator' ORDER BY id")
        ).all()
    assert actions == ["support_operator_bootstrapped", "support_operator_added"]


def test_api_role_cannot_create_or_change_operators():
    with get_engine().begin() as conn, pytest.raises(Exception, match="permission denied"):
        conn.execute(
            text("INSERT INTO support_operators (name, totp_secret_enc) VALUES ('eve', 'x')")
        )
    with get_engine().begin() as conn, pytest.raises(Exception, match="permission denied"):
        conn.execute(text("UPDATE support_operators SET active = true"))


def test_operator_reset_is_not_reachable_over_http():
    paths = new_client().get("/openapi.json").json()["paths"]
    assert paths and not any("reset-2fa" in p or "admin" in p for p in paths)


# --- Permissions that need 2FA (decision D6) ---


@pytest.fixture
def audit_needs_2fa(monkeypatch):
    """No permission needs 2FA yet (the HR ones come later); test the rule with audit.read."""
    monkeypatch.setattr(permissions, "MFA_REQUIRED", frozenset({Perm.AUDIT_READ}))


def test_permission_needing_2fa_is_inactive_without_2fa(audit_needs_2fa):
    c = signed_in("owner@example.org")
    create_org(c)
    r = c.get("/org/audit-events")
    assert r.status_code == 403 and r.json()["detail"] == "mfa_required_for:audit.read"
    session = c.get("/org/me").json()
    assert "audit.read" not in session["permissions"]
    assert session["mfa_pending_permissions"] == ["audit.read"]
    # Other permissions of the same role are unaffected.
    assert c.get("/org/departments").status_code == 200


def test_permission_needing_2fa_works_with_2fa(audit_needs_2fa):
    c, _, _ = with_2fa("owner@example.org")
    create_org(c)
    assert c.get("/org/audit-events").status_code == 200
    session = c.get("/org/me").json()
    assert "audit.read" in session["permissions"] and session["mfa_pending_permissions"] == []


def test_holder_without_2fa_can_grant_a_permission_needing_2fa(audit_needs_2fa):
    """3.2 rule: you may grant what your role holds, even if it is 2FA-pending for you.

    The receiver still cannot use it until they set up 2FA themselves.
    """
    c = signed_in("owner@example.org")
    create_org(c)
    r = c.post(
        "/org/roles",
        json={"name": "Prüfer", "permissions": ["audit.read"], "member_scope": "all"},
    )
    assert r.status_code == 201, r.text
    staff = add_user(c, "pruefer@example.org", r.json()["key"])
    assert staff.get("/org/audit-events").status_code == 403
    assert staff.get("/org/me").json()["mfa_pending_permissions"] == ["audit.read"]


def test_non_holder_cannot_grant_a_permission_needing_2fa(audit_needs_2fa):
    owner = signed_in("owner@example.org")
    create_org(owner)
    roles = owner.post(
        "/org/roles",
        json={"name": "Rollenpflege", "permissions": ["roles.manage"], "member_scope": "all"},
    ).json()
    admin = add_user(owner, "roles@example.org", roles["key"])
    r = admin.post(
        "/org/roles",
        json={"name": "Prüfer", "permissions": ["audit.read"], "member_scope": "all"},
    )
    assert r.status_code == 403


def test_switching_2fa_off_deactivates_the_permission_at_once(audit_needs_2fa):
    c, totp, _ = with_2fa("owner@example.org")
    create_org(c)
    assert c.get("/org/audit-events").status_code == 200
    r = c.post("/auth/2fa/disable", json={"password": PASSWORD, "code": code(totp)})
    assert r.status_code == 200
    assert c.get("/org/audit-events").status_code == 403


def test_exactly_the_hr_pay_payroll_and_health_permissions_need_2fa():
    """Guard: changing this set is a deliberate security change that must update this test."""
    assert permissions.MFA_REQUIRED == frozenset(
        {Perm.HR_PAY_READ, Perm.HR_PAY_MANAGE, Perm.HR_PAYROLL_DATA, Perm.HR_HEALTH}
    )
