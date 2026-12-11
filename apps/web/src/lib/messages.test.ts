import { describe, expect, it } from "vitest";
import { errorMessage, permissionLabels } from "./messages";
import { permissionGroups } from "@/components/PermissionPicker";

describe("errorMessage", () => {
  it("maps known backend codes to German text", () => {
    expect(errorMessage("invalid_credentials")).toBe("E-Mail-Adresse oder Passwort ist falsch.");
  });
  it("never shows unknown internal details", () => {
    expect(errorMessage("psycopg.errors.Something: relation users")).toBe(
      "Etwas ist schiefgelaufen. Bitte versuche es erneut.",
    );
  });
  it("maps permission errors and rate limits", () => {
    expect(errorMessage("missing_permission:org.manage", 403)).toBe("Dafür fehlen dir die Rechte.");
    expect(errorMessage(undefined, 429)).toMatch(/Zu viele Versuche/);
  });
});

describe("permission labels", () => {
  it("cover every permission shown in the picker", () => {
    for (const key of permissionGroups.flatMap((g) => g.keys)) {
      expect(permissionLabels[key], key).toBeTruthy();
    }
  });
});

describe("HR permission labels", () => {
  it("exist for every HR permission, so role badges never show raw keys", () => {
    const hr = ["hr.read", "hr.manage", "hr.absences.approve", "hr.pay.read", "hr.pay.manage", "hr.payroll_data", "hr.health"];
    for (const key of hr) expect(permissionLabels[key], key).toBeTruthy();
  });
});
