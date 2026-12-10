from tests.helpers import create_org, signed_in


def test_create_org_makes_creator_vorstand_and_seeds_roles():
    c = signed_in("vorstand@example.org", "Vera Vorstand")
    org_id = create_org(c)
    orgs = c.get("/orgs").json()
    assert [(o["org"]["id"], o["role_key"]) for o in orgs] == [(org_id, "vorstand")]
    roles = {r["key"]: r for r in c.get("/org/roles").json()}
    assert set(roles) == {"vorstand", "kassenwart", "abteilungsleitung", "mitarbeiter"}
    assert "org.manage" in roles["vorstand"]["permissions"]
    assert "org.manage" not in roles["kassenwart"]["permissions"]


def test_update_org_and_validation():
    c = signed_in("v2@example.org")
    create_org(c)
    r = c.patch(
        "/org", json={"creditor_id": "DE98ZZZ09999999999", "enabled_modules": ["members", "sepa"]}
    )
    assert r.status_code == 200
    assert r.json()["enabled_modules"] == ["members", "sepa"]
    assert c.patch("/org", json={"legal_form": "aktiengesellschaft"}).status_code == 422
    assert c.patch("/org", json={"fiscal_year_start_month": 13}).status_code == 422


def test_add_user_with_role_and_permission_enforced():
    owner = signed_in("owner@example.org", "Olga")
    org_id = create_org(owner)
    staff = signed_in("staff@example.org", "Stefan")

    r = owner.post("/org/users", json={"email": "staff@example.org", "role_key": "mitarbeiter"})
    assert r.status_code == 201
    staff.headers["X-Org-Id"] = org_id

    # Mitarbeiter can read departments but not change the organisation or manage users.
    assert staff.get("/org/departments").status_code == 200
    assert staff.patch("/org", json={"name": "Hijacked"}).status_code == 403
    assert staff.post("/org/departments", json={"name": "Fussball"}).status_code == 403
    assert (
        staff.post(
            "/org/users", json={"email": "owner@example.org", "role_key": "vorstand"}
        ).status_code
        == 403
    )
    assert staff.get("/org/audit-events").status_code == 403


def test_unknown_user_and_unknown_role():
    owner = signed_in("o3@example.org")
    create_org(owner)
    assert (
        owner.post(
            "/org/users", json={"email": "ghost@example.org", "role_key": "mitarbeiter"}
        ).status_code
        == 404
    )
    signed_in("real@example.org")
    assert (
        owner.post(
            "/org/users", json={"email": "real@example.org", "role_key": "kaiser"}
        ).status_code
        == 422
    )


def test_last_vorstand_cannot_be_demoted_or_suspended():
    owner = signed_in("solo@example.org")
    create_org(owner)
    me = owner.get("/org/users").json()[0]
    r = owner.patch(f"/org/users/{me['membership_id']}", json={"role_key": "mitarbeiter"})
    assert r.status_code == 409 and r.json()["detail"] == "last_owner"
    r = owner.patch(f"/org/users/{me['membership_id']}", json={"status": "suspended"})
    assert r.status_code == 409


def test_suspended_user_loses_access():
    owner = signed_in("o4@example.org")
    org_id = create_org(owner)
    staff = signed_in("s4@example.org")
    m = owner.post("/org/users", json={"email": "s4@example.org", "role_key": "kassenwart"}).json()
    staff.headers["X-Org-Id"] = org_id
    assert staff.get("/org").status_code == 200
    owner.patch(f"/org/users/{m['membership_id']}", json={"status": "suspended"})
    assert staff.get("/org").status_code == 403


def test_departments_tree_and_archive():
    c = signed_in("dep@example.org")
    create_org(c)
    football = c.post("/org/departments", json={"name": "Fussball"}).json()
    youth = c.post("/org/departments", json={"name": "Jugend", "parent_id": football["id"]})
    assert youth.status_code == 201 and youth.json()["parent_id"] == football["id"]
    c.patch(f"/org/departments/{football['id']}", json={"archived": True})
    names = [d["name"] for d in c.get("/org/departments").json()]
    assert names == ["Jugend"]
    all_names = [d["name"] for d in c.get("/org/departments?include_archived=true").json()]
    assert sorted(all_names) == ["Fussball", "Jugend"]


def test_audit_log_records_changes():
    c = signed_in("aud@example.org")
    create_org(c)
    c.post("/org/departments", json={"name": "Tennis"})
    c.patch("/org", json={"name": "TSV Neu e.V."})
    actions = [(e["entity"], e["action"]) for e in c.get("/org/audit-events").json()]
    assert ("organization", "update") in actions
    assert ("department", "create") in actions
    assert ("organization", "create") in actions
