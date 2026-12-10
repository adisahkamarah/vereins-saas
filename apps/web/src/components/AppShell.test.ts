import { describe, expect, it } from "vitest";
import { filterNav, visibleNav } from "./AppShell";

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

describe("filterNav", () => {
  const items = [
    { href: "/a", label: "Immer", icon: () => null },
    { href: "/m", label: "Mitglieder", icon: () => null, permission: "members.read", module: "members" },
  ];
  const run = (perms: string[], modules: string[]) =>
    filterNav(items, (p) => perms.includes(p), modules).map((i) => i.label);

  it("hides a module item while the module is off, even with the permission", () => {
    expect(run(["members.read"], [])).toEqual(["Immer"]);
  });
  it("shows a module item when the module is on and the permission is held", () => {
    expect(run(["members.read"], ["members"])).toEqual(["Immer", "Mitglieder"]);
  });
  it("still needs the permission when the module is on", () => {
    expect(run([], ["members"])).toEqual(["Immer"]);
  });
});
