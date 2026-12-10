/** Members module: types, labels and pure helpers shared by the member screens. */

export type MemberStatus = "antrag" | "aktiv" | "ruhend" | "beendet";

export type Member = {
  id: string;
  person_id: string;
  member_number: string | null;
  category_id: string | null;
  category_name: string | null;
  status: MemberStatus;
  entry_date: string | null;
  exit_date: string | null;
  exit_reason: string | null;
  notes: string | null;
  salutation: string | null;
  first_name: string;
  last_name: string;
  birth_date: string | null;
  email: string | null;
  phone: string | null;
  street: string | null;
  postal_code: string | null;
  city: string | null;
  country: string;
  departments: { id: string; name: string }[];
  created_at: string;
  updated_at: string;
  archived_at: string | null;
};

export type MemberListItem = {
  id: string;
  member_number: string | null;
  first_name: string;
  last_name: string;
  email: string | null;
  city: string | null;
  status: MemberStatus;
  category_name: string | null;
  entry_date: string | null;
  archived: boolean;
  department_names: string[];
};

export type MemberPage = { items: MemberListItem[]; total: number; page: number; page_size: number };

export type Category = { id: string; name: string; description: string | null; archived_at: string | null };

export const statusLabels: Record<MemberStatus, string> = {
  antrag: "Antrag",
  aktiv: "Aktiv",
  ruhend: "Ruhend",
  beendet: "Beendet",
};

export const statusTone: Record<MemberStatus, "neutral" | "brand" | "success" | "warning"> = {
  antrag: "brand",
  aktiv: "success",
  ruhend: "warning",
  beendet: "neutral",
};

/** Status changes the backend allows (it checks them again). */
export const transitions: Record<MemberStatus, MemberStatus[]> = {
  antrag: ["aktiv", "beendet"],
  aktiv: ["ruhend", "beendet"],
  ruhend: ["aktiv", "beendet"],
  beendet: [],
};

/** Button text for a status change, depending on where it starts. */
export function transitionLabel(from: MemberStatus, to: MemberStatus): string {
  if (from === "antrag" && to === "aktiv") return "Antrag annehmen";
  if (from === "antrag" && to === "beendet") return "Antrag ablehnen";
  if (to === "ruhend") return "Ruhend stellen";
  if (to === "aktiv") return "Wieder aktivieren";
  return "Mitgliedschaft beenden";
}

export type ListParams = {
  q?: string;
  status?: MemberStatus[];
  category_id?: string;
  department_id?: string;
  include_archived?: boolean;
  sort?: "name" | "member_number" | "entry_date" | "status";
  order?: "asc" | "desc";
  page?: number;
  page_size?: number;
};

export function memberQuery(p: ListParams): string {
  const s = new URLSearchParams();
  if (p.q?.trim()) s.set("q", p.q.trim());
  for (const st of p.status ?? []) s.append("status", st);
  if (p.category_id) s.set("category_id", p.category_id);
  if (p.department_id) s.set("department_id", p.department_id);
  if (p.include_archived) s.set("include_archived", "true");
  if (p.sort && p.sort !== "name") s.set("sort", p.sort);
  if (p.order === "desc") s.set("order", "desc");
  if (p.page && p.page > 1) s.set("page", String(p.page));
  if (p.page_size) s.set("page_size", String(p.page_size));
  const qs = s.toString();
  return qs ? `?${qs}` : "";
}

export function pageCount(total: number, pageSize: number): number {
  return Math.max(1, Math.ceil(total / pageSize));
}

const df = new Intl.DateTimeFormat("de-DE", { dateStyle: "medium", timeZone: "UTC" });

/** ISO date (YYYY-MM-DD) to German display; empty for null. */
export function formatDate(iso: string | null): string {
  return iso ? df.format(new Date(`${iso}T00:00:00Z`)) : "";
}

export const memberFields = [
  "salutation",
  "first_name",
  "last_name",
  "birth_date",
  "email",
  "phone",
  "street",
  "postal_code",
  "city",
  "country",
  "member_number",
  "category_id",
  "entry_date",
  "notes",
] as const;

export type MemberField = (typeof memberFields)[number];
export type MemberFormValues = Record<MemberField, string> & { department_ids: string[] };

export function emptyForm(): MemberFormValues {
  const fields = Object.fromEntries(memberFields.map((f) => [f, ""])) as Record<MemberField, string>;
  return { ...fields, country: "DE", department_ids: [] };
}

export function formFromMember(m: Member): MemberFormValues {
  const v = emptyForm();
  for (const f of memberFields) v[f] = (m[f] as string | null) ?? "";
  v.department_ids = m.departments.map((d) => d.id);
  return v;
}

const sameSet = (a: string[], b: string[]) => a.length === b.length && a.every((x) => b.includes(x));

/**
 * Request body from form values. Without `initial` (create): every filled field.
 * With `initial` (edit): only changed fields, and cleared fields as null.
 */
export function formPayload(
  values: MemberFormValues,
  initial?: MemberFormValues,
): Record<string, string | null | string[]> {
  const out: Record<string, string | null | string[]> = {};
  for (const f of memberFields) {
    const v = values[f].trim();
    if (!initial) {
      if (v) out[f] = v;
    } else if (v !== initial[f].trim()) {
      out[f] = v || null;
    }
  }
  if (initial ? !sameSet(values.department_ids, initial.department_ids) : values.department_ids.length > 0) {
    out.department_ids = values.department_ids;
  }
  return out;
}
