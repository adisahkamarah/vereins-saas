"""Department-scoped member access (increment 2.3, decision D7).

A role with member_scope "own_departments" only sees and changes members of the user's
departments and their sub-departments. Nothing may leak through lists, totals, search,
filters, ids or writes.
"""

import pytest

from tests.helpers import add_user, create_org, signed_in


def user_id(owner, email):
    return next(u["membership_id"] for u in owner.get("/org/users").json() if u["email"] == email)


def assign(owner, email, deps):
    r = owner.put(f"/org/users/{user_id(owner, email)}/departments", json={"department_ids": deps})
    assert r.status_code == 200, r.text
    return r.json()


def member(c, last, deps, **kw):
    r = c.post(
        "/org/members", json={"first_name": "X", "last_name": last, "department_ids": deps, **kw}
    )
    assert r.status_code == 201, r.text
    return r.json()


def lastnames(r):
    return sorted(i["last_name"] for i in r.json()["items"])


@pytest.fixture
def club():
    owner = signed_in("vorstand@club.de")
    create_org(owner)
    fb = owner.post("/org/departments", json={"name": "Fußball"}).json()["id"]
    fbj = owner.post("/org/departments", json={"name": "Fußball Jugend", "parent_id": fb}).json()[
        "id"
    ]
    hb = owner.post("/org/departments", json={"name": "Handball"}).json()["id"]
    m = {
        "fb": member(owner, "Fussballer", [fb]),
        "fbj": member(owner, "Jugendspieler", [fbj]),
        "hb": member(owner, "Handballer", [hb]),
        "both": member(owner, "Doppel", [fb, hb]),
        "none": member(owner, "Ohne", []),
    }
    leiter = add_user(owner, "leitung@club.de", "abteilungsleitung")
    assign(owner, "leitung@club.de", [fb])
    return owner, leiter, {"fb": fb, "fbj": fbj, "hb": hb}, m


@pytest.fixture
def scoped_manager(club):
    """A custom role that may manage members, but only in its own departments."""
    owner, _leiter, deps, m = club
    r = owner.post(
        "/org/roles",
        json={
            "name": "Spartenverwaltung",
            "permissions": ["members.read", "members.manage", "departments.read"],
            "member_scope": "own_departments",
        },
    )
    assert r.status_code == 201, r.text
    mgr = add_user(owner, "sparte@club.de", r.json()["key"])
    assign(owner, "sparte@club.de", [deps["fb"]])
    return owner, mgr, deps, m


# --- Reading ---------------------------------------------------------------------------


def test_owner_sees_everyone(club):
    owner, _l, _d, _m = club
    assert owner.get("/org/members").json()["total"] == 5


def test_scoped_user_sees_own_departments_including_sub_departments(club):
    _o, leiter, _d, _m = club
    r = leiter.get("/org/members")
    assert lastnames(r) == ["Doppel", "Fussballer", "Jugendspieler"]
    assert r.json()["total"] == 3


def test_scope_cannot_be_bypassed_by_search_filters_or_archived(club):
    _o, leiter, deps, _m = club
    assert leiter.get("/org/members", params={"q": "Handballer"}).json()["total"] == 0
    assert leiter.get("/org/members", params={"q": "Ohne"}).json()["total"] == 0
    r = leiter.get("/org/members", params={"department_id": deps["hb"]})
    assert lastnames(r) == ["Doppel"]  # only the member who is also in Fußball
    r = leiter.get("/org/members", params={"include_archived": True, "status": "aktiv"})
    assert r.json()["total"] == 3


def test_members_outside_scope_are_not_found_by_id(club):
    _o, leiter, _d, m = club
    assert leiter.get(f"/org/members/{m['fb']['id']}").status_code == 200
    for key in ("hb", "none"):
        r = leiter.get(f"/org/members/{m[key]['id']}")
        assert r.status_code == 404 and r.json()["detail"] == "not_found"


def test_user_without_departments_sees_no_members(club):
    owner, _l, _d, _m = club
    other = add_user(owner, "leer@club.de", "abteilungsleitung")
    assert other.get("/org/members").json() == {"items": [], "total": 0, "page": 1, "page_size": 25}


def test_removing_a_users_department_removes_access(club):
    owner, leiter, deps, m = club
    assign(owner, "leitung@club.de", [deps["hb"]])
    assert lastnames(leiter.get("/org/members")) == ["Doppel", "Handballer"]
    assert leiter.get(f"/org/members/{m['fb']['id']}").status_code == 404


def test_list_shows_department_names(club):
    owner, _l, _d, _m = club
    items = {i["last_name"]: i for i in owner.get("/org/members").json()["items"]}
    assert items["Doppel"]["department_names"] == ["Fußball", "Handball"]
    assert items["Ohne"]["department_names"] == []


# --- Writing ---------------------------------------------------------------------------


def test_scoped_manager_must_put_new_members_in_own_departments(scoped_manager):
    _o, mgr, deps, _m = scoped_manager
    r = mgr.post("/org/members", json={"first_name": "A", "last_name": "B"})
    assert r.status_code == 422 and r.json()["detail"] == "member_would_leave_scope"
    r = mgr.post(
        "/org/members", json={"first_name": "A", "last_name": "B", "department_ids": [deps["hb"]]}
    )
    assert r.status_code == 403 and r.json()["detail"] == "department_out_of_scope"
    created = member(mgr, "Neu", [deps["fbj"]])  # sub-department is in scope
    assert [d["name"] for d in created["departments"]] == ["Fußball Jugend"]


def test_scoped_manager_cannot_change_members_outside_scope(scoped_manager):
    _o, mgr, _d, m = scoped_manager
    hb = m["hb"]["id"]
    assert mgr.patch(f"/org/members/{hb}", json={"city": "X"}).status_code == 404
    assert mgr.post(f"/org/members/{hb}/status", json={"status": "ruhend"}).status_code == 404
    assert mgr.post(f"/org/members/{hb}/archive").status_code == 404


def test_scoped_manager_keeps_departments_they_cannot_see(scoped_manager):
    owner, mgr, deps, m = scoped_manager
    both = m["both"]["id"]
    r = mgr.patch(f"/org/members/{both}", json={"department_ids": [deps["fbj"]]})
    assert r.status_code == 200, r.text
    assert sorted(d["name"] for d in r.json()["departments"]) == ["Fußball Jugend", "Handball"]
    r = mgr.patch(f"/org/members/{both}", json={"department_ids": []})
    assert r.status_code == 422 and r.json()["detail"] == "member_would_leave_scope"
    r = mgr.patch(f"/org/members/{both}", json={"department_ids": [deps["fbj"], deps["hb"]]})
    assert r.status_code == 403
    assert len(owner.get(f"/org/members/{both}").json()["departments"]) == 2


def test_unscoped_manager_sets_departments_freely(club):
    owner, _l, deps, m = club
    r = owner.patch(f"/org/members/{m['both']['id']}", json={"department_ids": []})
    assert r.json()["departments"] == []
    r = owner.patch(f"/org/members/{m['none']['id']}", json={"department_ids": [deps["hb"]]})
    assert [d["name"] for d in r.json()["departments"]] == ["Handball"]


def test_unknown_and_archived_departments_are_rejected(club):
    owner, _l, deps, _m = club
    owner.patch(f"/org/departments/{deps['hb']}", json={"archived": True})
    for dep in (deps["hb"], "00000000-0000-0000-0000-000000000000"):
        r = owner.post(
            "/org/members", json={"first_name": "A", "last_name": "B", "department_ids": [dep]}
        )
        assert r.status_code == 422 and r.json()["detail"] == "unknown_department"


def test_department_changes_are_audited_with_ids(club):
    owner, _l, deps, m = club
    owner.patch(f"/org/members/{m['none']['id']}", json={"department_ids": [deps["hb"]]})
    event = next(e for e in owner.get("/org/audit-events").json() if e["action"] == "update")
    assert event["diff"]["values"]["department_ids"] == {"before": [], "after": [deps["hb"]]}


# --- Who may hand out access -------------------------------------------------------------


def test_user_departments_need_users_manage(club):
    owner, leiter, deps, _m = club
    me = user_id(owner, "leitung@club.de")
    r = leiter.put(f"/org/users/{me}/departments", json={"department_ids": [deps["hb"]]})
    assert r.status_code == 403
    assert [
        u["department_ids"] for u in owner.get("/org/users").json() if u["membership_id"] == me
    ] == [[deps["fb"]]]


def test_scoped_admin_cannot_widen_access(club):
    owner, _l, deps, _m = club
    r = owner.post(
        "/org/roles",
        json={
            "name": "Spartenadmin",
            "permissions": [
                "members.read",
                "users.manage",
                "roles.read",
                "roles.manage",
                "departments.read",
            ],
            "member_scope": "own_departments",
        },
    )
    admin = add_user(owner, "admin@club.de", r.json()["key"])
    assign(owner, "admin@club.de", [deps["fb"]])
    me = user_id(owner, "admin@club.de")
    # Cannot change anyone's departments, including their own.
    r = admin.put(f"/org/users/{me}/departments", json={"department_ids": [deps["hb"]]})
    assert r.status_code == 403
    # Cannot create a role that sees all members.
    r = admin.post(
        "/org/roles", json={"name": "Alles", "permissions": ["members.read"], "member_scope": "all"}
    )
    assert r.status_code == 403 and r.json()["detail"] == "cannot_grant_unheld_permission"
    ok = admin.post(
        "/org/roles",
        json={
            "name": "Sparte lesen",
            "permissions": ["members.read"],
            "member_scope": "own_departments",
        },
    )
    assert ok.status_code == 201
    assert (
        admin.patch(f"/org/roles/{ok.json()['id']}", json={"member_scope": "all"}).status_code
        == 403
    )
    # A role without member permissions is not affected by the scope.
    assert (
        admin.post(
            "/org/invitations", json={"email": "x@club.de", "role_key": "mitarbeiter"}
        ).status_code
        == 201
    )


def test_system_roles_report_their_scope(club):
    owner, _l, _d, _m = club
    scopes = {r["key"]: r["member_scope"] for r in owner.get("/org/roles").json()}
    assert scopes["abteilungsleitung"] == "own_departments"
    assert scopes["vorstand"] == scopes["kassenwart"] == "all"


# --- Isolation -------------------------------------------------------------------------


def test_departments_of_another_club_cannot_be_used(club):
    owner, _l, deps, _m = club
    other = signed_in("b@club-b.de")
    create_org(other, "Club B e.V.")
    r = other.post(
        "/org/members", json={"first_name": "A", "last_name": "B", "department_ids": [deps["fb"]]}
    )
    assert r.status_code == 422
    my_id = other.get("/org/users").json()[0]["membership_id"]
    r = other.put(f"/org/users/{my_id}/departments", json={"department_ids": [deps["fb"]]})
    assert r.status_code == 422
    leiter_a = user_id(owner, "leitung@club.de")
    assert (
        other.put(f"/org/users/{leiter_a}/departments", json={"department_ids": []}).status_code
        == 404
    )


def test_session_reports_scope_for_the_interface(club):
    owner, leiter, deps, _m = club
    assert owner.get("/org/me").json()["scope_department_ids"] is None
    me = leiter.get("/org/me").json()
    assert me["member_scope"] == "own_departments"
    assert sorted(me["scope_department_ids"]) == sorted([deps["fb"], deps["fbj"]])
