import { describe, expect, it } from "vitest";
import {
  canToggle,
  checkFile,
  formatBytes,
  type ImportRow,
  mappingProblems,
  MAX_FILE_BYTES,
  problemText,
  rowName,
  rowState,
} from "./imports";

const row = (over: Partial<ImportRow> = {}): ImportRow => ({
  row_no: 2,
  raw: ["7", "Anna", "Schmidt"],
  normalized: { first_name: "Anna", last_name: "Schmidt" },
  errors: [],
  warnings: [],
  duplicate: null,
  action: "create",
  member_id: null,
  ...over,
});
const dup = (certain: boolean) => ({
  reason: certain ? "member_number" : "email",
  certain,
  message: "Duplikat",
  member_id: "m1",
  member_number: "7",
  row_no: null,
});
const err = { field: "birth_date", column: 3, code: "invalid_date", message: "Kein gültiges Datum" };

describe("mappingProblems", () => {
  it("accepts a mapping with first and last name", () => {
    expect(mappingProblems(["first_name", null, "last_name"])).toEqual([]);
  });
  it("asks for both name fields", () => {
    expect(mappingProblems(["first_name", null])).toEqual(["Bitte eine Spalte für „Nachname“ wählen."]);
  });
  it("reports fields used twice, once", () => {
    expect(mappingProblems(["first_name", "last_name", "email", "email", "email"])).toEqual([
      "„E-Mail“ ist mehreren Spalten zugeordnet.",
    ]);
  });
  it("needs a street for a house number", () => {
    expect(mappingProblems(["first_name", "last_name", "house_number"])).toEqual([
      "Eine Hausnummer-Spalte braucht auch eine Straßen-Spalte.",
    ]);
  });
});

describe("row state and choice", () => {
  it("classifies rows", () => {
    expect(rowState(row())).toBe("create");
    expect(rowState(row({ errors: [err], action: "skip", normalized: null }))).toBe("error");
    expect(rowState(row({ duplicate: dup(false), action: "skip" }))).toBe("duplicate");
    expect(rowState(row({ duplicate: dup(false), action: "create" }))).toBe("create");
    expect(rowState(row({ action: "skip" }))).toBe("skipped");
  });
  it("only lets valid rows without a certain duplicate be switched", () => {
    expect(canToggle(row())).toBe(true);
    expect(canToggle(row({ duplicate: dup(false) }))).toBe(true);
    expect(canToggle(row({ duplicate: dup(true) }))).toBe(false);
    expect(canToggle(row({ errors: [err] }))).toBe(false);
  });
});

describe("rowName", () => {
  const mapping = ["member_number", "first_name", "last_name"];
  it("uses the checked values", () => {
    expect(rowName(row(), mapping)).toBe("Schmidt, Anna");
  });
  it("falls back to the raw cells for rows with errors", () => {
    expect(rowName(row({ normalized: null, raw: ["1", " Ben ", ""] }), mapping)).toBe("Ben");
    expect(rowName(row({ normalized: null, raw: ["1", "", ""] }), mapping)).toBe("–");
  });
});

describe("problemText", () => {
  it("names the file's column", () => {
    expect(problemText(err, ["Nr", "Vorname", "Nachname", "Geburtsdatum"])).toBe(
      "Geburtsdatum: Kein gültiges Datum",
    );
    expect(problemText({ ...err, column: null }, [])).toBe("Kein gültiges Datum");
  });
});

describe("files", () => {
  it("checks extension and size before uploading", () => {
    expect(checkFile({ name: "liste.CSV", size: 10 })).toBeNull();
    expect(checkFile({ name: "liste.xlsx", size: 10 })).toBe("csv_file_required");
    expect(checkFile({ name: "liste.csv", size: 0 })).toBe("empty_file");
    expect(checkFile({ name: "liste.csv", size: MAX_FILE_BYTES + 1 })).toBe("file_too_large");
  });
  it("formats sizes the German way", () => {
    expect(formatBytes(512)).toBe("512 Byte");
    expect(formatBytes(2048)).toBe("2 KB");
    expect(formatBytes(1.5 * 1024 * 1024)).toBe("1,5 MB");
  });
});
