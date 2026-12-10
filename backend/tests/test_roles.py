from tests.helpers import create_org, signed_in


def test_org_me_and_dashboard():
    c = signed_in("me@example.org")
    create_org(c)
    me = c.get("/org/me").json()
    assert me["role_key"] == "vorstand" and "roles.manage" in me["permissions"]
    dash = c.get("/org/dashboard").json()
    assert dash["active_users"] == 1 and dash["roles"] == 4
    assert dash["recent_activity"][0]["entity"] == "organization"


def test_dashboard_hides_activity_without_audit_permission():
    owner = signed_in("o@example.org")
    org_id = create_org(owner)
    staff = signed_in("s@example.org")
    owner.post("/org/users", json={"email": "s@example.org", "role_key": "mitarbeiter"})
    staff.headers["X-Org-Id"] = org_id
    assert staff.get("/org/dashboard").json()["recent_activity"] is None


def test_custom_role_lifecycle():
    c = signed_in("r@example.org")
    create_org(c)
    r = c.post(
        "/org/roles",
        json={
            "name": "Übungsleiter-Koordination",
            "permissions": ["members.read", "departments.read"],
        },
    )
    assert r.status_code == 201, r.text
    role = r.json()
    assert role["key"] == "custom_uebungsleiter_koordination" and not role["is_system"]
    r = c.patch(f"/org/roles/{role['id']}", json={"permissions": ["members.read"]})
    assert r.json()["permissions"] == ["members.read"]
    signed_in("x@example.org")
    m = c.post("/org/users", json={"email": "x@example.org", "role_key": role["key"]}).json()
    assert c.delete(f"/org/roles/{role['id']}").status_code == 409
    c.patch(f"/org/users/{m['membership_id']}", json={"role_key": "mitarbeiter"})
    assert c.delete(f"/org/roles/{role['id']}").status_code == 204


def test_system_roles_are_read_only_and_unknown_permissions_rejected():
    c = signed_in("sys@example.org")
    create_org(c)
    vorstand = next(r for r in c.get("/org/roles").json() if r["key"] == "vorstand")
    assert c.patch(f"/org/roles/{vorstand['id']}", json={"name": "X"}).status_code == 409
    assert c.delete(f"/org/roles/{vorstand['id']}").status_code == 409
    r = c.post("/org/roles", json={"name": "Bad", "permissions": ["root.everything"]})
    assert r.status_code == 422


def test_kassenwart_cannot_manage_roles():
    owner = signed_in("o2@example.org")
    org_id = create_org(owner)
    kw = signed_in("kw@example.org")
    owner.post("/org/users", json={"email": "kw@example.org", "role_key": "kassenwart"})
    kw.headers["X-Org-Id"] = org_id
    assert kw.get("/org/roles").status_code == 200
    r = kw.post("/org/roles", json={"name": "Superuser", "permissions": ["org.manage"]})
    assert r.status_code == 403


def test_cannot_grant_permission_you_do_not_hold():
    owner = signed_in("o3@example.org")
    org_id = create_org(owner)
    lead = owner.post(
        "/org/roles", json={"name": "Rollenpflege", "permissions": ["roles.manage", "roles.read"]}
    ).json()
    rm = signed_in("rm@example.org")
    owner.post("/org/users", json={"email": "rm@example.org", "role_key": lead["key"]})
    rm.headers["X-Org-Id"] = org_id
    r = rm.post("/org/roles", json={"name": "Escalate", "permissions": ["org.manage"]})
    assert r.status_code == 403 and r.json()["detail"] == "cannot_grant_unheld_permission"
    r = rm.post("/org/roles", json={"name": "Lesen", "permissions": ["roles.read"]})
    assert r.status_code == 201


def test_permission_catalogue():
    c = signed_in("cat@example.org")
    assert "roles.manage" in c.get("/permissions").json()
