"""Tenant isolation is the most important security property of the platform.

These tests check it twice: through the API, and directly against the database with the
API's own role, to prove that row-level security holds even if application code is wrong.
"""

import pytest
from sqlalchemy import text

from tests.helpers import create_org, signed_in


@pytest.fixture
def two_clubs():
    a = signed_in("a@club-a.de", "Anke")
    org_a = create_org(a, "Club A e.V.")
    a.post("/org/departments", json={"name": "A-Fussball"})
    b = signed_in("b@club-b.de", "Bernd")
    org_b = create_org(b, "Club B e.V.")
    b.post("/org/departments", json={"name": "B-Handball"})
    return a, org_a, b, org_b


def test_api_forged_org_header_is_rejected(two_clubs):
    a, org_a, b, _org_b = two_clubs
    b.headers["X-Org-Id"] = org_a
    for path in ("/org", "/org/departments", "/org/users", "/org/roles", "/org/audit-events"):
        assert b.get(path).status_code == 403, path
    assert b.patch("/org", json={"name": "pwned"}).status_code == 403
    assert a.get("/org").json()["name"] == "Club A e.V."


def test_api_lists_only_own_data(two_clubs):
    a, _org_a, b, _org_b = two_clubs
    assert [d["name"] for d in a.get("/org/departments").json()] == ["A-Fussball"]
    assert [d["name"] for d in b.get("/org/departments").json()] == ["B-Handball"]
    assert [o["org"]["name"] for o in b.get("/orgs").json()] == ["Club B e.V."]
    b_audit = b.get("/org/audit-events").json()
    assert all("A-Fussball" not in str(e["diff"]) for e in b_audit)


def test_cannot_patch_other_orgs_department_by_id(two_clubs):
    a, _org_a, b, _org_b = two_clubs
    dep_a = a.get("/org/departments").json()[0]["id"]
    r = b.patch(f"/org/departments/{dep_a}", json={"name": "stolen"})
    assert r.status_code == 404
    assert a.get("/org/departments").json()[0]["name"] == "A-Fussball"


TENANT_TABLES = [
    "organizations",
    "roles",
    "role_permissions",
    "org_memberships",
    "departments",
    "audit_events",
    "persons",
    "membership_categories",
    "memberships",
    "membership_departments",
    "user_departments",
    "import_jobs",
    "import_rows",
]


def test_database_rls_without_context_returns_nothing(two_clubs, app_engine):
    with app_engine.connect() as c:
        for table in TENANT_TABLES:
            assert c.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table


def test_database_rls_with_context_returns_only_that_org(two_clubs, app_engine):
    _a, org_a, _b, _org_b = two_clubs
    with app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": org_a})
        names = c.scalars(text("SELECT name FROM departments")).all()
        orgs = c.scalars(text("SELECT id::text FROM organizations")).all()
        audit_orgs = set(c.scalars(text("SELECT org_id::text FROM audit_events")).all())
    assert names == ["A-Fussball"]
    assert orgs == [org_a]
    assert audit_orgs == {org_a}


def test_database_rls_blocks_cross_tenant_writes(two_clubs, app_engine):
    _a, org_a, _b, org_b = two_clubs
    with app_engine.connect() as c:
        trans = c.begin()
        c.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": org_a})
        with pytest.raises(Exception, match="row-level security"):
            c.execute(text("INSERT INTO departments (org_id, name) VALUES (:o, 'x')"), {"o": org_b})
        trans.rollback()
    with app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": org_a})
        updated = c.execute(
            text("UPDATE departments SET name = 'x' WHERE org_id = :o"), {"o": org_b}
        ).rowcount
    assert updated == 0


def test_audit_log_is_append_only_for_api_role(two_clubs, app_engine):
    _a, org_a, _b, _org_b = two_clubs
    for stmt in ("UPDATE audit_events SET action = 'x'", "DELETE FROM audit_events"):
        with app_engine.connect() as c:
            trans = c.begin()
            c.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": org_a})
            with pytest.raises(Exception, match="permission denied"):
                c.execute(text(stmt))
            trans.rollback()


def test_api_role_cannot_bypass_rls(app_engine):
    with app_engine.connect() as c:
        row = c.execute(
            text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        ).one()
    assert row == (False, False)


def test_every_table_with_org_id_has_row_level_security(owner_engine):
    """Catch-all: a new tenant table without RLS fails here, even if no one lists it above."""
    with owner_engine.connect() as c:
        rows = c.execute(
            text(
                """
                SELECT t.relname, t.relrowsecurity,
                       (SELECT count(*) FROM pg_policy p WHERE p.polrelid = t.oid) AS policies
                FROM pg_class t
                JOIN pg_namespace n ON n.oid = t.relnamespace
                WHERE n.nspname = 'public' AND t.relkind = 'r'
                  AND EXISTS (SELECT 1 FROM pg_attribute a
                              WHERE a.attrelid = t.oid AND a.attname IN ('org_id', 'id')
                                AND a.attnum > 0 AND NOT a.attisdropped
                                AND (a.attname = 'org_id' OR t.relname = 'organizations'))
                """
            )
        ).all()
    checked = {r.relname for r in rows}
    assert {"organizations", "roles", "departments", "invitations"} <= checked
    missing = [r.relname for r in rows if not r.relrowsecurity or r.policies == 0]
    assert missing == [], f"tables with org_id but no row-level security: {missing}"
