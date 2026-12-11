"""Data classification is enforced: registry checks (CI), presenter, view audit, role matrix."""

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import text

from app import permissions
from app.classification import (
    POLICY,
    PROTECTED,
    REGISTRY,
    SCHEMA_KEY,
    DataClass,
    check_registry,
    classify,
    present_many,
    require_class,
)
from app.deps import DB, Ctx
from app.key_rotation import ENCRYPTED_COLUMN_NAMES
from app.permissions import SYSTEM_ROLES
from tests.helpers import add_user, create_org, invite, signed_in
from tests.test_mfa_recovery import with_2fa
from tests.test_modules import MODULE_PREFIXES

# Paths whose models must be fully classified: member data now, HR data from 3.3 on.
CLASSIFIED_PREFIXES = MODULE_PREFIXES + ("/org/hr",)

I, P, C = DataClass.INTERNAL, DataClass.PERSONAL, DataClass.CONTACT
PAY, PID, SPECIAL = DataClass.PAY, DataClass.PAYROLL_ID, DataClass.SPECIAL


def _app_models() -> list[type[BaseModel]]:
    return [m for m in REGISTRY if m.__module__.startswith("app.")]


# --- CI checks over the real API ----------------------------------------------------------


def _schemas_used_by(paths: dict, prefixes: tuple[str, ...], components: dict) -> set[str]:
    seen: set[str] = set()

    def walk(node) -> None:
        if isinstance(node, dict):
            ref = node.get("$ref")
            if ref and ref.startswith("#/components/schemas/"):
                name = ref.rsplit("/", 1)[1]
                if name not in seen:
                    seen.add(name)
                    walk(components[name])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    for path, ops in paths.items():
        if path.startswith(prefixes):
            for op in ops.values():
                walk(op.get("requestBody"))
                walk(op.get("responses", {}).get("200"))
                walk(op.get("responses", {}).get("201"))
    return seen


def test_every_field_of_every_member_and_hr_model_has_a_class():
    """Fails CI when someone adds a field (or a model) under these paths without a class."""
    from app.main import app

    spec = app.openapi()
    components = spec["components"]["schemas"]
    used = _schemas_used_by(spec["paths"], CLASSIFIED_PREFIXES, components)
    assert len(used) >= 15  # member, category and import models today
    missing = [
        f"{name}.{field}"
        for name in sorted(used)
        if components[name].get("type") == "object"
        for field, prop in components[name].get("properties", {}).items()
        if prop.get(SCHEMA_KEY) not in {c.value for c in DataClass}
    ]
    assert missing == []


def test_registry_has_no_problems():
    assert check_registry(_app_models(), ENCRYPTED_COLUMN_NAMES) == []


def test_policy_covers_every_class_and_protected_classes_need_2fa():
    assert set(POLICY) == set(DataClass)
    assert PROTECTED == {PAY, PID, SPECIAL}
    assert {POLICY[c] for c in PROTECTED} <= permissions.MFA_REQUIRED
    assert POLICY[PAY] == permissions.Perm.HR_PAY_READ
    assert POLICY[PID] == permissions.Perm.HR_PAYROLL_DATA
    assert POLICY[SPECIAL] == permissions.Perm.HR_HEALTH


def test_known_member_fields_carry_the_expected_classes():
    from app.schemas_members import MemberOut

    classes = REGISTRY[MemberOut]
    assert classes["email"] == C and classes["street"] == C
    assert classes["first_name"] == P and classes["birth_date"] == P and classes["notes"] == P
    assert classes["status"] == I and classes["id"] == I


# --- The checks catch mistakes -------------------------------------------------------------


def test_unclassified_or_unknown_fields_fail_at_import():
    class Model(BaseModel):
        a: int
        b: str

    with pytest.raises(TypeError, match=r"unclassified fields \['b'\]"):
        classify(a=I)(Model)
    with pytest.raises(TypeError, match=r"unknown fields \['c'\]"):
        classify(a=I, b=I, c=I)(Model)


def test_registry_check_finds_protected_fields_that_are_required_or_unencrypted():
    @classify({"salary": "employment_pay.amount"}, id=I, salary=PAY)
    class Required(BaseModel):
        id: int
        salary: str  # cannot be withheld

    @classify(id=I, tax_id=PID)
    class NoSource(BaseModel):
        id: int
        tax_id: str | None = None

    @classify({"note": "users.totp_secret_enc"}, id=I, note=SPECIAL)
    class Fine(BaseModel):
        id: int
        note: str | None = None

    problems = check_registry([Required, NoSource, Fine], ENCRYPTED_COLUMN_NAMES)
    assert problems == [
        "Required.salary (pay): must be optional with a default, to be withheld",
        "Required.salary (pay): stored in 'employment_pay.amount', not an encrypted column",
        "NoSource.tax_id (payroll_id): stored in None, not an encrypted column",
    ]


def test_parent_model_keeps_its_own_classes():
    class Base_(BaseModel):
        name: str | None = None

    @classify(name=P)
    class Child(Base_):
        pass

    assert SCHEMA_KEY not in (Base_.model_fields["name"].json_schema_extra or {})
    assert Child.model_json_schema()["properties"]["name"][SCHEMA_KEY] == "personal"


# --- Presenter and view audit, for every seeded role ---------------------------------------


@classify(
    # Storage columns of a real HR model come in 3.5; the TOTP column stands in here.
    {
        "salary": "users.totp_secret_enc",
        "tax_id": "users.totp_secret_enc",
        "sick": "users.totp_secret_enc",
    },
    id=I,
    name=P,
    email=C,
    salary=PAY,
    tax_id=PID,
    sick=SPECIAL,
)
class ProbeEmployee(BaseModel):
    id: str
    name: str
    email: str | None = None
    salary: str | None = None
    tax_id: str | None = None
    sick: bool | None = None


ROWS = [
    {
        "id": f"e{i}",
        "name": f"Person {i}",
        "email": f"p{i}@example.org",
        "salary": "3000",
        "tax_id": "12345678901",
        "sick": False,
    }
    for i in range(2)
]
probe = APIRouter()


@probe.get("/probe/employees", response_model=list[ProbeEmployee])
def probe_employees(db: DB, ctx: Ctx):
    return present_many(db, ctx, ProbeEmployee, ROWS, entity="probe_employee")


@probe.get("/probe/pay")
def probe_pay(ctx: Ctx):
    require_class(ctx, PAY)
    return {"ok": True}


probe_app = FastAPI()
probe_app.include_router(probe)


def as_probe(c: TestClient) -> TestClient:
    p = TestClient(probe_app, headers=dict(c.headers))
    p.cookies = c.cookies
    return p


def _view_events(owner_engine) -> list:
    with owner_engine.connect() as c:
        return (
            c.execute(text("SELECT diff FROM audit_events WHERE action = 'view' ORDER BY id"))
            .scalars()
            .all()
        )


def join_with_2fa(owner: TestClient, email: str, role_key: str) -> TestClient:
    token = invite(owner, email, role_key)
    c, _, _ = with_2fa(email)
    assert c.post("/invitations/accept", json={"token": token}).status_code == 200
    c.headers["X-Org-Id"] = owner.headers["X-Org-Id"]
    return c


def test_matrix_no_role_sees_a_class_it_lacks():
    """Every seeded role, with and without 2FA: withheld fields are null, nothing leaks."""
    owner = signed_in("owner@example.org")
    create_org(owner)
    owner2fa = join_with_2fa(owner, "owner2@example.org", "vorstand")
    clients = {("vorstand", False): owner, ("vorstand", True): owner2fa}
    for key in SYSTEM_ROLES:
        if key != "vorstand":
            clients[(key, False)] = add_user(owner, f"{key}@example.org", key)
            clients[(key, True)] = join_with_2fa(owner, f"{key}-2fa@example.org", key)
    seen_protected = set()
    for label, client in clients.items():
        effective = set(client.get("/org/me").json()["permissions"])
        rows = as_probe(client).get("/probe/employees").json()
        assert len(rows) == 2
        for row in rows:
            for field, data_class in REGISTRY[ProbeEmployee].items():
                perm = POLICY[data_class]
                visible = perm is None or perm.value in effective
                assert (row[field] is not None) == visible, (label, field)
                if visible and data_class in PROTECTED:
                    seen_protected.add((label[0], field))
    # The matrix is not vacuous: with 2FA, these roles see these protected fields.
    assert seen_protected == {
        ("vorstand", "salary"),
        ("vorstand", "tax_id"),
        ("kassenwart", "salary"),
        ("personalverwaltung", "salary"),
        ("personalverwaltung", "tax_id"),
        ("personalverwaltung", "sick"),
    }


def test_withheld_without_2fa_shown_and_audited_with_2fa(owner_engine):
    owner = signed_in("owner@example.org")
    create_org(owner)
    pv = add_user(owner, "pv@example.org", "personalverwaltung")
    rows = as_probe(pv).get("/probe/employees").json()
    assert all(r["salary"] is None and r["tax_id"] is None and r["sick"] is None for r in rows)
    assert all(r["name"] and r["email"] for r in rows)
    assert _view_events(owner_engine) == []  # nothing protected was shown

    pv2 = join_with_2fa(owner, "pv2@example.org", "personalverwaltung")
    rows = as_probe(pv2).get("/probe/employees").json()
    assert all(r["salary"] == "3000" and r["tax_id"] and r["sick"] is False for r in rows)
    # Field names and record ids only, never the values.
    assert _view_events(owner_engine) == [
        {"fields": ["salary", "sick", "tax_id"], "ids": ["e0", "e1"]}
    ]


def test_kassenwart_sees_pay_but_not_payroll_ids_or_health(owner_engine):
    owner = signed_in("owner@example.org")
    create_org(owner)
    kasse = join_with_2fa(owner, "kasse@example.org", "kassenwart")
    rows = as_probe(kasse).get("/probe/employees").json()
    assert all(r["salary"] == "3000" and r["tax_id"] is None and r["sick"] is None for r in rows)
    assert _view_events(owner_engine) == [{"fields": ["salary"], "ids": ["e0", "e1"]}]


def test_reads_of_protected_data_do_not_go_to_the_outbox(owner_engine):
    owner = signed_in("owner@example.org")
    create_org(owner)
    pv = join_with_2fa(owner, "pv@example.org", "personalverwaltung")
    as_probe(pv).get("/probe/employees")
    with owner_engine.connect() as c:
        assert c.scalar(text("SELECT count(*) FROM outbox_events")) == 0


def test_endpoints_about_a_protected_class_refuse_outright():
    owner = signed_in("owner@example.org")
    create_org(owner)
    staff = add_user(owner, "s@example.org", "mitarbeiter")
    r = as_probe(staff).get("/probe/pay")
    assert (r.status_code, r.json()["detail"]) == (403, "missing_permission:hr.pay.read")
    pv = add_user(owner, "pv@example.org", "personalverwaltung")
    r = as_probe(pv).get("/probe/pay")
    assert (r.status_code, r.json()["detail"]) == (403, "mfa_required_for:hr.pay.read")
    pv2 = join_with_2fa(owner, "pv2@example.org", "personalverwaltung")
    assert as_probe(pv2).get("/probe/pay").status_code == 200
