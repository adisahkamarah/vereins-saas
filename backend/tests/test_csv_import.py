"""Unit tests of CSV parsing, mapping suggestions and row validation (no database)."""

from datetime import date, timedelta

import pytest

from app import csv_import as ci

EXCEL_HEADER = (
    "Mitgliedsnr.;Anrede;Vorname;Nachname;Geburtsdatum;Straße;Hausnr.;PLZ;Ort;E-Mail;Eintritt"
)


def excel_bytes(*lines: str) -> bytes:
    """A file as German Excel saves "CSV (Trennzeichen-getrennt)": Windows-1252, ; and CRLF."""
    return "\r\n".join([EXCEL_HEADER, *lines]).encode("cp1252") + b"\r\n"


# --- Reading ---------------------------------------------------------------------------


def test_german_excel_file_is_read():
    p = ci.parse(
        excel_bytes("1;Frau;Jürgen;Weiß;01.02.1980;Hauptstraße;5a;1067;Dresden;;01.01.2020")
    )
    assert p.encoding == "windows-1252"
    assert p.delimiter == ";"
    assert p.header[3] == "Nachname" and p.header[5] == "Straße"
    assert p.rows == [
        (
            2,
            [
                "1",
                "Frau",
                "Jürgen",
                "Weiß",
                "01.02.1980",
                "Hauptstraße",
                "5a",
                "1067",
                "Dresden",
                "",
                "01.01.2020",
            ],
        )
    ]


def test_utf8_with_bom_and_comma():
    p = ci.parse("﻿Vorname,Nachname\nÄnne,Müller\n".encode())
    assert (p.encoding, p.delimiter, p.header) == ("utf-8-bom", ",", ["Vorname", "Nachname"])
    assert p.rows == [(2, ["Änne", "Müller"])]


def test_utf8_without_bom_and_tab():
    p = ci.parse("Vorname\tNachname\nÖzlem\tŞahin\n".encode())
    assert (p.encoding, p.delimiter) == ("utf-8", "\t")
    assert p.rows[0][1] == ["Özlem", "Şahin"]


def test_utf16_with_bom():
    p = ci.parse("Vorname\tNachname\nJosé\tGarcía\n".encode("utf-16"))
    assert p.encoding == "utf-16"
    assert p.rows[0][1] == ["José", "García"]


def test_quoted_cells_with_separator_and_line_break():
    p = ci.parse(
        'Vorname;Nachname;Bemerkung\nAnna;Schmidt;"Zahlt bar; jährlich\nseit 2019"\n'.encode()
    )
    assert p.rows == [(3, ["Anna", "Schmidt", "Zahlt bar; jährlich\nseit 2019"])]


def test_blank_lines_and_trailing_empty_header_cells_are_ignored():
    p = ci.parse(b"Vorname;Nachname;;\n\n;;;\nAnna;Schmidt;;\n")
    assert p.header == ["Vorname", "Nachname"]
    assert [r[0] for r in p.rows] == [4]


def test_empty_header_cells_get_a_name():
    p = ci.parse(b"Vorname;;Nachname\nA;x;B\n")
    assert p.header == ["Vorname", "Spalte 2", "Nachname"]


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"", "empty_file"),
        (b"\n\n", "empty_file"),
        (b"Vorname;Nachname\n", "no_data_rows"),
        (b"just one column\nvalue\n", "delimiter_not_detected"),
        (b"Vorname;Nachname\nA;\x00B\n", "not_a_text_file"),
        (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR", "not_a_text_file"),
        (b'Vorname;Nachname\n"A;B\n', "malformed_csv"),
        (b"Vorname;Nachname\nA;" + b"x" * 5001 + b"\n", "cell_too_long"),
        (
            ";".join(f"c{i}" for i in range(61)).encode() + b"\n" + b"a;" * 60 + b"a\n",
            "too_many_columns",
        ),
    ],
)
def test_unusable_files_are_rejected(data, code):
    with pytest.raises(ci.ImportFileError, match=code):
        ci.parse(data)


def test_undecodable_bytes_are_rejected():
    # 0x81 is undefined in Windows-1252 and invalid as UTF-8.
    with pytest.raises(ci.ImportFileError, match="unsupported_encoding"):
        ci.parse(b"Vorname;Nachname\nA;\x81\n")


def test_row_and_size_limits():
    ok = b"Vorname;Nachname\n" + b"A;B\n" * ci.MAX_ROWS
    assert len(ci.parse(ok).rows) == ci.MAX_ROWS
    with pytest.raises(ci.ImportFileError, match="too_many_rows"):
        ci.parse(ok + b"A;B\n")
    with pytest.raises(ci.ImportFileError, match="file_too_large"):
        ci.parse(b"Vorname;Nachname\n" + b"x" * ci.MAX_FILE_BYTES)


def test_formula_cells_are_kept_as_plain_text():
    p = ci.parse(b'Vorname;Nachname\n=HYPERLINK("http://x");@SUM(A1)\n')
    assert p.rows[0][1] == ['=HYPERLINK("http://x")', "@SUM(A1)"]


# --- Mapping ---------------------------------------------------------------------------


def test_german_headers_are_suggested():
    header = ci.parse(excel_bytes("1;;A;B;;;;;;;")).header
    assert ci.suggest_mapping(header) == [
        "member_number",
        "salutation",
        "first_name",
        "last_name",
        "birth_date",
        "street",
        "house_number",
        "postal_code",
        "city",
        "email",
        "entry_date",
    ]


def test_each_field_is_suggested_once_and_unknown_headers_stay_unmapped():
    assert ci.suggest_mapping(["Name", "Nachname", "Lieblingsfarbe", "Sparte", "Abteilung"]) == [
        "last_name",
        None,
        None,
        "departments",
        None,
    ]


@pytest.mark.parametrize(
    ("columns", "code"),
    [
        (["first_name"], "mapping_width_mismatch"),
        (["first_name", "first_name"], "field_mapped_twice"),
        (["first_name", None], "name_fields_required"),
        (["first_name", "iban"], "unknown_field"),
    ],
)
def test_invalid_mappings(columns, code):
    with pytest.raises(ValueError, match=code):
        ci.check_mapping(columns, 2)


def test_house_number_needs_street():
    with pytest.raises(ValueError, match="house_number_needs_street"):
        ci.check_mapping(["first_name", "last_name", "house_number"], 3)


# --- Validation ------------------------------------------------------------------------

COLS = [
    "member_number",
    "first_name",
    "last_name",
    "birth_date",
    "email",
    "street",
    "house_number",
    "postal_code",
    "city",
    "country",
    "category",
    "status",
    "entry_date",
    "exit_date",
    "departments",
    "phone",
]
LOOKUPS = ci.Lookups(
    categories={"erwachsene": "cat-1"},
    departments={"fußball": ["dep-1"], "tennis": ["dep-2"], "jugend": ["dep-3", "dep-4"]},
)


def row(**values) -> list[str]:
    return [values.get(c, "") for c in COLS]


def check(**values) -> ci.RowResult:
    return ci.validate_row(row(**values), COLS, LOOKUPS, ci.Options())


def codes(r: ci.RowResult) -> set[tuple[str | None, str]]:
    return {(e["field"], e["code"]) for e in r.errors}


def test_valid_row_is_normalised():
    r = check(
        member_number="17",
        first_name="  Anna ",
        last_name="Schmidt",
        birth_date="3.4.1990",
        email="Anna@Example.DE",
        street="Hauptstraße",
        house_number="5a",
        postal_code="1067",
        city="Dresden",
        country="Deutschland",
        category="Erwachsene",
        status="Aktiv",
        entry_date="2020-01-15",
        departments="Fußball, tennis",
        phone="0351 123456",
    )
    assert r.errors == []
    assert r.normalized == {
        "member_number": "17",
        "first_name": "Anna",
        "last_name": "Schmidt",
        "birth_date": "1990-04-03",
        "email": "anna@example.de",
        "street": "Hauptstraße 5a",
        "postal_code": "01067",
        "city": "Dresden",
        "country": "DE",
        "category_id": "cat-1",
        "status": "aktiv",
        "entry_date": "2020-01-15",
        "department_ids": ["dep-1", "dep-2"],
        "phone": "0351 123456",
    }
    assert [w["code"] for w in r.warnings] == ["postal_code_zero_added"]


def test_minimal_row_uses_defaults():
    r = ci.validate_row(["Anna", "Schmidt"], ["first_name", "last_name"], LOOKUPS, ci.Options())
    assert r.normalized == {
        "first_name": "Anna",
        "last_name": "Schmidt",
        "country": "DE",
        "status": "aktiv",
    }
    assert r.warnings == []
    r = ci.validate_row(
        ["Anna", "Schmidt"],
        ["first_name", "last_name"],
        LOOKUPS,
        ci.Options(default_status="antrag", default_country="AT"),
    )
    assert (r.normalized["status"], r.normalized["country"]) == ("antrag", "AT")


def test_excel_date_with_time_is_accepted():
    assert (
        check(first_name="A", last_name="B", birth_date="03.04.1990 00:00").normalized["birth_date"]
        == "1990-04-03"
    )


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (
            {"first_name": "", "last_name": ""},
            {("first_name", "required"), ("last_name", "required")},
        ),
        ({"last_name": "x" * 101}, {("last_name", "too_long")}),
        ({"email": "kein-at-zeichen"}, {("email", "invalid_email")}),
        ({"phone": "abc"}, {("phone", "invalid_phone")}),
        ({"postal_code": "123"}, {("postal_code", "invalid_postal_code")}),
        ({"postal_code": "1234A"}, {("postal_code", "invalid_postal_code")}),
        ({"member_number": "#1"}, {("member_number", "invalid_member_number")}),
        ({"birth_date": "31.02.1990"}, {("birth_date", "invalid_date")}),
        ({"birth_date": "01/02/1990"}, {("birth_date", "invalid_date")}),
        ({"birth_date": "01.02.90"}, {("birth_date", "date_two_digit_year")}),
        ({"birth_date": "01.01.1890"}, {("birth_date", "invalid_birth_date")}),
        (
            {"birth_date": "01.01.2000", "entry_date": "01.01.1999"},
            {("entry_date", "entry_before_birth")},
        ),
        (
            {"entry_date": "01.01.2020", "exit_date": "01.01.2019"},
            {("exit_date", "exit_before_entry")},
        ),
        ({"status": "beendet"}, {("exit_date", "exit_date_required")}),
        (
            {"status": "aktiv", "exit_date": "01.01.2020"},
            {("exit_date", "exit_date_needs_ended_status")},
        ),
        ({"status": "verstorben"}, {("status", "invalid_status")}),
        ({"country": "Atlantis"}, {("country", "invalid_country")}),
        ({"category": "Ehrenmitglied"}, {("category", "unknown_category")}),
        ({"departments": "Fußball, Golf"}, {("departments", "unknown_department")}),
        ({"departments": "Jugend"}, {("departments", "ambiguous_department")}),
    ],
)
def test_row_errors(values, expected):
    r = check(**{"first_name": "Anna", "last_name": "Schmidt", **values})
    assert codes(r) == expected
    assert r.normalized is None
    assert all(e["column"] == COLS.index(e["field"]) for e in r.errors)


def test_future_birth_date_is_rejected():
    tomorrow = (date.today() + timedelta(days=1)).strftime("%d.%m.%Y")
    assert codes(check(first_name="A", last_name="B", birth_date=tomorrow)) == {
        ("birth_date", "invalid_birth_date")
    }


def test_exit_date_without_status_means_ended():
    r = check(first_name="A", last_name="B", exit_date="31.12.2023")
    assert r.normalized["status"] == "beendet"
    assert r.normalized["exit_date"] == "2023-12-31"


def test_foreign_postcode_is_not_checked_as_german():
    r = check(first_name="A", last_name="B", country="AT", postal_code="1010")
    assert r.normalized["postal_code"] == "1010"
    assert "postal_code_zero_added" not in {w["code"] for w in r.warnings}


def test_extra_values_beyond_header_are_an_error_but_empty_ones_are_not():
    cols = ["first_name", "last_name"]
    assert ci.validate_row(["A", "B", "", " "], cols, LOOKUPS, ci.Options()).errors == []
    r = ci.validate_row(["A", "B", "C"], cols, LOOKUPS, ci.Options())
    assert [e["code"] for e in r.errors] == ["too_many_values"]


def test_short_rows_are_padded():
    r = ci.validate_row(["A"], ["first_name", "last_name"], LOOKUPS, ci.Options())
    assert codes(r) == {("last_name", "required")}


def test_mapped_but_empty_member_number_warns():
    r = check(first_name="A", last_name="B")
    assert [w["code"] for w in r.warnings] == ["member_number_will_be_assigned"]


def test_every_code_has_a_german_message():
    used = {
        "required",
        "too_long",
        "too_many_values",
        "invalid_member_number",
        "invalid_email",
        "invalid_phone",
        "invalid_country",
        "invalid_postal_code",
        "postal_code_zero_added",
        "invalid_date",
        "date_two_digit_year",
        "invalid_birth_date",
        "entry_before_birth",
        "exit_before_entry",
        "invalid_status",
        "exit_date_required",
        "exit_date_needs_ended_status",
        "unknown_category",
        "unknown_department",
        "ambiguous_department",
        "member_number_will_be_assigned",
    }
    assert used <= set(ci.MESSAGES)


# --- Duplicates and the error report ---------------------------------------------------


def n(first, last, **kw):
    return {"first_name": first, "last_name": last, **kw}


def test_duplicate_priority_number_before_email_before_name_and_birth_date():
    ex = ci.Existing(
        numbers={"5": "m5"},
        emails={"a@x.de": "ma"},
        name_birth={("anna", "schmidt", "1990-01-01"): "mn"},
        names={("erika", "muster")},
    )
    dups, warns = ci.find_duplicates(
        [
            (2, n("X", "Y", member_number="5", email="a@x.de")),
            (3, n("Anna", "Schmidt", email="a@x.de", birth_date="1990-01-01")),
            (4, n(" anna ", "SCHMIDT", birth_date="1990-01-01")),
            (5, n("Erika", "Muster")),
            (6, None),
        ],
        ex,
    )
    assert {k: (d.reason, d.member_id, d.certain) for k, d in dups.items()} == {
        2: ("member_number", "m5", True),
        3: ("email", "ma", False),
        4: ("name_birth_date", "mn", False),
    }
    assert warns == {5: ["same_name_exists"]}


def test_file_duplicates_point_to_the_first_row():
    dups, _ = ci.find_duplicates(
        [
            (2, n("A", "B", member_number="1", email="f@x.de")),
            (3, n("C", "D", member_number="1")),
            (4, n("E", "F", email="f@x.de")),
            (5, n("G", "H", email="f@x.de")),
        ],
        ci.Existing(),
    )
    assert {k: (d.reason, d.row_no) for k, d in dups.items()} == {
        3: ("file_member_number", 2),
        4: ("file_email", 2),
        5: ("file_email", 2),
    }


@pytest.mark.parametrize(
    ("cell", "safe"),
    [
        ("=1+1", "'=1+1"),
        ("+49 30 1234", "'+49 30 1234"),
        ("-5", "'-5"),
        ("@SUM(A1)", "'@SUM(A1)"),
        ("\t=1", "'\t=1"),
        ("Anna", "Anna"),
        ("", ""),
        ("a=b", "a=b"),
    ],
)
def test_neutralise(cell, safe):
    assert ci.neutralise(cell) == safe


def test_report_csv_is_excel_friendly():
    out = ci.report_csv(["Zeile", "Grund"], [["2", "=HYPERLINK(1)"], ["3", "a;b"]])
    assert out.startswith(b"\xef\xbb\xbf")
    assert out.decode("utf-8-sig") == 'Zeile;Grund\r\n2;\'=HYPERLINK(1)\r\n3;"a;b"\r\n'
