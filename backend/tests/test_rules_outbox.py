"""Rule values (dated, sourced, unverified until checked) and the outbox."""

from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app import outbox, rules
from app.db import get_engine, set_tenant_context
from tests.helpers import create_org, new_client, signed_in

SOURCE = "https://www.gesetze-im-internet.de/burlg/__3.html"


# --- Rule values ----------------------------------------------------------------------------


def test_values_start_unverified_and_are_listed_with_their_status(owner_engine):
    with owner_engine.begin() as c:
        rid = rules.add(c, "vacation", "statutory_minimum_workdays", 24, date(2026, 1, 1), SOURCE)
    c = signed_in("a@example.org")
    [v] = c.get("/rule-values").json()
    assert v["status"] == "unverified" and v["verified_by"] is None
    assert v["value"] == 24 and v["source_url"] == SOURCE
    with owner_engine.begin() as conn:
        rules.verify(conn, rid, "Dr. Beispiel, Fachanwältin für Arbeitsrecht")
    [v] = c.get("/rule-values").json()
    assert v["status"] == "verified" and v["verified_by"].startswith("Dr. Beispiel")
    with owner_engine.connect() as conn:
        actions = conn.scalars(
            text("SELECT action FROM audit_events WHERE entity = 'rule_value' ORDER BY id")
        ).all()
    assert actions == ["create", "verify"]


def test_rule_values_need_login():
    assert new_client().get("/rule-values").status_code == 401


def test_value_valid_on_a_day(owner_engine):
    with owner_engine.begin() as c:
        old = rules.add(c, "retention", "personnel_file_years", 3, date(2020, 1, 1), SOURCE)
        rules.end(c, old, date(2027, 1, 1))
        rules.add(c, "retention", "personnel_file_years", 4, date(2027, 1, 1), SOURCE)
    with owner_engine.connect() as c:
        assert (
            rules.rule_value(c, "retention", "personnel_file_years", date(2026, 12, 31)).value == 3
        )
        new = rules.rule_value(c, "retention", "personnel_file_years", date(2027, 1, 1))
        assert new.value == 4 and not new.verified
        assert rules.rule_value(c, "retention", "personnel_file_years", date(2019, 1, 1)) is None
        assert rules.rule_value(c, "retention", "unknown", date(2027, 1, 1)) is None


def test_periods_never_overlap(owner_engine):
    with owner_engine.begin() as c:
        rules.add(c, "vacation", "carry_over_until", "03-31", date(2026, 1, 1), SOURCE)
    with pytest.raises(IntegrityError), owner_engine.begin() as c:
        rules.add(c, "vacation", "carry_over_until", "06-30", date(2026, 6, 1), SOURCE)


def test_a_value_cannot_be_edited_only_ended_and_replaced(owner_engine):
    with owner_engine.begin() as c:
        rid = rules.add(c, "vacation", "x", 1, date(2026, 1, 1), SOURCE)
        rules.verify(c, rid, "Expert")
    for sql in (
        "UPDATE rule_values SET value = '2'",
        "UPDATE rule_values SET valid_from = '2025-01-01'",
        "UPDATE rule_values SET source_url = 'https://example.org'",
    ):
        with pytest.raises(DBAPIError, match="rule_values_immutable"), owner_engine.begin() as c:
            c.execute(text(sql))


@pytest.mark.parametrize(
    "sql",
    [
        # No source, or not https.
        (
            "INSERT INTO rule_values (domain, key, value, valid_from, source_url) "
            "VALUES ('a', 'b', '1', '2026-01-01', 'http://example.org')"
        ),
        # Verified without naming who verified it.
        (
            "INSERT INTO rule_values (domain, key, value, valid_from, source_url, status) "
            "VALUES ('a', 'b', '1', '2026-01-01', 'https://example.org', 'verified')"
        ),
        # End before start.
        (
            "INSERT INTO rule_values (domain, key, value, valid_from, valid_to, source_url) "
            "VALUES ('a', 'b', '1', '2026-01-01', '2025-01-01', 'https://example.org')"
        ),
    ],
)
def test_database_refuses_incomplete_values(owner_engine, sql):
    with pytest.raises(IntegrityError), owner_engine.begin() as c:
        c.execute(text(sql))


def test_api_role_can_only_read_rule_values(app_engine):
    with pytest.raises(DBAPIError, match="permission denied"), app_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO rule_values (domain, key, value, valid_from, source_url) "
                "VALUES ('a', 'b', '1', '2026-01-01', 'https://example.org')"
            )
        )


def test_verify_needs_a_name(owner_engine):
    with owner_engine.begin() as c:
        rid = rules.add(c, "vacation", "y", 1, date(2026, 1, 1), SOURCE)
        with pytest.raises(ValueError):
            rules.verify(c, rid, "  ")


# --- Outbox ----------------------------------------------------------------------------------


def _events(owner_engine) -> list:
    with owner_engine.connect() as c:
        return c.execute(
            text("SELECT org_id, type, entity, entity_id, payload FROM outbox_events ORDER BY id")
        ).all()


MEMBER = {"first_name": "Erika", "last_name": "Muster", "email": "erika@example.org"}


def test_member_changes_write_outbox_events_without_personal_values(owner_engine):
    c = signed_in("a@example.org")
    org_id = create_org(c)
    cat = c.post("/org/membership-categories", json={"name": "Jugend"}).json()
    m = c.post("/org/members", json=MEMBER).json()
    c.patch(f"/org/members/{m['id']}", json={"city": "Musterstadt"})
    events = _events(owner_engine)
    assert [(e.type, e.entity_id) for e in events] == [
        ("membership_category.create", cat["id"]),
        ("member.create", m["id"]),
        ("member.update", m["id"]),
    ]
    assert all(str(e.org_id) == org_id and e.payload == {} for e in events)
    assert "Erika" not in str(events) and "Musterstadt" not in str(events)


def test_reads_write_no_outbox_events(owner_engine):
    c = signed_in("a@example.org")
    create_org(c)
    c.post("/org/members", json=MEMBER)
    before = len(_events(owner_engine))
    c.get("/org/members")
    assert len(_events(owner_engine)) == before


def test_import_writes_one_event_per_member(owner_engine):
    c = signed_in("a@example.org")
    create_org(c)
    csv = "Vorname;Nachname\nA;Eins\nB;Zwei\n"
    job = c.post("/org/imports", params={"file_name": "m.csv"}, content=csv.encode()).json()
    c.put(f"/org/imports/{job['id']}/mapping", json={"columns": ["first_name", "last_name"]})
    r = c.post(f"/org/imports/{job['id']}/commit")
    assert r.status_code == 200, r.text
    types = [e.type for e in _events(owner_engine)]
    assert types == ["member.create", "member.create"]


def test_outbox_event_shares_the_transaction_of_the_change(owner_engine):
    c = signed_in("a@example.org")
    org_id = create_org(c)
    with Session(get_engine()) as db:
        set_tenant_context(db, user_id=None, org_id=org_id)
        outbox.emit(db, org_id=org_id, entity="member", entity_id="x", action="update")
        db.rollback()
    assert _events(owner_engine) == []


def test_api_role_can_insert_but_not_read_or_change_events(app_engine):
    with pytest.raises(DBAPIError, match="permission denied"), app_engine.begin() as c:
        c.execute(text("SELECT * FROM outbox_events"))
    with pytest.raises(DBAPIError, match="permission denied"), app_engine.begin() as c:
        c.execute(text("UPDATE outbox_events SET processed_at = now()"))


def test_events_only_for_the_current_tenant(owner_engine):
    a = signed_in("a@example.org")
    org_a = create_org(a)
    b = signed_in("b@example.org")
    create_org(b)
    with pytest.raises(DBAPIError), Session(get_engine()) as db:
        set_tenant_context(db, user_id=None, org_id=org_a)
        outbox.emit(
            db, org_id=b.headers["X-Org-Id"], entity="member", entity_id="x", action="update"
        )
        db.flush()


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "Erika"},  # free text
        {"fields": ["first_name", 3]},
        {"values": {"city": "X"}},
        {"amount": 3000.5},
    ],
)
def test_payload_guard_refuses_personal_values(payload):
    with pytest.raises(outbox.UnsafePayload):
        outbox.check_payload(payload)


def test_payload_guard_allows_ids_names_and_fixed_vocabularies():
    outbox.check_payload(
        {"fields": ["first_name"], "ids": [1, 2], "status": "aktiv", "count": 2, "on": date.today()}
    )
