/**
 * Member CSV import: types, labels and helpers for the import wizard.
 * The backend validates everything again; checks here only give faster feedback.
 */

import { ApiError } from "@/lib/api";

export const MAX_FILE_BYTES = 5 * 1024 * 1024;

export type ImportStatus = "uploaded" | "validated" | "committed" | "cancelled";

export type ImportSummary = {
  total: number;
  valid: number;
  invalid: number;
  with_warnings: number;
  duplicates: number;
  to_create: number;
  created: number | null;
  skipped_duplicates: number | null;
  skipped_by_choice: number | null;
  rejected: number | null;
};

export type ImportJob = {
  id: string;
  kind: string;
  status: ImportStatus;
  file_name: string;
  file_size: number;
  encoding: string;
  delimiter: string;
  header: string[];
  row_count: number;
  suggested_mapping: (string | null)[];
  mapping: (string | null)[] | null;
  options: { default_status: "aktiv" | "antrag"; default_country: string } | null;
  summary: ImportSummary | null;
  sample: string[][];
  created_at: string;
  purge_after: string;
  purged: boolean;
};

export type ImportListItem = Pick<ImportJob, "id" | "status" | "file_name" | "row_count" | "summary" | "created_at">;

export type RowProblem = { field: string | null; column: number | null; code: string; message: string };

export type ImportRow = {
  row_no: number;
  raw: string[];
  normalized: Record<string, unknown> | null;
  errors: RowProblem[];
  warnings: RowProblem[];
  duplicate: {
    reason: string;
    certain: boolean;
    message: string;
    member_id: string | null;
    member_number: string | null;
    row_no: number | null;
  } | null;
  action: "create" | "skip" | null;
  member_id: string | null;
};

export type ImportRowPage = { items: ImportRow[]; total: number; page: number; page_size: number };

export type RowFilter = "all" | "create" | "invalid" | "duplicates" | "warnings" | "skip";

/** Member fields a column can be mapped to, in the order they are offered. */
export const importFields: { key: string; label: string }[] = [
  { key: "member_number", label: "Mitgliedsnummer" },
  { key: "salutation", label: "Anrede" },
  { key: "first_name", label: "Vorname" },
  { key: "last_name", label: "Nachname" },
  { key: "birth_date", label: "Geburtsdatum" },
  { key: "email", label: "E-Mail" },
  { key: "phone", label: "Telefon" },
  { key: "street", label: "Straße" },
  { key: "house_number", label: "Hausnummer" },
  { key: "postal_code", label: "PLZ" },
  { key: "city", label: "Ort" },
  { key: "country", label: "Land" },
  { key: "category", label: "Kategorie" },
  { key: "status", label: "Status" },
  { key: "entry_date", label: "Eintrittsdatum" },
  { key: "exit_date", label: "Austrittsdatum" },
  { key: "departments", label: "Abteilungen" },
  { key: "notes", label: "Notizen" },
];

export const fieldLabel = (key: string | null): string =>
  importFields.find((f) => f.key === key)?.label ?? "";

export const importStatusLabels: Record<ImportStatus, string> = {
  uploaded: "Hochgeladen",
  validated: "Geprüft",
  committed: "Importiert",
  cancelled: "Abgebrochen",
};

export const importStatusTone: Record<ImportStatus, "neutral" | "brand" | "success" | "warning"> = {
  uploaded: "neutral",
  validated: "brand",
  committed: "success",
  cancelled: "warning",
};

/** Problems with a mapping, as German messages. Empty when the mapping can be checked. */
export function mappingProblems(columns: (string | null)[]): string[] {
  const out: string[] = [];
  const mapped = columns.filter((c): c is string => !!c);
  for (const key of ["first_name", "last_name"]) {
    if (!mapped.includes(key)) out.push(`Bitte eine Spalte für „${fieldLabel(key)}“ wählen.`);
  }
  const twice = [...new Set(mapped.filter((c, i) => mapped.indexOf(c) !== i))];
  for (const key of twice) out.push(`„${fieldLabel(key)}“ ist mehreren Spalten zugeordnet.`);
  if (mapped.includes("house_number") && !mapped.includes("street")) {
    out.push("Eine Hausnummer-Spalte braucht auch eine Straßen-Spalte.");
  }
  return out;
}

export type RowState = "create" | "error" | "duplicate" | "skipped";

export function rowState(row: ImportRow): RowState {
  if (row.errors.length) return "error";
  if (row.action === "create") return "create";
  if (row.duplicate) return "duplicate";
  return "skipped";
}

export const rowStateLabels: Record<RowState, string> = {
  create: "Wird importiert",
  error: "Fehler",
  duplicate: "Duplikat",
  skipped: "Ausgelassen",
};

export const rowStateTone: Record<RowState, "neutral" | "brand" | "success" | "warning"> = {
  create: "success",
  error: "warning",
  duplicate: "brand",
  skipped: "neutral",
};

/** Whether the user may switch a row between "import" and "leave out". */
export function canToggle(row: ImportRow): boolean {
  return row.errors.length === 0 && !row.duplicate?.certain;
}

/** "Nachname, Vorname" of a row, from the checked values or, failing that, the raw cells. */
export function rowName(row: ImportRow, mapping: (string | null)[] | null): string {
  const n = row.normalized as { first_name?: string; last_name?: string } | null;
  if (n?.last_name) return `${n.last_name}, ${n.first_name ?? ""}`;
  const cell = (key: string) => {
    const i = mapping?.indexOf(key) ?? -1;
    return i >= 0 ? (row.raw[i] ?? "").trim() : "";
  };
  const [first, last] = [cell("first_name"), cell("last_name")];
  return [last, first].filter(Boolean).join(", ") || "–";
}

/** Problem text with the CSV column it refers to, e.g. "Geburtsdatum: Kein gültiges Datum". */
export function problemText(p: RowProblem, header: string[]): string {
  return p.column !== null && header[p.column] ? `${header[p.column]}: ${p.message}` : p.message;
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} Byte`;
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} KB`;
  return `${(n / 1024 / 1024).toFixed(1).replace(".", ",")} MB`;
}

/** Quick checks before uploading. Returns an error code known to errorMessage, or null. */
export function checkFile(file: { name: string; size: number }): string | null {
  if (!file.name.toLowerCase().endsWith(".csv")) return "csv_file_required";
  if (file.size === 0) return "empty_file";
  if (file.size > MAX_FILE_BYTES) return "file_too_large";
  return null;
}

const baseHeaders = (orgId: string) => ({
  "X-Requested-With": "vereins-web",
  "X-Org-Id": orgId,
});

async function failure(res: Response): Promise<ApiError> {
  let detail = "unknown_error";
  try {
    const data = await res.json();
    if (typeof data?.detail === "string") detail = data.detail;
  } catch {
    // not JSON
  }
  return new ApiError(res.status, detail);
}

/** Upload the file as it is (raw body); the server detects encoding and separator. */
export async function uploadImport(orgId: string, file: File): Promise<ImportJob> {
  const res = await fetch(`/api/org/imports?file_name=${encodeURIComponent(file.name)}`, {
    method: "POST",
    headers: { ...baseHeaders(orgId), Accept: "application/json", "Content-Type": "text/csv" },
    body: file,
    credentials: "same-origin",
    cache: "no-store",
  });
  if (!res.ok) throw await failure(res);
  return res.json();
}

/** Fetch the error report and hand it to the browser as a download. */
export async function downloadErrorReport(orgId: string, job: Pick<ImportJob, "id" | "file_name">) {
  const res = await fetch(`/api/org/imports/${job.id}/error-report`, {
    headers: baseHeaders(orgId),
    credentials: "same-origin",
    cache: "no-store",
  });
  if (!res.ok) throw await failure(res);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = `fehlerbericht-${job.file_name.replace(/\.csv$/i, "")}.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
