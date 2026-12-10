import { describe, expect, it } from "vitest";
import { visibleNav } from "./AppShell";

const labels = (perms: string[]) => visibleNav("o1", (p) => perms.includes(p)).map((i) => i.label);

describe("visibleNav", () => {
  it("shows only the overview without permissions", () => {
    expect(labels([])).toEqual(["Übersicht"]);
  });
  it("shows user and role pages with roles.read", () => {
    expect(labels(["roles.read"])).toEqual(["Übersicht", "Benutzer", "Rollen & Rechte"]);
  });
  it("shows settings only with org.manage", () => {
    expect(labels(["roles.read", "org.manage"])).toContain("Einstellungen");
  });
});
