import { describe, expect, it } from "vitest";
import { pickableDepartments } from "./departments";
import type { OrgSession } from "./types";

const deps = [
  { id: "a", name: "A", parent_id: null, archived_at: null },
  { id: "b", name: "B", parent_id: null, archived_at: null },
  { id: "c", name: "C", parent_id: null, archived_at: "2026-01-01T00:00:00Z" },
];
const session = (scope: string[] | null) => ({ scope_department_ids: scope }) as OrgSession;

describe("pickableDepartments", () => {
  it("offers all active departments without a scope", () => {
    expect(pickableDepartments(deps, session(null)).map((d) => d.id)).toEqual(["a", "b"]);
  });
  it("offers only departments in the user's scope", () => {
    expect(pickableDepartments(deps, session(["b", "c"])).map((d) => d.id)).toEqual(["b"]);
  });
});
