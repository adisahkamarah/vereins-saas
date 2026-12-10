"""Members module (increment 2.1): categories, members, status workflow, permissions,
module switch and tenant isolation."""

from datetime import date, timedelta

import pytest
from sqlalchemy import text

from tests.helpers import add_user, create_org, signed_in


@pytest.fixture
def owner():
    c = signed_in("vorstand@club.de", "Vera Vorstand")
    create_org(c)
    return c


def new_member(c, **kw):
    body = {"first_name": "Max", "last_name": "Mustermann", **kw}
    r = c.post("/org/members", json=body)
    assert r.status_code == 201, r.text
    return r.json()


# --- Creating and reading --------------------------------------------------------------


def test_create_member_with_all_fields(owner):
    cat = owner.post("/org/membership-categories", json={"name": "Erwachsene"}).json()
    m = new_member(
        owner,
        salutation="Herr",
        birth_date="1980-05-17",
        email="Max@Example.DE",
        phone="+49 30 1234567",
        street="Hauptstraße 1",
        postal_code="10115",
        city="Berlin",
        category_id=cat["id"],
        entry_date="2020-01-01",
        notes="Gründungsmitglied",
    )
    assert m["email"] == "max@example.de"
    assert m["category_name"] == "Erwachsene"
    assert m["status"] == "aktiv"
    assert m["member_number"] == "1"
    assert owner.get(f"/org/members/{m['id']}").json() == m


def test_whitespace_is_trimmed_and_empty_optional_fields_become_null(owner):
    m = new_member(owner, first_name="  Anna ", last_name=" Beispiel  ", city="  ", email="")
    assert (m["first_name"], m["last_name"], m["city"], m["email"]) == (
        "Anna",
        "Beispiel",
        None,
        None,
    )


def test_active_member_without_entry_date_gets_today(owner):
    assert new_member(owner)["entry_date"] == date.today().isoformat()
    assert new_member(owner, status="antrag")["entry_date"] is None


@pytest.mark.parametrize(
    "bad",
    [
        {"first_name": ""},
        {"last_name": "   "},
        {"email": "not-an-email"},
        {"postal_code": "1234"},
        {"birth_date": (date.today() + timedelta(days=1)).isoformat()},
        {"birth_date": "1850-01-01"},
        {"phone": "call me"},
        {"member_number": "has space"},
        {"status": "beendet"},
        {"country": "Deutschland"},
    ],
)
def test_invalid_input_is_rejected(owner, bad):
    r = owner.post("/org/members", json={"first_name": "A", "last_name": "B", **bad})
    assert r.status_code == 422, bad


def test_foreign_postcodes_are_not_forced_to_german_format(owner):
    assert new_member(owner, country="AT", postal_code="1010")["postal_code"] == "1010"


# --- Member numbers --------------------------------------------------------------------


def test_member_numbers_are_assigned_and_unique(owner):
    assert new_member(owner)["member_number"] == "1"
    assert new_member(owner, member_number="100")["member_number"] == "100"
    assert new_member(owner, member_number="M-7")["member_number"] == "M-7"
    assert new_member(owner)["member_number"] == "101"
    r = owner.post(
        "/org/members", json={"first_name": "A", "last_name": "B", "member_number": "100"}
    )
    assert r.status_code == 409
    assert r.json()["detail"] == "member_number_taken"


def test_member_number_change_checks_uniqueness(owner):
    a = new_member(owner)
    b = new_member(owner)
    r = owner.patch(f"/org/members/{b['id']}", json={"member_number": a["member_number"]})
    assert r.status_code == 409
    r = owner.patch(f"/org/members/{b['id']}", json={"member_number": "B-2"})
    assert r.json()["member_number"] == "B-2"
    assert owner.patch(f"/org/members/{b['id']}", json={"member_number": None}).status_code == 422


def test_member_numbers_are_per_organisation(owner):
    new_member(owner, member_number="1")
    other = signed_in("x@other.de")
    create_org(other, "Other e.V.")
    assert new_member(other)["member_number"] == "1"


# --- Editing ---------------------------------------------------------------------------


def test_partial_update_changes_only_given_fields(owner):
    m = new_member(owner, city="Berlin", email="a@b.de")
    r = owner.patch(f"/org/members/{m['id']}", json={"city": "Hamburg", "email": None})
    assert r.status_code == 200
    out = r.json()
    assert (out["city"], out["email"], out["first_name"]) == ("Hamburg", None, "Max")


def test_names_cannot_be_cleared(owner):
    m = new_member(owner)
    assert owner.patch(f"/org/members/{m['id']}", json={"last_name": None}).status_code == 422
    assert owner.patch(f"/org/members/{m['id']}", json={"first_name": " "}).status_code == 422


def test_postcode_is_checked_against_stored_country(owner):
    m = new_member(owner)
    assert owner.patch(f"/org/members/{m['id']}", json={"postal_code": "12"}).status_code == 422
    r = owner.patch(f"/org/members/{m['id']}", json={"country": "CH", "postal_code": "8001"})
    assert r.status_code == 200


# --- Status workflow -------------------------------------------------------------------


def status(c, member_id, new, **kw):
    return c.post(f"/org/members/{member_id}/status", json={"status": new, **kw})


def test_application_is_approved_with_entry_date(owner):
    m = new_member(owner, status="antrag")
    r = status(owner, m["id"], "aktiv", effective_date="2025-03-01")
    assert r.status_code == 200
    assert (r.json()["status"], r.json()["entry_date"]) == ("aktiv", "2025-03-01")


def test_pause_resume_and_end(owner):
    m = new_member(owner, entry_date="2020-01-01")
    assert status(owner, m["id"], "ruhend").json()["status"] == "ruhend"
    assert status(owner, m["id"], "aktiv").json()["status"] == "aktiv"
    r = status(owner, m["id"], "beendet", effective_date="2024-12-31", reason="Umzug")
    assert r.status_code == 200
    out = r.json()
    assert (out["status"], out["exit_date"], out["exit_reason"]) == (
        "beendet",
        "2024-12-31",
        "Umzug",
    )


def test_ending_requires_exit_date_not_before_entry(owner):
    m = new_member(owner, entry_date="2020-01-01")
    assert status(owner, m["id"], "beendet").status_code == 422
    assert status(owner, m["id"], "beendet", effective_date="2019-12-31").status_code == 422


@pytest.mark.parametrize(
    ("path", "target"),
    [
        (["antrag"], "ruhend"),
        (["aktiv"], "aktiv"),
        (["aktiv", "beendet"], "aktiv"),
        (["aktiv", "beendet"], "ruhend"),
    ],
)
def test_invalid_status_changes_are_refused(owner, path, target):
    m = new_member(owner, status=path[0], entry_date="2020-01-01")
    for s in path[1:]:
        assert status(owner, m["id"], s, effective_date="2024-01-01").status_code == 200
    r = status(owner, m["id"], target, effective_date="2024-06-01")
    assert r.status_code == 409
    assert r.json()["detail"] == "invalid_status_change"


# --- Archiving (no hard delete) --------------------------------------------------------


def test_only_ended_members_can_be_archived_and_archived_members_are_hidden(owner):
    m = new_member(owner, entry_date="2020-01-01")
    assert owner.post(f"/org/members/{m['id']}/archive").status_code == 409
    status(owner, m["id"], "beendet", effective_date="2024-01-01")
    assert owner.post(f"/org/members/{m['id']}/archive").status_code == 200
    assert owner.get("/org/members").json()["total"] == 0
    listed = owner.get("/org/members", params={"include_archived": True}).json()
    assert listed["total"] == 1 and listed["items"][0]["archived"] is True
    # Still readable, but no longer editable until restored.
    assert owner.get(f"/org/members/{m['id']}").status_code == 200
    assert owner.patch(f"/org/members/{m['id']}", json={"city": "X"}).status_code == 409
    assert owner.post(f"/org/members/{m['id']}/unarchive").status_code == 200
    assert owner.get("/org/members").json()["total"] == 1


def test_there_is_no_delete_endpoint(owner):
    m = new_member(owner)
    assert owner.delete(f"/org/members/{m['id']}").status_code == 405


def test_api_database_role_cannot_delete_member_rows(owner, app_engine):
    new_member(owner)
    org_id = owner.headers["X-Org-Id"]
    with app_engine.connect() as c:
        c.execute(text("SELECT set_config('app.org_id', :o, false)"), {"o": org_id})
        for table in ("memberships", "persons", "membership_categories"):
            with pytest.raises(Exception, match="permission denied"), c.begin_nested():
                c.execute(text(f"DELETE FROM {table}"))
        c.rollback()


# --- List: search, filters, sorting, pagination ----------------------------------------


@pytest.fixture
def roster(owner):
    jugend = owner.post("/org/membership-categories", json={"name": "Jugend"}).json()
    people = [
        ("Anna", "Zimmer", "Berlin", "aktiv", None),
        ("Bernd", "Albers", "Hamburg", "aktiv", jugend["id"]),
        ("Clara", "Meier", "Berlin", "antrag", None),
        ("David", "Meyer_Test", "Köln", "aktiv", jugend["id"]),
    ]
    for first, last, city, st, cat in people:
        new_member(owner, first_name=first, last_name=last, city=city, status=st, category_id=cat)
    return owner, jugend


def names(r):
    return [i["last_name"] for i in r.json()["items"]]


def test_list_is_sorted_by_name_by_default(roster):
    owner, _ = roster
    assert names(owner.get("/org/members")) == ["Albers", "Meier", "Meyer_Test", "Zimmer"]
    r = owner.get("/org/members", params={"sort": "name", "order": "desc"})
    assert names(r) == ["Zimmer", "Meyer_Test", "Meier", "Albers"]


def test_search_matches_name_city_and_number_case_insensitively(roster):
    owner, _ = roster
    assert names(owner.get("/org/members", params={"q": "berlin"})) == ["Meier", "Zimmer"]
    assert names(owner.get("/org/members", params={"q": "anna zim"})) == ["Zimmer"]
    assert names(owner.get("/org/members", params={"q": "zimmer anna"})) == ["Zimmer"]


def test_search_wildcards_are_literal(roster):
    owner, _ = roster
    assert names(owner.get("/org/members", params={"q": "_"})) == ["Meyer_Test"]
    assert owner.get("/org/members", params={"q": "%"}).json()["total"] == 0


def test_filters_by_status_and_category(roster):
    owner, jugend = roster
    assert names(owner.get("/org/members", params={"status": "antrag"})) == ["Meier"]
    r = owner.get("/org/members", params={"category_id": jugend["id"]})
    assert names(r) == ["Albers", "Meyer_Test"]
    r = owner.get("/org/members", params=[("status", "antrag"), ("status", "aktiv")])
    assert r.json()["total"] == 4


def test_pagination(roster):
    owner, _ = roster
    p1 = owner.get("/org/members", params={"page_size": 3}).json()
    p2 = owner.get("/org/members", params={"page_size": 3, "page": 2}).json()
    assert (p1["total"], len(p1["items"]), len(p2["items"])) == (4, 3, 1)
    assert owner.get("/org/members", params={"page_size": 101}).status_code == 422


def test_sort_by_member_number_is_numeric(owner):
    for n in ("10", "9", "100"):
        new_member(owner, member_number=n, last_name=f"N{n}")
    r = owner.get("/org/members", params={"sort": "member_number"})
    assert [i["member_number"] for i in r.json()["items"]] == ["9", "10", "100"]


# --- Categories ------------------------------------------------------------------------


def test_categories_unique_names_archive_and_assignment(owner):
    cat = owner.post("/org/membership-categories", json={"name": "Passiv"}).json()
    dup = owner.post("/org/membership-categories", json={"name": "passiv"})
    assert dup.status_code == 409
    owner.patch(f"/org/membership-categories/{cat['id']}", json={"archived": True})
    assert owner.get("/org/membership-categories").json() == []
    r = owner.post(
        "/org/members", json={"first_name": "A", "last_name": "B", "category_id": cat["id"]}
    )
    assert r.status_code == 422 and r.json()["detail"] == "unknown_category"
    # Name of an archived category can be reused.
    assert owner.post("/org/membership-categories", json={"name": "Passiv"}).status_code == 201


# --- Permissions -----------------------------------------------------------------------


def test_read_only_role_can_list_but_not_change(owner):
    dep = owner.post("/org/departments", json={"name": "Fußball"}).json()
    m = new_member(owner, department_ids=[dep["id"]])
    # members.read only; limited to own departments since increment 2.3
    leiter = add_user(owner, "leitung@club.de", "abteilungsleitung")
    leiter_id = next(
        u["membership_id"]
        for u in owner.get("/org/users").json()
        if u["email"] == "leitung@club.de"
    )
    owner.put(f"/org/users/{leiter_id}/departments", json={"department_ids": [dep["id"]]})
    assert leiter.get("/org/members").status_code == 200
    assert leiter.get(f"/org/members/{m['id']}").status_code == 200
    assert leiter.get("/org/membership-categories").status_code == 200
    for r in (
        leiter.post("/org/members", json={"first_name": "A", "last_name": "B"}),
        leiter.patch(f"/org/members/{m['id']}", json={"city": "X"}),
        status(leiter, m["id"], "ruhend"),
        leiter.post(f"/org/members/{m['id']}/archive"),
        leiter.post(f"/org/members/{m['id']}/unarchive"),
        leiter.post("/org/membership-categories", json={"name": "X"}),
    ):
        assert r.status_code == 403
        assert r.json()["detail"] == "missing_permission:members.manage"


def test_role_without_members_read_sees_nothing(owner):
    m = new_member(owner)
    staff = add_user(owner, "staff@club.de", "mitarbeiter")
    for path in ("/org/members", f"/org/members/{m['id']}", "/org/membership-categories"):
        r = staff.get(path)
        assert r.status_code == 403 and r.json()["detail"] == "missing_permission:members.read"


def test_kassenwart_can_manage_members(owner):
    kasse = add_user(owner, "kasse@club.de", "kassenwart")
    assert kasse.post("/org/members", json={"first_name": "A", "last_name": "B"}).status_code == 201


# --- Module switch ---------------------------------------------------------------------


def test_all_member_endpoints_are_blocked_when_module_is_off_and_data_is_kept(owner):
    m = new_member(owner)
    owner.patch("/org", json={"enabled_modules": []})
    calls = [
        owner.get("/org/members"),
        owner.get(f"/org/members/{m['id']}"),
        owner.post("/org/members", json={"first_name": "A", "last_name": "B"}),
        owner.patch(f"/org/members/{m['id']}", json={"city": "X"}),
        status(owner, m["id"], "ruhend"),
        owner.post(f"/org/members/{m['id']}/archive"),
        owner.get("/org/membership-categories"),
        owner.post("/org/membership-categories", json={"name": "X"}),
    ]
    for r in calls:
        assert r.status_code == 403
        assert r.json()["detail"] == "module_disabled:members"
    owner.patch("/org", json={"enabled_modules": ["members"]})
    assert owner.get(f"/org/members/{m['id']}").json()["city"] is None
    assert owner.get("/org/members").json()["total"] == 1


# --- Tenant isolation ------------------------------------------------------------------


@pytest.fixture
def two_clubs():
    a = signed_in("a@club-a.de", "Anke")
    create_org(a, "Club A e.V.")
    cat_a = a.post("/org/membership-categories", json={"name": "A-Kategorie"}).json()
    m_a = new_member(a, first_name="Alice", last_name="Aus-A", category_id=cat_a["id"])
    b = signed_in("b@club-b.de", "Bernd")
    create_org(b, "Club B e.V.")
    new_member(b, first_name="Bob", last_name="Aus-B")
    return a, b, m_a, cat_a


def test_other_club_cannot_read_or_change_members_by_id(two_clubs):
    a, b, m_a, cat_a = two_clubs
    assert [i["last_name"] for i in b.get("/org/members").json()["items"]] == ["Aus-B"]
    assert b.get("/org/members", params={"q": "Alice"}).json()["total"] == 0
    assert b.get(f"/org/members/{m_a['id']}").status_code == 404
    assert b.patch(f"/org/members/{m_a['id']}", json={"city": "X"}).status_code == 404
    assert status(b, m_a["id"], "ruhend").status_code == 404
    assert b.post(f"/org/members/{m_a['id']}/archive").status_code == 404
    assert (
        b.patch(f"/org/membership-categories/{cat_a['id']}", json={"name": "X"}).status_code == 404
    )
    assert a.get(f"/org/members/{m_a['id']}").json()["city"] is None
    assert a.get(f"/org/members/{m_a['id']}").json()["status"] == "aktiv"


def test_cannot_assign_another_clubs_category(two_clubs):
    _a, b, _m_a, cat_a = two_clubs
    r = b.post(
        "/org/members", json={"first_name": "X", "last_name": "Y", "category_id": cat_a["id"]}
    )
    assert r.status_code == 422
    m_b = b.get("/org/members").json()["items"][0]
    assert (
        b.patch(f"/org/members/{m_b['id']}", json={"category_id": cat_a["id"]}).status_code == 422
    )


def test_forged_org_header_is_rejected_for_member_endpoints(two_clubs):
    a, b, _m_a, _cat_a = two_clubs
    b.headers["X-Org-Id"] = a.headers["X-Org-Id"]
    assert b.get("/org/members").status_code == 403
    assert b.post("/org/members", json={"first_name": "X", "last_name": "Y"}).status_code == 403


def test_database_blocks_cross_tenant_member_rows(two_clubs, app_engine):
    a, b, m_a, _cat_a = two_clubs
    org_a, org_b = a.headers["X-Org-Id"], b.headers["X-Org-Id"]
    with app_engine.connect() as c:
        for table in ("persons", "memberships", "membership_categories"):
            assert c.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table
        c.execute(text("SELECT set_config('app.org_id', :o, false)"), {"o": org_b})
        assert (
            c.scalar(text("SELECT count(*) FROM memberships WHERE id = :i"), {"i": m_a["id"]}) == 0
        )
        updated = c.execute(
            text("UPDATE persons SET city = 'pwned' WHERE id = :p"), {"p": m_a["person_id"]}
        ).rowcount
        assert updated == 0
        with pytest.raises(Exception, match="row-level security"), c.begin_nested():
            c.execute(
                text("INSERT INTO persons (org_id, first_name, last_name) VALUES (:o, 'X', 'Y')"),
                {"o": org_a},
            )
        c.rollback()


def test_membership_cannot_point_to_person_of_another_org(two_clubs, owner_engine):
    """Composite foreign keys hold even for the table owner, who bypasses RLS."""
    _a, b, m_a, _cat_a = two_clubs
    org_b = b.headers["X-Org-Id"]
    with owner_engine.connect() as c, pytest.raises(Exception, match="foreign key"):
        c.execute(
            text("INSERT INTO memberships (org_id, person_id) VALUES (:o, :p)"),
            {"o": org_b, "p": m_a["person_id"]},
        )


# --- One open membership, database rules -----------------------------------------------


def test_database_enforces_one_open_membership_and_exit_date(owner, owner_engine):
    m = new_member(owner)
    org = owner.headers["X-Org-Id"]
    with owner_engine.connect() as c:
        with pytest.raises(Exception, match="memberships_one_open_idx"), c.begin_nested():
            c.execute(
                text("INSERT INTO memberships (org_id, person_id) VALUES (:o, :p)"),
                {"o": org, "p": m["person_id"]},
            )
        with (
            pytest.raises(Exception, match="memberships_ended_needs_exit_date"),
            c.begin_nested(),
        ):
            c.execute(text("UPDATE memberships SET status = 'beendet'"))
        c.rollback()


# --- Audit (decision D9) ---------------------------------------------------------------


def test_audit_records_changes_without_personal_values(owner):
    m = new_member(owner, city="Berlin", email="max@example.de", entry_date="2020-01-01")
    owner.patch(f"/org/members/{m['id']}", json={"city": "Hamburg", "street": "Geheimweg 7"})
    status(owner, m["id"], "beendet", effective_date="2024-01-01", reason="Persönliche Gründe")
    events = [e for e in owner.get("/org/audit-events").json() if e["entity"] == "member"]
    assert [e["action"] for e in events] == ["status", "update", "create"]
    blob = str(events)
    for secret in ("Berlin", "Hamburg", "Geheimweg", "max@example.de", "Mustermann", "Persönliche"):
        assert secret not in blob, secret
    update = events[1]["diff"]
    assert update["changed"] == ["city", "street"]
    end = events[0]["diff"]
    assert end["values"]["status"] == {"before": "aktiv", "after": "beendet"}
    assert end["values"]["exit_date"]["after"] == "2024-01-01"
    assert "exit_reason" in end["changed"]
