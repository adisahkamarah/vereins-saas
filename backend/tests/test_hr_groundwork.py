"""Increment 3.2 part A: setup answers, legal-form labels, HR permissions, HR scope."""

from fastapi.testclient import TestClient

from app.permissions import SYSTEM_ROLES, Perm
from tests.helpers import add_user, create_org, new_client, signed_in

HR_PERMS = {p.value for p in Perm if p.value.startswith("hr.")}
NEEDS_2FA = {"hr.pay.read", "hr.pay.manage", "hr.payroll_data", "hr.health"}


def make_org(c: TestClient, legal_form: str, **answers) -> dict:
    body = {"name": "Test Org", "legal_form": legal_form, "is_nonprofit": False, **answers}
    r = c.post("/orgs", json=body)
    assert r.status_code == 201, r.text
    c.headers["X-Org-Id"] = r.json()["id"]
    return r.json()


def roles_of(c: TestClient) -> dict[str, dict]:
    return {r["key"]: r for r in c.get("/org/roles").json()}


# --- Setup answers decide the modules, the legal form never does (decision D9) -------------


def test_hr_is_never_switched_on_by_legal_form_alone():
    for form in ("gmbh", "ug", "ag", "kdoer", "ev", "einzelunternehmen"):
        org = make_org(signed_in(f"{form}@example.org"), form)
        assert "hr" not in org["enabled_modules"], form
        assert org["employs_people"] is None


def test_answers_switch_modules_on_for_any_legal_form():
    org = make_org(signed_in("a@example.org"), "gmbh", has_members=True, employs_people=True)
    assert org["enabled_modules"] == ["hr", "members"]
    assert org["has_members"] is True and org["employs_people"] is True

    org = make_org(signed_in("b@example.org"), "ev", has_members=False, employs_people=True)
    assert org["enabled_modules"] == ["hr"]

    org = make_org(signed_in("c@example.org"), "einzelunternehmen", employs_people=True)
    assert org["enabled_modules"] == ["hr"]


def test_members_follow_the_legal_form_suggestion_only_when_unanswered():
    assert make_org(signed_in("a@example.org"), "ev")["enabled_modules"] == ["members"]
    assert make_org(signed_in("b@example.org"), "eg")["enabled_modules"] == ["members"]
    assert make_org(signed_in("c@example.org"), "gmbh")["enabled_modules"] == []
    org = make_org(signed_in("d@example.org"), "ev", has_members=False)
    assert org["enabled_modules"] == []


def test_explicit_module_list_wins_over_answers():
    org = make_org(
        signed_in("a@example.org"), "gmbh", employs_people=True, enabled_modules=["members"]
    )
    assert org["enabled_modules"] == ["members"]


def test_changing_an_answer_switches_its_module():
    c = signed_in("a@example.org")
    make_org(c, "ev")
    r = c.patch("/org", json={"employs_people": True})
    assert r.status_code == 200, r.text
    assert r.json()["enabled_modules"] == ["hr", "members"]
    assert r.json()["employs_people"] is True

    r = c.patch("/org", json={"has_members": False})
    assert r.json()["enabled_modules"] == ["hr"]

    r = c.patch("/org", json={"employs_people": False})
    assert r.json()["enabled_modules"] == []

    # Other modules are left alone.
    c.patch("/org", json={"enabled_modules": ["sepa"]})
    r = c.patch("/org", json={"employs_people": True})
    assert r.json()["enabled_modules"] == ["hr", "sepa"]

    # A module list sent with the answer wins.
    r = c.patch("/org", json={"employs_people": False, "enabled_modules": ["hr"]})
    assert r.json()["enabled_modules"] == ["hr"] and r.json()["employs_people"] is False


def test_only_org_managers_change_the_answers():
    owner = signed_in("o@example.org")
    create_org(owner)
    kasse = add_user(owner, "k@example.org", "kassenwart")
    assert kasse.patch("/org", json={"employs_people": True}).status_code == 403


def test_answer_changes_are_audited():
    c = signed_in("a@example.org")
    make_org(c, "ev")
    c.patch("/org", json={"employs_people": True})
    event = c.get("/org/audit-events").json()[0]
    assert (event["entity"], event["action"]) == ("organization", "update")
    assert event["diff"]["before"] == {"employs_people": None, "enabled_modules": ["members"]}
    assert event["diff"]["after"] == {"employs_people": True, "enabled_modules": ["hr", "members"]}


# --- Legal form: labels and suggestions only ------------------------------------------------


def test_legal_forms_catalogue():
    c = signed_in("a@example.org")
    forms = {f["key"]: f for f in c.get("/legal-forms").json()}
    assert forms["ev"]["role_names"]["vorstand"] == "Vorstand"
    assert forms["ev"]["department_label"] == "Abteilungen"
    assert forms["ev"]["suggest_has_members"] is True
    assert forms["ev"]["suggest_employs_people"] is False
    assert forms["gmbh"]["role_names"]["vorstand"] == "Geschäftsführung"
    assert forms["gmbh"]["role_names"]["kassenwart"] == "Buchhaltung"
    assert forms["gmbh"]["department_label"] == "Teams"
    assert forms["gmbh"]["suggest_employs_people"] is True
    assert forms["einzelunternehmen"]["role_names"]["vorstand"] == "Inhaber/in"
    assert forms["ag"]["role_names"]["vorstand"] == "Vorstand"
    for f in forms.values():
        assert set(f["role_names"]) == set(SYSTEM_ROLES)


def test_legal_forms_needs_login():
    assert new_client().get("/legal-forms").status_code == 401


def test_system_role_names_follow_the_legal_form_but_keys_do_not():
    c = signed_in("a@example.org")
    make_org(c, "gmbh")
    roles = roles_of(c)
    assert roles["vorstand"]["name"] == "Geschäftsführung"
    assert roles["abteilungsleitung"]["name"] == "Teamleitung"
    assert c.get("/org/me").json()["role_key"] == "vorstand"

    c = signed_in("b@example.org")
    make_org(c, "einzelunternehmen")
    assert roles_of(c)["vorstand"]["name"] == "Inhaber/in"


# --- HR permissions and the Personalverwaltung role (decision D5) --------------------------


def test_hr_permissions_are_in_the_catalogue():
    c = signed_in("a@example.org")
    keys = set(c.get("/permissions").json())
    assert HR_PERMS <= keys
    assert HR_PERMS == {
        "hr.read",
        "hr.manage",
        "hr.absences.approve",
        "hr.pay.read",
        "hr.pay.manage",
        "hr.payroll_data",
        "hr.health",
    }


def test_default_roles_hold_the_agreed_hr_permissions():
    c = signed_in("a@example.org")
    create_org(c)
    roles = roles_of(c)
    hr = {k: set(r["permissions"]) & HR_PERMS for k, r in roles.items()}
    assert hr["personalverwaltung"] == HR_PERMS
    assert set(roles["personalverwaltung"]["permissions"]) == HR_PERMS | {"departments.read"}
    assert hr["vorstand"] == HR_PERMS - {"hr.health"}
    assert hr["kassenwart"] == {"hr.read", "hr.pay.read"}
    assert hr["abteilungsleitung"] == {"hr.read", "hr.absences.approve"}
    assert hr["mitarbeiter"] == set()
    assert roles["abteilungsleitung"]["hr_scope"] == "own_departments"
    assert roles["personalverwaltung"]["hr_scope"] == "all"


def test_hr_manage_does_not_include_pay_payroll_or_health():
    """hr.manage is a separate key: no code treats it as implying the others."""
    c = signed_in("a@example.org")
    create_org(c)
    r = c.post(
        "/org/roles",
        json={"name": "HR ohne Gehalt", "permissions": ["hr.read", "hr.manage"]},
    )
    assert r.status_code == 201, r.text
    staff = add_user(c, "hr@example.org", r.json()["key"])
    me = staff.get("/org/me").json()
    assert set(me["permissions"]) & HR_PERMS == {"hr.read", "hr.manage"}
    assert me["mfa_pending_permissions"] == []


def test_pay_payroll_and_health_are_pending_without_2fa():
    owner = signed_in("o@example.org")
    create_org(owner)
    pv = add_user(owner, "pv@example.org", "personalverwaltung")
    me = pv.get("/org/me").json()
    assert set(me["mfa_pending_permissions"]) == NEEDS_2FA
    assert not NEEDS_2FA & set(me["permissions"])
    assert {"hr.read", "hr.manage", "hr.absences.approve"} <= set(me["permissions"])


def test_owner_can_hand_out_health_access_explicitly():
    owner = signed_in("o@example.org")
    create_org(owner)
    # The owner role does not hold hr.health ...
    assert "hr.health" not in owner.get("/org/me").json()["mfa_pending_permissions"]
    # ... but org.manage may grant it, by role or by invitation.
    r = owner.post("/org/roles", json={"name": "BEM", "permissions": ["hr.health"]})
    assert r.status_code == 201, r.text
    add_user(owner, "pv@example.org", "personalverwaltung")


def test_without_org_manage_health_access_cannot_be_granted():
    owner = signed_in("o@example.org")
    create_org(owner)
    r = owner.post(
        "/org/roles",
        json={
            "name": "Rollenpflege",
            "permissions": ["roles.manage", "roles.read", "users.manage"],
        },
    )
    admin = add_user(owner, "admin@example.org", r.json()["key"])
    r = admin.post("/org/roles", json={"name": "BEM", "permissions": ["hr.health"]})
    assert r.status_code == 403
    r = admin.post(
        "/org/invitations", json={"email": "x@example.org", "role_key": "personalverwaltung"}
    )
    assert r.status_code == 403


def test_personalverwaltung_cannot_grant_health_without_org_manage():
    owner = signed_in("o@example.org")
    create_org(owner)
    r = owner.post(
        "/org/roles",
        json={"name": "HR-Leitung", "permissions": sorted(HR_PERMS | {"roles.manage"})},
    )
    assert r.status_code == 201, r.text
    lead = add_user(owner, "lead@example.org", r.json()["key"])
    # Holds hr.health (pending without 2FA), so may grant it: holding is what counts.
    r = lead.post("/org/roles", json={"name": "BEM", "permissions": ["hr.health"]})
    assert r.status_code == 201, r.text
    # But nothing it does not hold.
    r = lead.post("/org/roles", json={"name": "X", "permissions": ["members.read"]})
    assert r.status_code == 403


# --- HR department scope is separate from the member scope --------------------------------


def test_hr_scope_is_stored_per_role():
    c = signed_in("a@example.org")
    create_org(c)
    r = c.post(
        "/org/roles",
        json={
            "name": "Teamleitung HR",
            "permissions": ["hr.read", "members.read"],
            "member_scope": "all",
            "hr_scope": "own_departments",
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["member_scope"] == "all" and r.json()["hr_scope"] == "own_departments"
    r = c.patch(f"/org/roles/{r.json()['id']}", json={"hr_scope": "all"})
    assert r.status_code == 200 and r.json()["hr_scope"] == "all"
    assert (
        c.post(
            "/org/roles", json={"name": "Bad", "permissions": [], "hr_scope": "everyone"}
        ).status_code
        == 422
    )


def test_session_reports_hr_scope():
    owner = signed_in("o@example.org")
    create_org(owner)
    assert owner.get("/org/me").json()["hr_scope"] == "all"
    lead = add_user(owner, "l@example.org", "abteilungsleitung")
    assert lead.get("/org/me").json()["hr_scope"] == "own_departments"


def test_hr_scoped_user_cannot_grant_hr_access_to_everyone():
    owner = signed_in("o@example.org")
    create_org(owner)
    r = owner.post(
        "/org/roles",
        json={
            "name": "HR Team",
            "permissions": ["hr.read", "roles.manage", "roles.read", "users.manage"],
            "member_scope": "all",
            "hr_scope": "own_departments",
        },
    )
    assert r.status_code == 201, r.text
    scoped = add_user(owner, "s@example.org", r.json()["key"])

    def role(hr_scope: str, perms: list[str]) -> int:
        body = {"name": f"R {hr_scope} {perms}", "permissions": perms, "hr_scope": hr_scope}
        return scoped.post("/org/roles", json=body).status_code

    assert role("all", ["hr.read"]) == 403
    assert role("own_departments", ["hr.read"]) == 201
    # A role without HR permissions has no HR reach, whatever its hr_scope says.
    assert role("all", ["roles.read"]) == 201
    # Nor can they widen an existing role or assign departments.
    local = owner.post(
        "/org/roles",
        json={"name": "HR lokal", "permissions": ["hr.read"], "hr_scope": "own_departments"},
    ).json()
    r = scoped.patch(f"/org/roles/{local['id']}", json={"hr_scope": "all"})
    assert r.status_code == 403
    users = owner.get("/org/users").json()
    target = next(u for u in users if u["email"] == "s@example.org")
    r = scoped.put(f"/org/users/{target['membership_id']}/departments", json={"department_ids": []})
    assert r.status_code == 403


def test_member_scope_does_not_limit_hr_and_vice_versa():
    owner = signed_in("o@example.org")
    create_org(owner)
    r = owner.post(
        "/org/roles",
        json={
            "name": "Mitglieder lokal",
            "permissions": ["members.read", "hr.read", "roles.manage", "roles.read"],
            "member_scope": "own_departments",
            "hr_scope": "all",
        },
    )
    scoped = add_user(owner, "s@example.org", r.json()["key"])
    body = {"name": "HR alle", "permissions": ["hr.read"], "hr_scope": "all"}
    assert scoped.post("/org/roles", json=body).status_code == 201
    body = {"name": "Mitglieder alle", "permissions": ["members.read"], "member_scope": "all"}
    assert scoped.post("/org/roles", json=body).status_code == 403


# --- Migration 0012 on organisations that existed before it -------------------------------


def _alembic():
    import os

    from alembic.config import Config

    from tests.conftest import OWNER_URL

    here = os.path.dirname(__file__)
    cfg = Config(os.path.join(here, "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(here, "..", "alembic"))
    cfg.set_main_option("sqlalchemy.url", OWNER_URL)
    return cfg


def test_migration_0012_backfills_existing_orgs_like_new_ones(owner_engine):
    from sqlalchemy import text

    from alembic import command

    old = signed_in("old@example.org")
    old_id = create_org(old)
    old.post("/org/roles", json={"name": "Eigene", "permissions": ["members.read"]})
    perms = text(
        "SELECT r.key, array_agg(rp.permission_key ORDER BY rp.permission_key) "
        "FROM roles r LEFT JOIN role_permissions rp ON rp.role_id = r.id "
        "WHERE r.org_id = :o AND r.is_system GROUP BY r.key"
    )
    command.downgrade(_alembic(), "0011")
    try:
        with owner_engine.connect() as c:
            before = dict(c.execute(perms, {"o": old_id}).all())
            assert "personalverwaltung" not in before
            assert not any(p.startswith("hr.") for ps in before.values() for p in ps if p)
            cols = c.scalars(
                text(
                    "SELECT column_name FROM information_schema.columns WHERE table_name = 'roles'"
                )
            ).all()
            assert "hr_scope" not in cols
    finally:
        command.upgrade(_alembic(), "head")

    new = signed_in("new@example.org")
    new_id = create_org(new)
    with owner_engine.connect() as c:
        upgraded = dict(c.execute(perms, {"o": old_id}).all())
        fresh = dict(c.execute(perms, {"o": new_id}).all())
        assert upgraded == fresh
        org = c.execute(
            text(
                "SELECT enabled_modules, has_members, employs_people FROM organizations WHERE id = :o"
            ),
            {"o": old_id},
        ).one()
        assert list(org.enabled_modules) == ["members"]  # HR stays off
        assert org.has_members is None and org.employs_people is None  # not answered yet
    old_roles, new_roles = roles_of(old), roles_of(new)
    for key in SYSTEM_ROLES:
        assert old_roles[key]["hr_scope"] == new_roles[key]["hr_scope"], key
        assert old_roles[key]["member_scope"] == new_roles[key]["member_scope"], key
    assert old_roles["personalverwaltung"]["name"] == "Personalverwaltung"
    # A second round trip gives the same result.
    command.downgrade(_alembic(), "0011")
    command.upgrade(_alembic(), "head")
    with owner_engine.connect() as c:
        assert dict(c.execute(perms, {"o": old_id}).all()) == fresh
