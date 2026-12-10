import { expect, test } from "@playwright/test";
import { register, uniqueEmail } from "./helpers";

test("a GmbH starts without membership and can switch it on in the settings", async ({ page }) => {
  await register(page, "Greta GmbH", uniqueEmail("gmbh"));
  await page.goto("/orgs/new");
  await page.getByLabel("Name der Organisation").fill("Muster Sport GmbH");
  await page.getByLabel("Rechtsform").selectOption({ label: "GmbH" });
  await page.getByRole("button", { name: "Organisation anlegen" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Muster Sport GmbH" })).toBeVisible();

  await page.getByRole("link", { name: "Einstellungen" }).first().click();
  const toggle = page.getByLabel(/Mitgliederverwaltung/);
  await expect(toggle).not.toBeChecked();
  await toggle.check();
  await expect(toggle).toBeChecked();
  await expect(toggle).toBeEnabled();

  await page.reload();
  await expect(page.getByLabel(/Mitgliederverwaltung/)).toBeChecked();
});

test("a cooperative is a supported legal form with membership on by default", async ({ page }) => {
  await register(page, "Erik eG", uniqueEmail("eg"));
  await page.goto("/orgs/new");
  await page.getByLabel("Name der Organisation").fill("Energie Muster eG");
  await page.getByLabel("Rechtsform").selectOption({ label: "Eingetragene Genossenschaft (eG)" });
  await page.getByRole("button", { name: "Organisation anlegen" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Energie Muster eG" })).toBeVisible();
  await page.getByRole("link", { name: "Einstellungen" }).first().click();
  await expect(page.getByLabel(/Mitgliederverwaltung/)).toBeChecked();
});
