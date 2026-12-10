"""CSV parsing, column mapping and row validation for the member import.

Pure functions without database access, so every rule can be tested on its own.
The file is only ever read as text: nothing in it is evaluated or executed.
"""

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

from pydantic import EmailStr, TypeAdapter, ValidationError

from app.schemas_members import (
    DE_POSTCODE_RE,
    EARLIEST_BIRTH_DATE,
    MEMBER_NUMBER_RE,
    PHONE_RE,
)

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000
MAX_COLUMNS = 60
MAX_CELL_CHARS = 5000
DELIMITERS = (";", ",", "\t")


class ImportFileError(ValueError):
    """The file as a whole cannot be imported. The message is an error code."""


@dataclass
class ParsedFile:
    encoding: str
    delimiter: str
    header: list[str]
    rows: list[tuple[int, list[str]]]  # (line number in the file, cells)


# --- Reading the file ------------------------------------------------------------------


def decode(data: bytes) -> tuple[str, str]:
    """Detect the encoding: UTF-8 (with or without BOM), UTF-16 with BOM, Windows-1252."""
    if data.startswith(b"\xef\xbb\xbf"):
        candidates = ["utf-8-sig"]
    elif data.startswith((b"\xff\xfe", b"\xfe\xff")):
        candidates = ["utf-16"]
    else:
        # Windows-1252 is what Excel writes for "CSV (Trennzeichen-getrennt)" in Germany.
        candidates = ["utf-8", "cp1252"]
    for enc in candidates:
        try:
            text = data.decode(enc)
        except UnicodeDecodeError:
            continue
        if "\x00" in text:
            raise ImportFileError("not_a_text_file")
        return text, {"utf-8-sig": "utf-8-bom", "cp1252": "windows-1252"}.get(enc, enc)
    raise ImportFileError("unsupported_encoding")


def _rows(text: str, delimiter: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True))


def detect_delimiter(text: str) -> str:
    """Pick the separator that splits the first lines into the most, consistent columns."""
    sample = "\n".join(text.splitlines()[:30])
    best, best_score = None, (0, 0)
    for d in DELIMITERS:
        try:
            lines = [r for r in _rows(sample, d) if any(c.strip() for c in r)]
        except csv.Error:
            continue
        if not lines or len(lines[0]) < 2:
            continue
        width = len(lines[0])
        consistent = sum(1 for r in lines if len(r) == width)
        score = (consistent, width)
        if score > best_score:
            best, best_score = d, score
    if best is None:
        # Unparseable sample (e.g. a broken quote): fall back to counting in the first line,
        # so the parser can then report the actual problem.
        first = next((ln for ln in text.splitlines() if ln.strip()), "")
        counts = {d: first.count(d) for d in DELIMITERS}
        best = max(DELIMITERS, key=lambda d: counts[d])
        if counts[best] == 0:
            raise ImportFileError("delimiter_not_detected")
    return best
    return best


def parse(data: bytes) -> ParsedFile:
    if not data:
        raise ImportFileError("empty_file")
    if len(data) > MAX_FILE_BYTES:
        raise ImportFileError("file_too_large")
    text, encoding = decode(data)
    if not text.strip():
        raise ImportFileError("empty_file")
    delimiter = detect_delimiter(text)
    try:
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
        header: list[str] | None = None
        rows: list[tuple[int, list[str]]] = []
        for cells in reader:
            if not any(c.strip() for c in cells):
                continue  # blank line
            if any(len(c) > MAX_CELL_CHARS for c in cells):
                raise ImportFileError("cell_too_long")
            if header is None:
                header = cells
                continue
            rows.append((reader.line_num, cells))
            if len(rows) > MAX_ROWS:
                raise ImportFileError("too_many_rows")
    except csv.Error:
        raise ImportFileError("malformed_csv") from None
    if header is None:
        raise ImportFileError("empty_file")
    if len(header) > MAX_COLUMNS:
        raise ImportFileError("too_many_columns")
    # Trailing empty header cells (a common Excel artefact) are dropped.
    while header and not header[-1].strip():
        header.pop()
    if len(header) < 2:
        raise ImportFileError("delimiter_not_detected")
    if not rows:
        raise ImportFileError("no_data_rows")
    header = [" ".join(h.split()) or f"Spalte {i + 1}" for i, h in enumerate(header)]
    return ParsedFile(encoding=encoding, delimiter=delimiter, header=header, rows=rows)


# --- Mapping ---------------------------------------------------------------------------

# Target fields of a member import, in the order they are offered.
FIELDS = (
    "member_number",
    "salutation",
    "first_name",
    "last_name",
    "birth_date",
    "email",
    "phone",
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
    "notes",
)
REQUIRED_FIELDS = ("first_name", "last_name")


def _key(header: str) -> str:
    s = header.lower().replace("ß", "ss")
    s = s.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
    s = unicodedata.normalize("NFKD", s)
    return re.sub(r"[^a-z0-9]", "", s)


# Header spellings found in German club software and Excel lists (normalised by _key).
SUGGESTIONS: dict[str, tuple[str, ...]] = {
    "member_number": (
        "mitgliedsnummer",
        "mitgliedsnr",
        "mitgliednr",
        "mitglnr",
        "mitgliedernummer",
        "mitgliedernr",
        "mitgliedsno",
        "nr",
        "nummer",
        "membernumber",
        "memberno",
    ),
    "salutation": ("anrede", "salutation", "titel"),
    "first_name": ("vorname", "vornamen", "rufname", "firstname", "givenname"),
    "last_name": ("nachname", "familienname", "zuname", "name", "lastname", "surname"),
    "birth_date": (
        "geburtsdatum",
        "gebdatum",
        "gebdat",
        "geboren",
        "geburtstag",
        "geboren am",
        "dateofbirth",
        "birthdate",
        "birthday",
    ),
    "email": ("email", "emailadresse", "mail", "emailaddress"),
    "phone": (
        "telefon",
        "tel",
        "telefonnummer",
        "telnr",
        "handy",
        "mobil",
        "mobilnummer",
        "mobiltelefon",
        "phone",
    ),
    "street": (
        "strasse",
        "str",
        "strassehausnummer",
        "strasseundhausnummer",
        "strassenr",
        "adresse",
        "anschrift",
        "street",
    ),
    "house_number": ("hausnummer", "hausnr", "nrhaus", "housenumber"),
    "postal_code": ("plz", "postleitzahl", "zip", "zipcode", "postalcode"),
    "city": ("ort", "wohnort", "stadt", "city"),
    "country": ("land", "staat", "country"),
    "category": (
        "kategorie",
        "mitgliedskategorie",
        "beitragsgruppe",
        "beitragsart",
        "mitgliedsart",
        "mitgliedschaftsart",
        "category",
    ),
    "status": ("status", "mitgliedsstatus"),
    "entry_date": (
        "eintritt",
        "eintrittsdatum",
        "eintrittam",
        "beitritt",
        "beitrittsdatum",
        "mitgliedseit",
        "entrydate",
    ),
    "exit_date": ("austritt", "austrittsdatum", "austrittam", "exitdate"),
    "departments": ("abteilung", "abteilungen", "sparte", "sparten", "departments"),
    "notes": ("bemerkung", "bemerkungen", "notiz", "notizen", "kommentar", "notes"),
}
_LOOKUP = {_key(alias): f for f, aliases in SUGGESTIONS.items() for alias in aliases}


def suggest_mapping(header: list[str]) -> list[str | None]:
    """One target field (or None) per column; each field is suggested at most once."""
    used: set[str] = set()
    out: list[str | None] = []
    for h in header:
        f = _LOOKUP.get(_key(h))
        if f is not None and f not in used:
            used.add(f)
            out.append(f)
        else:
            out.append(None)
    return out


def check_mapping(columns: list[str | None], width: int) -> None:
    if len(columns) != width:
        raise ValueError("mapping_width_mismatch")
    mapped = [c for c in columns if c is not None]
    unknown = [c for c in mapped if c not in FIELDS]
    if unknown:
        raise ValueError("unknown_field")
    if len(mapped) != len(set(mapped)):
        raise ValueError("field_mapped_twice")
    if not all(f in mapped for f in REQUIRED_FIELDS):
        raise ValueError("name_fields_required")
    if "house_number" in mapped and "street" not in mapped:
        raise ValueError("house_number_needs_street")


# --- Validation ------------------------------------------------------------------------

STATUS_WORDS = {
    "aktiv": "aktiv",
    "active": "aktiv",
    "antrag": "antrag",
    "beantragt": "antrag",
    "ruhend": "ruhend",
    "beendet": "beendet",
    "ausgetreten": "beendet",
}
COUNTRY_WORDS = {
    "deutschland": "DE",
    "germany": "DE",
    "d": "DE",
    "brd": "DE",
    "oesterreich": "AT",
    "austria": "AT",
    "a": "AT",
    "schweiz": "CH",
    "switzerland": "CH",
    "ch": "CH",
    "niederlande": "NL",
    "frankreich": "FR",
    "polen": "PL",
    "daenemark": "DK",
    "belgien": "BE",
    "luxemburg": "LU",
    "italien": "IT",
    "tschechien": "CZ",
}
_DATE_DE = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?$")
_DATE_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ]\d{2}:\d{2}(?::\d{2})?)?$")
_DATE_SHORT_YEAR = re.compile(r"^\d{1,2}\.\d{1,2}\.\d{2}$")
_EMAIL = TypeAdapter(EmailStr)


@dataclass
class Lookups:
    """Names that cells may refer to, lower-cased: categories and departments."""

    categories: dict[str, str] = field(default_factory=dict)  # name -> id
    departments: dict[str, list[str]] = field(default_factory=dict)  # name -> ids


@dataclass
class Options:
    default_status: str = "aktiv"
    default_country: str = "DE"


@dataclass
class RowResult:
    normalized: dict | None
    errors: list[dict]
    warnings: list[dict]


def _date(y: int, mo: int, d: int) -> date:
    try:
        return date(y, mo, d)
    except ValueError:
        raise ValueError("invalid_date") from None


def parse_date(v: str) -> date:
    m = _DATE_DE.match(v)
    if m:
        d, mo, y = (int(x) for x in m.groups())
        return _date(y, mo, d)
    m = _DATE_ISO.match(v)
    if m:
        y, mo, d = (int(x) for x in m.groups())
        return _date(y, mo, d)
    if _DATE_SHORT_YEAR.match(v):
        raise ValueError("date_two_digit_year")
    raise ValueError("invalid_date")


def _clean(v: str | None) -> str | None:
    if v is None:
        return None
    v = " ".join(v.split())
    return v or None


def validate_row(
    cells: list[str], columns: list[str | None], lookups: Lookups, options: Options
) -> RowResult:
    errors: list[dict] = []
    warnings: list[dict] = []

    def err(f: str, code: str) -> None:
        errors.append({"field": f, "column": col.get(f), "code": code})

    def warn(f: str, code: str) -> None:
        warnings.append({"field": f, "column": col.get(f), "code": code})

    col = {f: i for i, f in enumerate(columns) if f is not None}
    width = len(columns)
    extra = cells[width:]
    if any(c.strip() for c in extra):
        errors.append({"field": None, "column": None, "code": "too_many_values"})
    cells = (cells + [""] * width)[:width]
    v = {f: _clean(cells[i]) for f, i in col.items()}
    out: dict = {}

    for f, limit in (("first_name", 100), ("last_name", 100)):
        if not v.get(f):
            err(f, "required")
        elif len(v[f]) > limit:
            err(f, "too_long")
        else:
            out[f] = v[f]

    for f, limit in (("salutation", 30), ("city", 100), ("notes", 5000)):
        if v.get(f):
            if len(v[f]) > limit:
                err(f, "too_long")
            else:
                out[f] = v[f]

    street = v.get("street")
    if street and v.get("house_number"):
        street = f"{street} {v['house_number']}"
    if street:
        if len(street) > 200:
            err("street", "too_long")
        else:
            out["street"] = street

    if v.get("member_number"):
        if MEMBER_NUMBER_RE.match(v["member_number"]):
            out["member_number"] = v["member_number"]
        else:
            err("member_number", "invalid_member_number")

    if v.get("email"):
        try:
            out["email"] = str(_EMAIL.validate_python(v["email"])).lower()
        except ValidationError:
            err("email", "invalid_email")

    if v.get("phone"):
        if PHONE_RE.match(v["phone"]):
            out["phone"] = v["phone"]
        else:
            err("phone", "invalid_phone")

    country = options.default_country
    if v.get("country"):
        raw = v["country"]
        if re.fullmatch(r"[A-Za-z]{2}", raw) and _key(raw) not in COUNTRY_WORDS:
            country = raw.upper()
        elif _key(raw) in COUNTRY_WORDS:
            country = COUNTRY_WORDS[_key(raw)]
        else:
            err("country", "invalid_country")
    out["country"] = country

    if v.get("postal_code"):
        pc = v["postal_code"]
        if country == "DE":
            if re.fullmatch(r"\d{4}", pc):
                # Excel drops the leading zero of postcodes such as 01067 (Dresden).
                pc = "0" + pc
                warn("postal_code", "postal_code_zero_added")
            if not DE_POSTCODE_RE.match(pc):
                err("postal_code", "invalid_postal_code")
                pc = None
        elif len(pc) > 20:
            err("postal_code", "too_long")
            pc = None
        if pc:
            out["postal_code"] = pc

    dates: dict[str, date] = {}
    for f in ("birth_date", "entry_date", "exit_date"):
        if v.get(f):
            try:
                dates[f] = parse_date(v[f])
            except ValueError as e:
                err(f, str(e))
    today = date.today()
    if "birth_date" in dates and not (EARLIEST_BIRTH_DATE <= dates["birth_date"] <= today):
        err("birth_date", "invalid_birth_date")
        del dates["birth_date"]
    if (
        "entry_date" in dates
        and "birth_date" in dates
        and dates["entry_date"] < dates["birth_date"]
    ):
        err("entry_date", "entry_before_birth")
    if "exit_date" in dates and "entry_date" in dates and dates["exit_date"] < dates["entry_date"]:
        err("exit_date", "exit_before_entry")
    out.update({k: d.isoformat() for k, d in dates.items()})

    if v.get("status"):
        st = STATUS_WORDS.get(v["status"].lower())
        if st is None:
            err("status", "invalid_status")
    else:
        st = "beendet" if "exit_date" in dates else options.default_status
    if (
        st == "beendet"
        and "exit_date" not in dates
        and not any(e["field"] == "exit_date" for e in errors)
    ):
        err("exit_date", "exit_date_required")
    if st is not None and st != "beendet" and "exit_date" in dates:
        err("exit_date", "exit_date_needs_ended_status")
    if st is not None:
        out["status"] = st

    if v.get("category"):
        cat = lookups.categories.get(v["category"].lower())
        if cat is None:
            err("category", "unknown_category")
        else:
            out["category_id"] = cat

    if v.get("departments"):
        ids: list[str] = []
        for name in re.split(r"[,;|]", v["departments"]):
            name = " ".join(name.split()).lower()
            if not name:
                continue
            found = lookups.departments.get(name, [])
            if not found:
                err("departments", "unknown_department")
                break
            if len(found) > 1:
                err("departments", "ambiguous_department")
                break
            if found[0] not in ids:
                ids.append(found[0])
        else:
            out["department_ids"] = ids

    if "member_number" in col and not v.get("member_number"):
        warn("member_number", "member_number_will_be_assigned")

    return RowResult(normalized=None if errors else out, errors=errors, warnings=warnings)


# German explanations of row problems, for the preview and the error report.
MESSAGES = {
    "required": "Pflichtfeld fehlt",
    "too_long": "Wert ist zu lang",
    "too_many_values": "Zeile hat mehr Werte als die Kopfzeile Spalten",
    "invalid_member_number": "Mitgliedsnummer darf nur Buchstaben, Ziffern und . _ / - enthalten",
    "invalid_email": "Keine gültige E-Mail-Adresse",
    "invalid_phone": "Keine gültige Telefonnummer",
    "invalid_country": "Unbekanntes Land (bitte Ländercode wie DE oder AT verwenden)",
    "invalid_postal_code": "Postleitzahl muss in Deutschland fünf Ziffern haben",
    "postal_code_zero_added": "Führende Null der Postleitzahl ergänzt",
    "invalid_date": "Kein gültiges Datum (erwartet TT.MM.JJJJ oder JJJJ-MM-TT)",
    "date_two_digit_year": "Jahreszahl bitte vierstellig angeben",
    "invalid_birth_date": "Geburtsdatum liegt in der Zukunft oder vor 1900",
    "entry_before_birth": "Eintritt liegt vor der Geburt",
    "exit_before_entry": "Austritt liegt vor dem Eintritt",
    "invalid_status": "Unbekannter Status (erlaubt: aktiv, Antrag, ruhend, beendet)",
    "exit_date_required": "Für beendete Mitgliedschaften fehlt das Austrittsdatum",
    "exit_date_needs_ended_status": "Austrittsdatum ist nur bei Status beendet erlaubt",
    "unknown_category": "Kategorie gibt es nicht",
    "unknown_department": "Abteilung gibt es nicht",
    "ambiguous_department": "Abteilungsname ist nicht eindeutig",
    "member_number_will_be_assigned": "Keine Mitgliedsnummer: wird automatisch vergeben",
}
MESSAGES.update(
    {
        "same_name_exists": "Ein Mitglied mit gleichem Namen gibt es schon (bitte prüfen)",
        "same_name_in_file": "Gleicher Name kommt in der Datei mehrfach vor (bitte prüfen)",
    }
)


# --- Duplicate detection (decision D3: duplicates are skipped) -------------------------

# Same member number: certainly the same member. Same e-mail, or same name and birth date:
# probably the same; the user may still import such a row (families often share an e-mail).
CERTAIN_REASONS = frozenset({"member_number", "file_member_number"})
DUPLICATE_TEXT = {
    "member_number": "gleiche Mitgliedsnummer wie ein bestehendes Mitglied",
    "email": "gleiche E-Mail-Adresse wie ein bestehendes Mitglied",
    "name_birth_date": "gleicher Name und gleiches Geburtsdatum wie ein bestehendes Mitglied",
    "file_member_number": "gleiche Mitgliedsnummer wie eine frühere Zeile der Datei",
    "file_email": "gleiche E-Mail-Adresse wie eine frühere Zeile der Datei",
    "file_name_birth_date": "gleicher Name und gleiches Geburtsdatum wie eine frühere Zeile",
}


@dataclass
class Duplicate:
    reason: str
    member_id: str | None = None  # existing membership
    row_no: int | None = None  # earlier row of the same file

    @property
    def certain(self) -> bool:
        return self.reason in CERTAIN_REASONS


@dataclass
class Existing:
    """Existing members, keyed for matching: values are membership ids."""

    numbers: dict[str, str] = field(default_factory=dict)
    emails: dict[str, str] = field(default_factory=dict)
    name_birth: dict[tuple[str, str, str], str] = field(default_factory=dict)
    names: set[tuple[str, str]] = field(default_factory=set)


def name_key(first: str, last: str) -> tuple[str, str]:
    return (" ".join(first.split()).casefold(), " ".join(last.split()).casefold())


def find_duplicates(
    rows: list[tuple[int, dict | None]], existing: Existing
) -> tuple[dict[int, Duplicate], dict[int, list[str]]]:
    """Duplicates per row number, plus name-only warnings per row number.

    Rows are compared with existing members first, then with earlier valid rows of the
    same file. Rows with errors (normalized None) are not compared.
    """
    dups: dict[int, Duplicate] = {}
    warns: dict[int, list[str]] = {}
    seen_numbers: dict[str, int] = {}
    seen_emails: dict[str, int] = {}
    seen_name_birth: dict[tuple, int] = {}
    seen_names: set[tuple[str, str]] = set()
    for row_no, n in rows:
        if n is None:
            continue
        name = name_key(n["first_name"], n["last_name"])
        number, email, birth = n.get("member_number"), n.get("email"), n.get("birth_date")
        nb = (*name, birth) if birth else None
        dup = None
        if number and number in existing.numbers:
            dup = Duplicate("member_number", member_id=existing.numbers[number])
        elif number and number in seen_numbers:
            dup = Duplicate("file_member_number", row_no=seen_numbers[number])
        elif email and email in existing.emails:
            dup = Duplicate("email", member_id=existing.emails[email])
        elif nb and nb in existing.name_birth:
            dup = Duplicate("name_birth_date", member_id=existing.name_birth[nb])
        elif email and email in seen_emails:
            dup = Duplicate("file_email", row_no=seen_emails[email])
        elif nb and nb in seen_name_birth:
            dup = Duplicate("file_name_birth_date", row_no=seen_name_birth[nb])
        if dup:
            dups[row_no] = dup
        elif name in existing.names:
            warns.setdefault(row_no, []).append("same_name_exists")
        elif name in seen_names:
            warns.setdefault(row_no, []).append("same_name_in_file")
        if number:
            seen_numbers.setdefault(number, row_no)
        if email:
            seen_emails.setdefault(email, row_no)
        if nb:
            seen_name_birth.setdefault(nb, row_no)
        seen_names.add(name)
    return dups, warns


# --- Error report ----------------------------------------------------------------------

_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def neutralise(value: str) -> str:
    """Make a cell harmless in spreadsheet programs (CSV/formula injection).

    A leading apostrophe makes Excel and LibreOffice show the text instead of running it.
    """
    if value and value.startswith(_FORMULA_START):
        return "'" + value
    return value


def report_csv(header: list[str], lines: list[list[str]]) -> bytes:
    """CSV as German Excel opens it directly: UTF-8 with BOM, semicolon, CRLF."""
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
    for line in [header, *lines]:
        w.writerow([neutralise(c) for c in line])
    return ("﻿" + buf.getvalue()).encode("utf-8")
