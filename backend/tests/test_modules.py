"""Switchable modules are enforced by the backend, not only hidden in the navigation."""

import os

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.deps import OrgContext, require, require_module
from app.permissions import SYSTEM_ROLES, Perm
from tests.helpers import add_user, create_org, signed_in

# A stand-in for a module's endpoints, mounted on a separate app so the real API is
# unchanged. It uses the real dependencies, database and tenant context.
probe = APIRouter()


@probe.get("/probe/read")
def probe_read(ctx: OrgContext = require(Perm.MEMBERS_READ, module="members")) -> dict:
    return {"ok": True}


@probe.get("/probe/open")
def probe_open(ctx: OrgContext = require_module("members")) -> dict:
    return {"ok": True}


probe_app = FastAPI()
probe_app.include_router(probe)


def as_probe(c: TestClient) -> TestClient:
    p = TestClient(probe_app, headers=dict(c.headers))
    p.cookies = c.cookies
    return p


def set_modules(c: TestClient, modules: list[str]) -> None:
    r = c.patch("/org", json={"enabled_modules": modules})
    assert r.status_code == 200, r.text


def test_module_on_allows_permitted_roles():
    owner = signed_in("vorstand@club.de")
    create_org(owner)
    assert as_probe(owner).get("/probe/read").status_code == 200
    assert as_probe(owner).get("/probe/open").status_code == 200


def test_module_off_blocks_every_role_including_vorstand():
    owner = signed_in("vorstand@club.de")
    create_org(owner)
    kassenwart = add_user(owner, "kasse@club.de", "kassenwart")
    set_modules(owner, [])
    for c in (owner, kassenwart):
        for path in ("/probe/read", "/probe/open"):
            r = as_probe(c).get(path)
            assert r.status_code == 403, path
            assert r.json()["detail"] == "module_disabled:members"


def test_module_check_comes_before_permission_check():
    owner = signed_in("vorstand@club.de")
    create_org(owner)
    staff = add_user(owner, "staff@club.de", "mitarbeiter")  # no members.read
    assert as_probe(staff).get("/probe/read").json()["detail"] == "missing_permission:members.read"
    set_modules(owner, [])
    assert as_probe(staff).get("/probe/read").json()["detail"] == "module_disabled:members"


def test_switching_off_and_on_restores_access():
    owner = signed_in("vorstand@club.de")
    create_org(owner)
    set_modules(owner, [])
    assert as_probe(owner).get("/probe/read").status_code == 403
    set_modules(owner, ["members"])
    assert as_probe(owner).get("/probe/read").status_code == 200


def test_module_of_one_org_does_not_affect_another():
    a = signed_in("a@club-a.de")
    create_org(a, "Club A e.V.")
    b = signed_in("b@club-b.de")
    create_org(b, "Club B e.V.")
    set_modules(a, [])
    assert as_probe(a).get("/probe/read").status_code == 403
    assert as_probe(b).get("/probe/read").status_code == 200


def test_non_member_still_gets_no_access_not_module_error():
    a = signed_in("a@club-a.de")
    org_a = create_org(a, "Club A e.V.")
    set_modules(a, [])
    outsider = signed_in("x@elsewhere.de")
    outsider.headers["X-Org-Id"] = org_a
    r = as_probe(outsider).get("/probe/read")
    assert r.status_code == 403
    assert r.json()["detail"] == "no_access_to_organization"


@pytest.mark.parametrize(
    ("legal_form", "expected"),
    [
        ("ev", ["members"]),
        ("verein_nicht_eingetragen", ["members"]),
        ("eg", ["members"]),
        ("gmbh", []),
        ("ag", []),
        ("partg", []),
        ("kdoer", []),
        ("stiftung", []),
    ],
)
def test_default_modules_follow_legal_form(legal_form, expected):
    c = signed_in("founder@example.de")
    r = c.post("/orgs", json={"name": "Org", "legal_form": legal_form})
    assert r.status_code == 201, r.text
    assert r.json()["enabled_modules"] == expected


def test_any_legal_form_can_switch_membership_on():
    c = signed_in("founder@example.de")
    r = c.post("/orgs", json={"name": "Muster GmbH", "legal_form": "gmbh"})
    c.headers["X-Org-Id"] = r.json()["id"]
    assert as_probe(c).get("/probe/read").json()["detail"] == "module_disabled:members"
    set_modules(c, ["members"])
    assert as_probe(c).get("/probe/read").status_code == 200


def test_explicit_modules_on_create_are_kept_and_deduplicated():
    c = signed_in("founder@example.de")
    r = c.post(
        "/orgs",
        json={"name": "Club", "legal_form": "ev", "enabled_modules": ["sepa", "members", "sepa"]},
    )
    assert r.json()["enabled_modules"] == ["members", "sepa"]
    r = c.post("/orgs", json={"name": "Club 2", "legal_form": "ev", "enabled_modules": []})
    assert r.json()["enabled_modules"] == []


def test_unknown_module_is_rejected():
    c = signed_in("founder@example.de")
    create_org(c)
    assert c.patch("/org", json={"enabled_modules": ["chess"]}).status_code == 422


def test_only_users_with_org_manage_can_switch_modules():
    owner = signed_in("vorstand@club.de")
    create_org(owner)
    kassenwart = add_user(owner, "kasse@club.de", "kassenwart")
    assert kassenwart.patch("/org", json={"enabled_modules": []}).status_code == 403
    assert owner.get("/org").json()["enabled_modules"] == ["members"]


def test_members_import_permission_is_vorstand_only_by_default():
    assert Perm.MEMBERS_IMPORT in SYSTEM_ROLES["vorstand"][1]
    for key in ("kassenwart", "abteilungsleitung", "mitarbeiter"):
        assert Perm.MEMBERS_IMPORT not in SYSTEM_ROLES[key][1], key
    owner = signed_in("vorstand@club.de")
    create_org(owner)
    assert "members.import" in owner.get("/org/me").json()["permissions"]


def test_migration_0004_grants_members_import_to_existing_vorstand(owner_engine):
    """Upgrading a database whose Vorstand roles predate the permission adds it to them."""
    from alembic.config import Config

    from alembic import command
    from tests.conftest import OWNER_URL

    owner = signed_in("vorstand@club.de")
    org_id = create_org(owner)
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "alembic"))
    cfg.set_main_option("sqlalchemy.url", OWNER_URL)
    count = text(
        "SELECT count(*) FROM role_permissions rp JOIN roles r ON r.id = rp.role_id "
        "WHERE rp.permission_key = 'members.import' AND r.org_id = :o"
    )
    # Checked in the database: the current API code needs the newest schema.
    command.downgrade(cfg, "0003")
    try:
        with owner_engine.connect() as c:
            assert c.scalar(count, {"o": org_id}) == 0
    finally:
        command.upgrade(cfg, "head")
    with owner_engine.connect() as c:
        assert c.scalar(count, {"o": org_id}) == 1
    assert "members.import" in owner.get("/org/me").json()["permissions"]
