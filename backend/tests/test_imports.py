"""Member import, part 1 (increment 2.4): upload, mapping, validation, preview.

The preview must never write member data, and every step is tenant-isolated and limited
to roles with members.import that see all members."""

import pytest
from sqlalchemy import text

from tests.helpers import add_user, create_org, signed_in

EXCEL = (
    "Mitgliedsnr.;Vorname;Nachname;Geburtsdatum;Straße;PLZ;Ort;E-Mail;Kategorie;Eintritt\r\n"
    "1;Jürgen;Weiß;01.02.1980;Hauptstraße 5;1067;Dresden;jw@example.de;Erwachsene;01.01.2020\r\n"
    "2;Anna;Schmidt;31.02.1990;Ringweg 1;10115;Berlin;anna(at)example.de;Erwachsene;\r\n"
    ";Özlem;Şahin;;;;;;;\r\n"
)


def excel_bytes(content: str = EXCEL) -> bytes:
    # Ş is not in Windows-1252: such files come as UTF-8 from newer Excel versions.
    try:
        return content.encode("cp1252")
    except UnicodeEncodeError:
        return content.encode("utf-8-sig")


@pytest.fixture
def owner():
    c = signed_in("vorstand@club.de", "Vera Vorstand")
    create_org(c)
    c.post("/org/membership-categories", json={"name": "Erwachsene"})
    return c


def upload(c, data: bytes | None = None, name: str = "mitglieder.csv"):
    return c.post(
        "/org/imports",
        params={"file_name": name},
        content=excel_bytes() if data is None else data,
        headers={"Content-Type": "text/csv"},
    )


def uploaded(c, data: bytes | None = None) -> dict:
    r = upload(c, data)
    assert r.status_code == 201, r.text
    return r.json()


def map_columns(c, job: dict, columns=None, **opts):
    return c.put(
        f"/org/imports/{job['id']}/mapping",
        json={"columns": columns or job["suggested_mapping"], **opts},
    )


def member_rows(engine) -> tuple[int, int]:
    with engine.connect() as conn:
        return (
            conn.scalar(text("SELECT count(*) FROM persons")),
            conn.scalar(text("SELECT count(*) FROM memberships")),
        )


# --- Upload ----------------------------------------------------------------------------


def test_upload_detects_format_and_suggests_mapping(owner):
    job = uploaded(owner)
    assert job["status"] == "uploaded"
    assert (job["encoding"], job["delimiter"], job["row_count"]) == ("utf-8-bom", ";", 3)
    assert job["header"][2] == "Nachname"
    assert job["suggested_mapping"] == [
        "member_number",
        "first_name",
        "last_name",
        "birth_date",
        "street",
        "postal_code",
        "city",
        "email",
        "category",
        "entry_date",
    ]
    assert job["mapping"] is None and job["summary"] is None
    assert job["sample"][0][1] == "Jürgen"
    assert len(job["sample"]) == 3
    assert owner.get(f"/org/imports/{job['id']}").json() == job


def test_upload_of_windows_1252_file(owner):
    job = uploaded(owner, "Vorname;Nachname;Ort\r\nJürgen;Weiß;Köln\r\n".encode("cp1252"))
    assert job["encoding"] == "windows-1252"
    assert job["sample"] == [["Jürgen", "Weiß", "Köln"]]


@pytest.mark.parametrize(
    ("data", "name", "code", "detail"),
    [
        (b"Vorname;Nachname\nA;B\n", "mitglieder.xlsx", 422, "csv_file_required"),
        (b"Vorname;Nachname\nA;B\n", "../../etc/passwd", 422, "csv_file_required"),
        (b"", "x.csv", 422, "empty_file"),
        (b"Vorname;Nachname\n", "x.csv", 422, "no_data_rows"),
        (b"PK\x03\x04\x00\x00binary", "x.csv", 422, "not_a_text_file"),
        (b"Vorname;Nachname\n" + b"A;B\n" * 5001, "x.csv", 413, "too_many_rows"),
        (b"x" * (5 * 1024 * 1024 + 1), "x.csv", 413, "file_too_large"),
    ],
)
def test_unusable_uploads_are_rejected_and_nothing_is_stored(
    owner, owner_engine, data, name, code, detail
):
    r = upload(owner, data, name)
    assert (r.status_code, r.json()["detail"]) == (code, detail)
    assert owner.get("/org/imports").json() == []


def test_file_name_is_reduced_to_its_base_name(owner):
    r = upload(owner, name="C:\\Users\\vera\\Desktop\\liste.CSV")
    assert r.status_code == 201 and r.json()["file_name"] == "liste.CSV"


def test_uploads_are_listed_newest_first(owner):
    first = uploaded(owner)
    second = uploaded(owner)
    assert [j["id"] for j in owner.get("/org/imports").json()] == [second["id"], first["id"]]


# --- Mapping, validation and preview ---------------------------------------------------


def test_mapping_validates_every_row_without_writing_members(owner, owner_engine):
    job = uploaded(owner)
    r = map_columns(owner, job)
    assert r.status_code == 200, r.text
    job = r.json()
    assert job["status"] == "validated"
    assert job["summary"] == {
        "total": 3,
        "valid": 2,
        "invalid": 1,
        "with_warnings": 2,
        "duplicates": 0,
        "to_create": 2,
        "created": None,
        "skipped_duplicates": None,
        "skipped_by_choice": None,
        "rejected": None,
    }
    assert member_rows(owner_engine) == (0, 0)
    assert owner.get("/org/members").json()["total"] == 0

    rows = owner.get(f"/org/imports/{job['id']}/rows").json()
    assert rows["total"] == 3
    first, second, third = rows["items"]
    assert first["row_no"] == 2
    assert first["normalized"]["postal_code"] == "01067"
    assert first["normalized"]["category_id"]
    assert [w["code"] for w in first["warnings"]] == ["postal_code_zero_added"]
    assert first["warnings"][0]["message"] == "Führende Null der Postleitzahl ergänzt"
    assert second["normalized"] is None
    assert {(e["field"], e["code"]) for e in second["errors"]} == {
        ("birth_date", "invalid_date"),
        ("email", "invalid_email"),
    }
    assert all(e["message"] for e in second["errors"])
    assert third["errors"] == [] and third["normalized"]["first_name"] == "Özlem"
    assert [w["code"] for w in third["warnings"]] == ["member_number_will_be_assigned"]


def test_preview_filters(owner):
    job = map_columns(owner, uploaded(owner)).json()
    url = f"/org/imports/{job['id']}/rows"

    def nos(only):
        return [r["row_no"] for r in owner.get(url, params={"only": only}).json()["items"]]

    assert nos("valid") == [2, 4]
    assert nos("invalid") == [3]
    assert nos("warnings") == [2, 4]
    page = owner.get(url, params={"page": 2, "page_size": 2}).json()
    assert [r["row_no"] for r in page["items"]] == [4] and page["total"] == 3


def test_filters_need_a_mapping_first(owner):
    job = uploaded(owner)
    r = owner.get(f"/org/imports/{job['id']}/rows", params={"only": "invalid"})
    assert (r.status_code, r.json()["detail"]) == (409, "mapping_required")
    assert owner.get(f"/org/imports/{job['id']}/rows").json()["total"] == 3


def test_mapping_can_be_changed_and_rows_are_checked_again(owner):
    job = uploaded(owner)
    cols = job["suggested_mapping"]
    map_columns(owner, job)
    # Ignore the broken columns: now every row is valid.
    ignore = {"birth_date", "email"}
    job = map_columns(owner, job, [None if c in ignore else c for c in cols]).json()
    assert job["summary"]["valid"] == 3
    assert job["mapping"] == [None if c in ignore else c for c in cols]


def test_mapping_options(owner):
    job = uploaded(owner, b"Vorname;Nachname\nAnna;Schmidt\n")
    job = map_columns(owner, job, default_status="antrag", default_country="AT").json()
    assert job["options"] == {"default_status": "antrag", "default_country": "AT"}
    row = owner.get(f"/org/imports/{job['id']}/rows").json()["items"][0]
    assert (row["normalized"]["status"], row["normalized"]["country"]) == ("antrag", "AT")


@pytest.mark.parametrize(
    ("columns", "status", "detail"),
    [
        (["first_name", "last_name"], 422, "mapping_width_mismatch"),
        (["first_name"] + [None] * 9, 422, "name_fields_required"),
        (["first_name", "first_name"] + [None] * 8, 422, "field_mapped_twice"),
    ],
)
def test_invalid_mappings_are_rejected(owner, columns, status, detail):
    job = uploaded(owner)
    r = map_columns(owner, job, columns)
    assert (r.status_code, r.json()["detail"]) == (status, detail)
    assert owner.get(f"/org/imports/{job['id']}").json()["status"] == "uploaded"


def test_unknown_target_fields_are_rejected(owner):
    job = uploaded(owner)
    r = map_columns(owner, job, ["iban", "first_name", "last_name"] + [None] * 7)
    assert r.status_code == 422


def test_categories_and_departments_are_matched_by_name(owner):
    owner.post("/org/departments", json={"name": "Fußball"})
    archived = owner.post("/org/membership-categories", json={"name": "Alt"}).json()
    owner.patch(f"/org/membership-categories/{archived['id']}", json={"archived": True})
    data = "Vorname;Nachname;Kategorie;Sparte\nA;B;erwachsene;FUSSBALL\nC;D;Alt;Fußball\n"
    job = map_columns(owner, uploaded(owner, data.encode())).json()
    rows = owner.get(f"/org/imports/{job['id']}/rows").json()["items"]
    assert rows[0]["errors"] == [
        {
            "field": "departments",
            "column": 3,
            "code": "unknown_department",
            "message": "Abteilung gibt es nicht",
        }
    ]
    assert rows[1]["errors"][0]["code"] == "unknown_category"


def test_cancel_deletes_file_content(owner, owner_engine):
    job = map_columns(owner, uploaded(owner)).json()
    r = owner.post(f"/org/imports/{job['id']}/cancel")
    assert r.status_code == 200
    assert r.json()["status"] == "cancelled" and r.json()["purged"] is True
    assert r.json()["sample"] == []
    with owner_engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM import_rows")) == 0
    assert map_columns(owner, job).status_code == 409
    assert owner.post(f"/org/imports/{job['id']}/cancel").status_code == 409


def test_import_steps_are_audited_without_personal_values(owner):
    job = map_columns(owner, uploaded(owner)).json()
    owner.post(f"/org/imports/{job['id']}/cancel")
    events = [e for e in owner.get("/org/audit-events").json() if e["entity"] == "import"]
    assert [e["action"] for e in events] == ["cancel", "validate", "upload"]
    dump = str(events)
    for value in ("Jürgen", "Weiß", "jw@example.de", "Dresden"):
        assert value not in dump


def test_purge_date_is_30_days_after_upload(owner):
    from datetime import datetime

    job = uploaded(owner)
    created = datetime.fromisoformat(job["created_at"])
    purge = datetime.fromisoformat(job["purge_after"])
    assert (purge - created).days == 30


# --- Access ----------------------------------------------------------------------------


def test_only_members_import_permission_may_import(owner):
    job = uploaded(owner)
    kassenwart = add_user(owner, "kasse@club.de", "kassenwart")  # members.manage, no import
    for r in (
        upload(kassenwart),
        kassenwart.get("/org/imports"),
        kassenwart.get(f"/org/imports/{job['id']}"),
        kassenwart.get(f"/org/imports/{job['id']}/rows"),
        map_columns(kassenwart, job),
        kassenwart.post(f"/org/imports/{job['id']}/cancel"),
    ):
        assert (r.status_code, r.json()["detail"]) == (403, "missing_permission:members.import")


def test_department_scoped_role_cannot_import(owner):
    r = owner.post(
        "/org/roles",
        json={
            "name": "Spartenimport",
            "permissions": ["members.read", "members.manage", "members.import"],
            "member_scope": "own_departments",
        },
    )
    assert r.status_code == 201, r.text
    scoped = add_user(owner, "sparte@club.de", r.json()["key"])
    r = upload(scoped)
    assert (r.status_code, r.json()["detail"]) == (403, "import_requires_all_members_scope")


def test_module_off_blocks_import(owner):
    job = uploaded(owner)
    owner.patch("/org", json={"enabled_modules": []})
    for r in (upload(owner), owner.get(f"/org/imports/{job['id']}"), map_columns(owner, job)):
        assert (r.status_code, r.json()["detail"]) == (403, "module_disabled:members")


def test_imports_are_isolated_between_clubs(owner, owner_engine):
    job = map_columns(owner, uploaded(owner)).json()
    other = signed_in("b@club-b.de", "Bernd")
    create_org(other, "Club B e.V.")
    assert other.get("/org/imports").json() == []
    for r in (
        other.get(f"/org/imports/{job['id']}"),
        other.get(f"/org/imports/{job['id']}/rows"),
        map_columns(other, job),
        other.post(
            f"/org/imports/{job['id']}/rows/action", json={"row_nos": [2], "action": "skip"}
        ),
        other.post(f"/org/imports/{job['id']}/cancel"),
    ):
        assert r.status_code == 404, r.text
    # A forged org header does not help either.
    other.headers["X-Org-Id"] = owner.headers["X-Org-Id"]
    assert other.get(f"/org/imports/{job['id']}").status_code == 403
    assert owner.get(f"/org/imports/{job['id']}/rows").json()["total"] == 3


def test_categories_of_another_club_are_not_matched(owner):
    other = signed_in("b@club-b.de", "Bernd")
    create_org(other, "Club B e.V.")
    other.post("/org/membership-categories", json={"name": "Jugend"})
    job = map_columns(owner, uploaded(owner, b"Vorname;Nachname;Kategorie\nA;B;Jugend\n")).json()
    row = owner.get(f"/org/imports/{job['id']}/rows").json()["items"][0]
    assert row["errors"][0]["code"] == "unknown_category"


def test_writes_need_the_csrf_header(owner):
    from tests.helpers import new_client

    c = new_client()
    c.cookies = owner.cookies
    c.headers.pop("X-Requested-With")
    c.headers["X-Org-Id"] = owner.headers["X-Org-Id"]
    r = c.post("/org/imports", params={"file_name": "x.csv"}, content=excel_bytes())
    assert (r.status_code, r.json()["detail"]) == (403, "csrf_header_missing")
