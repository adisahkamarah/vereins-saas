"""Member import, part 2 (increment 2.5): duplicates, row choice, all-or-nothing commit,
summary, error report and the 30-day purge."""

import csv
import io

import pytest
from sqlalchemy import text

from tests.helpers import add_user, create_org, signed_in
from tests.test_imports import map_columns, member_rows, uploaded

HEADER = "Mitgliedsnr.;Vorname;Nachname;Geburtsdatum;E-Mail;Kategorie;Sparte;Status;Austritt"


def csv_bytes(*lines: str) -> bytes:
    return ("\r\n".join([HEADER, *lines]) + "\r\n").encode("utf-8")


@pytest.fixture
def owner():
    c = signed_in("vorstand@club.de", "Vera Vorstand")
    create_org(c)
    c.post("/org/membership-categories", json={"name": "Erwachsene"})
    c.post("/org/departments", json={"name": "Fußball"})
    return c


def prepared(c, *lines: str) -> dict:
    job = uploaded(c, csv_bytes(*lines))
    r = map_columns(c, job)
    assert r.status_code == 200, r.text
    return r.json()


def rows(c, job, only="all") -> dict[int, dict]:
    r = c.get(f"/org/imports/{job['id']}/rows", params={"only": only, "page_size": 200})
    return {x["row_no"]: x for x in r.json()["items"]}


def commit(c, job):
    return c.post(f"/org/imports/{job['id']}/commit")


def add_member(c, **kw):
    r = c.post("/org/members", json={"first_name": "Max", "last_name": "Mustermann", **kw})
    assert r.status_code == 201, r.text
    return r.json()


# --- Commit ----------------------------------------------------------------------------


def test_commit_creates_members_with_all_data(owner, owner_engine):
    job = prepared(
        owner,
        "7;Anna;Schmidt;03.04.1990;anna@example.de;Erwachsene;Fußball;;",
        ";Ben;Becker;;;;;Antrag;",
        "9;Carla;Clausen;;;;;;31.12.2023",
    )
    r = commit(owner, job)
    assert r.status_code == 200, r.text
    done = r.json()
    assert done["status"] == "committed"
    s = done["summary"]
    assert (s["created"], s["rejected"], s["skipped_duplicates"], s["skipped_by_choice"]) == (
        3,
        0,
        0,
        0,
    )
    members = owner.get("/org/members", params={"import_id": job["id"], "include_archived": True})
    by_name = {m["last_name"]: m for m in members.json()["items"]}
    assert set(by_name) == {"Schmidt", "Becker", "Clausen"}
    anna = owner.get(f"/org/members/{by_name['Schmidt']['id']}").json()
    assert anna["member_number"] == "7"
    assert anna["birth_date"] == "1990-04-03"
    assert anna["email"] == "anna@example.de"
    assert anna["category_name"] == "Erwachsene"
    assert [d["name"] for d in anna["departments"]] == ["Fußball"]
    assert anna["status"] == "aktiv"
    # Automatic numbers continue after the highest number, including the file's own.
    assert by_name["Becker"]["member_number"] == "10"
    assert by_name["Becker"]["status"] == "antrag"
    carla = owner.get(f"/org/members/{by_name['Clausen']['id']}").json()
    assert (carla["status"], carla["exit_date"]) == ("beendet", "2023-12-31")
    with owner_engine.connect() as conn:
        assert (
            conn.scalar(
                text("SELECT count(*) FROM persons WHERE source_import_id = :j"), {"j": job["id"]}
            )
            == 3
        )
    created = {x["row_no"]: x["member_id"] for x in rows(owner, job).values()}
    assert set(created.values()) == {m["id"] for m in by_name.values()}


def test_rows_with_errors_are_rejected_and_the_rest_imported(owner):
    job = prepared(owner, "1;Anna;Schmidt;;;;;;", "2;;Leer;;;;;;", "3;Ben;Becker;;kein-at;;;;")
    s = commit(owner, job).json()["summary"]
    assert (s["created"], s["rejected"]) == (1, 2)
    assert owner.get("/org/members").json()["total"] == 1


def test_commit_is_audited_without_personal_values(owner):
    job = prepared(owner, "1;Anna;Schmidt;03.04.1990;anna@example.de;;;;")
    commit(owner, job)
    events = owner.get("/org/audit-events").json()
    member = [e for e in events if e["entity"] == "member"]
    assert len(member) == 1
    assert member[0]["diff"]["import_id"] == job["id"]
    assert member[0]["diff"]["fields"] == [
        "birth_date",
        "country",
        "email",
        "first_name",
        "last_name",
    ]
    imp = [e["action"] for e in events if e["entity"] == "import"]
    assert imp[0] == "commit"
    dump = str(events)
    assert "Schmidt" not in dump and "anna@example.de" not in dump and "1990" not in dump


def test_commit_is_all_or_nothing(owner, owner_engine, monkeypatch):
    from app import audit

    job = prepared(owner, "1;Anna;Schmidt;;;;Fußball;;", "2;Ben;Becker;;;;;;")

    def boom(*a, **kw):
        raise RuntimeError("injected failure after members were written")

    monkeypatch.setattr(audit, "record_many", boom)
    with pytest.raises(RuntimeError, match="injected"):
        commit(owner, job)
    assert member_rows(owner_engine) == (0, 0)
    with owner_engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM membership_departments")) == 0
    assert owner.get(f"/org/imports/{job['id']}").json()["status"] == "validated"

    monkeypatch.undo()
    assert commit(owner, job).json()["summary"]["created"] == 2


def test_import_can_only_be_committed_once(owner):
    job = prepared(owner, "1;Anna;Schmidt;;;;;;")
    assert commit(owner, job).status_code == 200
    for r in (
        commit(owner, job),
        map_columns(owner, job),
        owner.post(f"/org/imports/{job['id']}/cancel"),
        owner.post(
            f"/org/imports/{job['id']}/rows/action", json={"row_nos": [2], "action": "skip"}
        ),
    ):
        assert (r.status_code, r.json()["detail"]) == (409, "import_closed")
    assert owner.get("/org/members").json()["total"] == 1


def test_commit_needs_a_mapping(owner):
    job = uploaded(owner, csv_bytes("1;Anna;Schmidt;;;;;;"))
    r = commit(owner, job)
    assert (r.status_code, r.json()["detail"]) == (409, "mapping_required")


def test_reimporting_the_same_file_creates_nothing_new(owner):
    lines = ("1;Anna;Schmidt;;anna@example.de;;;;", "2;Ben;Becker;;;;;;")
    commit(owner, prepared(owner, *lines))
    again = prepared(owner, *lines)
    assert again["summary"]["duplicates"] == 2 and again["summary"]["to_create"] == 0
    s = commit(owner, again).json()["summary"]
    assert (s["created"], s["skipped_duplicates"]) == (0, 2)
    assert owner.get("/org/members").json()["total"] == 2


# --- Duplicates ------------------------------------------------------------------------


def test_duplicates_against_existing_members(owner):
    existing = add_member(owner, member_number="5", email="max@example.de", birth_date="1980-01-01")
    add_member(owner, first_name="Erika", last_name="Muster")
    job = prepared(
        owner,
        "5;Neu;Person;;;;;;",  # same number: certain
        "16;Maxi;Anders;;MAX@example.de;;;;",  # same e-mail: likely
        "17;max;mustermann;01.01.1980;;;;;",  # same name and birth date: likely
        "18;Erika;Muster;;;;;;",  # same name only: warning, imported
    )
    r = rows(owner, job)
    assert r[2]["duplicate"]["reason"] == "member_number" and r[2]["duplicate"]["certain"]
    assert r[2]["duplicate"]["member_id"] == existing["id"]
    assert r[2]["duplicate"]["member_number"] == "5"
    assert r[2]["duplicate"]["message"].startswith("Duplikat: gleiche Mitgliedsnummer")
    assert r[3]["duplicate"]["reason"] == "email" and not r[3]["duplicate"]["certain"]
    assert r[4]["duplicate"]["reason"] == "name_birth_date"
    assert r[5]["duplicate"] is None
    assert [w["code"] for w in r[5]["warnings"]] == ["same_name_exists"]
    assert [x["action"] for x in r.values()] == ["skip", "skip", "skip", "create"]
    assert job["summary"]["duplicates"] == 3 and job["summary"]["to_create"] == 1
    assert sorted(rows(owner, job, "duplicates")) == [2, 3, 4]


def test_ended_and_archived_members_still_count_as_duplicates(owner):
    m = add_member(owner, member_number="5")
    owner.post(
        f"/org/members/{m['id']}/status", json={"status": "beendet", "effective_date": "2024-01-01"}
    )
    owner.post(f"/org/members/{m['id']}/archive")
    job = prepared(owner, "5;Max;Mustermann;;;;;;")
    assert rows(owner, job)[2]["duplicate"]["reason"] == "member_number"


def test_duplicates_within_the_file(owner):
    job = prepared(
        owner,
        "1;Anna;Schmidt;01.01.1990;familie@example.de;;;;",
        "1;Ben;Becker;;;;;;",  # same number as row 2
        ";Carl;Schmidt;;familie@example.de;;;;",  # same e-mail as row 2
        ";anna;SCHMIDT;01.01.1990;;;;;",  # same name and birth date as row 2
        ";Anna;Schmidt;;;;;;",  # same name only
    )
    r = rows(owner, job)
    assert r[2]["duplicate"] is None and r[2]["action"] == "create"
    assert (r[3]["duplicate"]["reason"], r[3]["duplicate"]["row_no"]) == ("file_member_number", 2)
    assert r[3]["duplicate"]["certain"]
    assert (r[4]["duplicate"]["reason"], r[4]["duplicate"]["row_no"]) == ("file_email", 2)
    assert r[4]["duplicate"]["message"].endswith("(Zeile 2)")
    assert r[5]["duplicate"]["reason"] == "file_name_birth_date"
    assert "same_name_in_file" in [w["code"] for w in r[6]["warnings"]]
    assert r[6]["action"] == "create"


def test_likely_duplicates_can_be_taken_in_on_purpose(owner):
    add_member(owner, email="familie@example.de")
    job = prepared(owner, "101;Lena;Mustermann;;familie@example.de;;;;")
    url = f"/org/imports/{job['id']}/rows/action"
    r = owner.post(url, json={"row_nos": [2], "action": "create"})
    assert r.status_code == 200 and r.json()["summary"]["to_create"] == 1
    s = commit(owner, job).json()["summary"]
    assert s["created"] == 1
    assert owner.get("/org/members").json()["total"] == 2


def test_rows_with_errors_or_certain_duplicates_cannot_be_chosen(owner):
    add_member(owner, member_number="5")
    job = prepared(owner, "5;Neu;Person;;;;;;", "6;;Leer;;;;;;")
    url = f"/org/imports/{job['id']}/rows/action"
    r = owner.post(url, json={"row_nos": [2], "action": "create"})
    assert (r.status_code, r.json()["detail"]) == (422, "row_is_certain_duplicate")
    r = owner.post(url, json={"row_nos": [3], "action": "create"})
    assert (r.status_code, r.json()["detail"]) == (422, "row_has_errors")
    r = owner.post(url, json={"row_nos": [99], "action": "skip"})
    assert (r.status_code, r.json()["detail"]) == (422, "unknown_row")


def test_valid_rows_can_be_left_out(owner):
    job = prepared(owner, "1;Anna;Schmidt;;;;;;", "2;Ben;Becker;;;;;;")
    owner.post(f"/org/imports/{job['id']}/rows/action", json={"row_nos": [3], "action": "skip"})
    assert sorted(rows(owner, job, "skip")) == [3]
    s = commit(owner, job).json()["summary"]
    assert (s["created"], s["skipped_by_choice"]) == (1, 1)


def test_member_added_after_the_preview_is_not_duplicated(owner):
    job = prepared(owner, "101;Anna;Schmidt;;anna@example.de;;;;", "102;Ben;Becker;;;;;;")
    assert job["summary"]["to_create"] == 2
    add_member(owner, first_name="Anna", last_name="Schmidt", email="anna@example.de")
    s = commit(owner, job).json()["summary"]
    assert (s["created"], s["skipped_duplicates"]) == (1, 1)
    assert owner.get("/org/members").json()["total"] == 2
    r = rows(owner, job)
    assert r[2]["action"] == "skip" and r[2]["duplicate"]["reason"] == "email"


def test_number_taken_after_the_preview_is_not_duplicated(owner):
    job = prepared(owner, "5;Anna;Schmidt;;;;;;")
    add_member(owner, member_number="5")
    s = commit(owner, job).json()["summary"]
    assert (s["created"], s["skipped_duplicates"]) == (0, 1)


def test_chosen_likely_duplicate_is_skipped_when_the_match_changed(owner):
    job = prepared(
        owner, "101;Lena;Muster;;familie@example.de;;;;", "102;Tom;Muster;;familie@example.de;;;;"
    )
    url = f"/org/imports/{job['id']}/rows/action"
    assert owner.post(url, json={"row_nos": [3], "action": "create"}).status_code == 200
    # Before the commit someone adds a member with that e-mail by hand: the row now matches
    # an existing member, which is not what the user agreed to import.
    add_member(owner, email="familie@example.de")
    s = commit(owner, job).json()["summary"]
    assert (s["created"], s["skipped_duplicates"]) == (0, 2)


def test_rules_are_checked_again_at_commit(owner):
    cat = owner.get("/org/membership-categories").json()[0]
    job = prepared(owner, "2;Tom;Neu;;;Erwachsene;;;")
    owner.patch(f"/org/membership-categories/{cat['id']}", json={"archived": True})
    s = commit(owner, job).json()["summary"]
    assert (s["created"], s["rejected"]) == (0, 1)
    assert rows(owner, job)[2]["errors"][0]["code"] == "unknown_category"


# --- Error report ----------------------------------------------------------------------


def read_report(r) -> list[list[str]]:
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/csv")
    assert r.content.startswith(b"\xef\xbb\xbf")
    return list(csv.reader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";"))


def test_error_report_lists_rows_not_imported_with_reasons(owner):
    add_member(owner, member_number="5")
    job = prepared(
        owner,
        "1;Anna;Schmidt;31.02.1990;;;;;",
        "5;Ben;Becker;;;;;;",
        "6;Carl;Clausen;;;;;;",
        "7;Dora;Dorn;;;;;;",
    )
    owner.post(f"/org/imports/{job['id']}/rows/action", json={"row_nos": [5], "action": "skip"})
    commit(owner, job)
    r = owner.get(f"/org/imports/{job['id']}/error-report")
    assert 'filename="fehlerbericht-mitglieder.csv"' in r.headers["content-disposition"]
    lines = read_report(r)
    assert lines[0][:4] == ["Zeile", "Ergebnis", "Grund", "Mitgliedsnr."]
    body = {line[0]: line for line in lines[1:]}
    assert set(body) == {"2", "3", "5"}
    assert body["2"][1] == "Fehler" and "Geburtsdatum: Kein gültiges Datum" in body["2"][2]
    assert body["3"][1] == "Duplikat" and "Mitgliedsnummer 5" in body["3"][2]
    assert body["5"][1:3] == ["Ausgelassen", "Beim Import abgewählt"]
    assert body["2"][3:6] == ["1", "Anna", "Schmidt"]


def test_error_report_neutralises_formulas(owner):
    job = prepared(
        owner,
        "=cmd|' /C calc'!A0;+Anna;-Schmidt;@SUM(1);kein-at;;;;",
    )
    lines = read_report(owner.get(f"/org/imports/{job['id']}/error-report"))
    row = lines[1]
    for cell in row:
        assert not cell.startswith(("=", "+", "-", "@")), cell
    assert row[3] == '\'=HYPERLINK("http://evil.example"' or row[3].startswith("'=")
    assert row[4:7] == ["'+Anna", "'-Schmidt", "'@SUM(1)"]


def test_error_report_before_mapping_and_after_cancel(owner):
    job = uploaded(owner, csv_bytes("1;Anna;Schmidt;;;;;;"))
    r = owner.get(f"/org/imports/{job['id']}/error-report")
    assert (r.status_code, r.json()["detail"]) == (409, "mapping_required")
    map_columns(owner, job)
    owner.post(f"/org/imports/{job['id']}/cancel")
    r = owner.get(f"/org/imports/{job['id']}/error-report")
    assert (r.status_code, r.json()["detail"]) == (410, "import_purged")


# --- Purge (decision D8) ---------------------------------------------------------------


def test_purge_deletes_raw_rows_of_expired_imports_only(owner, owner_engine, app_engine):
    old = prepared(owner, "1;Anna;Schmidt;;;;;;")
    commit(owner, old)
    fresh = prepared(owner, "2;Ben;Becker;;;;;;")
    other = signed_in("b@club-b.de", "Bernd")
    create_org(other, "Club B e.V.")
    other_old = uploaded(other, csv_bytes("1;Kim;Klein;;;;;;"))
    with owner_engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE import_jobs SET purge_after = now() - interval '1 day' WHERE id IN (:a, :b)"
            ),
            {"a": old["id"], "b": other_old["id"]},
        )
    # The scheduled job runs with the API's database role and no organisation context.
    with app_engine.begin() as conn:
        assert conn.scalar(text("SELECT purge_expired_imports()")) == 2
        assert conn.scalar(text("SELECT purge_expired_imports()")) == 0
    with owner_engine.connect() as conn:
        left = conn.scalars(text("SELECT DISTINCT import_id::text FROM import_rows")).all()
    assert left == [fresh["id"]]
    purged = owner.get(f"/org/imports/{old['id']}").json()
    assert purged["purged"] is True and purged["sample"] == []
    assert purged["summary"]["created"] == 1
    assert owner.get(f"/org/imports/{old['id']}/error-report").status_code == 410
    # The members it created stay, and still point to their import.
    assert owner.get("/org/members", params={"import_id": old["id"]}).json()["total"] == 1


# --- Access ----------------------------------------------------------------------------


def test_commit_and_report_need_members_import(owner):
    job = prepared(owner, "1;Anna;Schmidt;;;;;;")
    kasse = add_user(owner, "kasse@club.de", "kassenwart")
    for r in (
        commit(kasse, job),
        kasse.get(f"/org/imports/{job['id']}/error-report"),
        kasse.post(
            f"/org/imports/{job['id']}/rows/action", json={"row_nos": [2], "action": "skip"}
        ),
    ):
        assert (r.status_code, r.json()["detail"]) == (403, "missing_permission:members.import")
    assert owner.get("/org/members").json()["total"] == 0


def test_other_club_cannot_commit_or_read_report(owner):
    job = prepared(owner, "1;Anna;Schmidt;;;;;;")
    other = signed_in("b@club-b.de", "Bernd")
    create_org(other, "Club B e.V.")
    assert commit(other, job).status_code == 404
    assert other.get(f"/org/imports/{job['id']}/error-report").status_code == 404
    assert other.get("/org/members").json()["total"] == 0
    assert owner.get(f"/org/imports/{job['id']}").json()["status"] == "validated"


def test_duplicates_are_only_searched_in_the_own_club(owner):
    other = signed_in("b@club-b.de", "Bernd")
    create_org(other, "Club B e.V.")
    add_member(other, member_number="1", email="anna@example.de")
    job = prepared(owner, "1;Anna;Schmidt;;anna@example.de;;;;")
    assert rows(owner, job)[2]["duplicate"] is None
    assert commit(owner, job).json()["summary"]["created"] == 1


def test_module_off_blocks_commit(owner):
    job = prepared(owner, "1;Anna;Schmidt;;;;;;")
    owner.patch("/org", json={"enabled_modules": []})
    r = commit(owner, job)
    assert (r.status_code, r.json()["detail"]) == (403, "module_disabled:members")
