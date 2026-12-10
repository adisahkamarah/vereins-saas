import { expect, test } from "@playwright/test";
import { alert, createOrg, linkFromMail, PASSWORD, register, uniqueEmail } from "./helpers";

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

test("manage members: category, create, edit, search, end and archive", async ({ page }) => {
  await register(page, "Vera Vorstand", uniqueEmail("members"));
  await createOrg(page, "TSV Mitglieder e.V.");

  await page.getByRole("link", { name: "Mitglieder" }).first().click();
  await expect(page.getByRole("heading", { level: 1, name: "Mitglieder" })).toBeVisible();
  await expect(page.getByText("Noch keine Mitglieder")).toBeVisible();

  // Category
  await page.getByRole("link", { name: "Kategorien" }).click();
  await page.getByLabel("Neue Kategorie").fill("Jugend");
  await page.getByRole("button", { name: "Hinzufügen" }).click();
  await expect(page.getByText("Jugend", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Alle Mitglieder" }).click();

  // Create
  await page.getByRole("link", { name: "Mitglied anlegen" }).click();
  await page.getByLabel("Vorname").fill("Mia");
  await page.getByLabel("Nachname").fill("Muster");
  await page.getByLabel("PLZ").fill("10115");
  await page.getByLabel("Ort").fill("Berlin");
  await page.getByLabel("Kategorie").selectOption({ label: "Jugend" });
  await page.getByLabel("Eintrittsdatum").fill("2020-04-01");
  await page.getByRole("button", { name: "Mitglied anlegen" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Mia Muster" })).toBeVisible();
  await expect(page.getByText("Mitgliedsnummer 1")).toBeVisible();

  // Invalid input shows a German message and keeps the data.
  await page.getByLabel("PLZ").fill("123");
  await page.getByRole("button", { name: "Änderungen speichern" }).click();
  await expect(alert(page)).toContainText("gültige Postleitzahl");

  // Edit
  await page.getByLabel("PLZ").fill("20095");
  await page.getByLabel("Ort").fill("Hamburg");
  await page.getByRole("button", { name: "Änderungen speichern" }).click();
  await expect(page.getByText("Änderungen gespeichert.")).toBeVisible();

  // A second member, then search.
  await page.getByRole("link", { name: "Alle Mitglieder" }).click();
  await page.getByRole("link", { name: "Mitglied anlegen" }).click();
  await page.getByLabel("Vorname").fill("Bruno");
  await page.getByLabel("Nachname").fill("Beispiel");
  await page.getByRole("button", { name: "Mitglied anlegen" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Bruno Beispiel" })).toBeVisible();
  await page.getByRole("link", { name: "Alle Mitglieder" }).click();
  await expect(page.getByRole("link", { name: "Muster, Mia" })).toBeVisible();
  await page.getByLabel("Suche").fill("hamburg");
  await expect(page.getByRole("link", { name: "Beispiel, Bruno" })).toBeHidden();
  await expect(page.getByRole("link", { name: "Muster, Mia" })).toBeVisible();

  // End and archive
  await page.getByRole("link", { name: "Muster, Mia" }).click();
  await page.getByRole("button", { name: "Mitgliedschaft beenden" }).click();
  await page.getByLabel("Austrittsdatum").fill("2024-12-31");
  await page.getByLabel("Grund (optional)").fill("Umzug");
  await page.getByRole("button", { name: "Mitgliedschaft beenden" }).click();
  await expect(page.getByText("Status geändert: Beendet.")).toBeVisible();
  await page.getByRole("button", { name: "Archivieren" }).click();
  await expect(page.getByText("Dieses Mitglied ist archiviert")).toBeVisible();

  await page.getByRole("link", { name: "Alle Mitglieder" }).click();
  await expect(page.getByRole("link", { name: "Beispiel, Bruno" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Muster, Mia" })).toBeHidden();
  await page.getByLabel("Archivierte anzeigen").check();
  await expect(page.getByRole("link", { name: "Muster, Mia" })).toBeVisible();
});

test("switching the module off hides members and blocks the page", async ({ page }) => {
  await register(page, "Otto Off", uniqueEmail("off"));
  const orgId = await createOrg(page, "SV Modul e.V.");
  await expect(page.getByRole("link", { name: "Mitglieder" }).first()).toBeVisible();
  await page.getByRole("link", { name: "Einstellungen" }).first().click();
  await page.getByLabel(/Mitgliederverwaltung/).uncheck();
  await expect(page.getByLabel(/Mitgliederverwaltung/)).not.toBeChecked();
  await expect(page.getByRole("link", { name: "Mitglieder" })).toHaveCount(0);
  await page.goto(`/o/${orgId}/members`);
  await expect(alert(page)).toHaveText("Dieses Modul ist für deine Organisation ausgeschaltet.");
});

test("a department head sees only the members of their department", async ({ page, browser }) => {
  await register(page, "Vera Vorstand", uniqueEmail("scope"));
  const orgId = await createOrg(page, "SV Sparten e.V.");

  // Departments
  await page.getByRole("link", { name: "Abteilungen" }).first().click();
  for (const name of ["Fußball", "Handball"]) {
    await page.getByLabel("Neue Abteilung").fill(name);
    await page.getByRole("button", { name: "Hinzufügen" }).click();
    await expect(page.getByRole("listitem").getByText(name, { exact: true })).toBeVisible();
  }

  // One member per department
  for (const [first, last, dep] of [["Fiona", "Fuß", "Fußball"], ["Hanna", "Hand", "Handball"]]) {
    await page.goto(`/o/${orgId}/members/new`);
    await page.getByLabel("Vorname").fill(first);
    await page.getByLabel("Nachname").fill(last);
    await page.getByLabel(dep).check();
    await page.getByRole("button", { name: "Mitglied anlegen" }).click();
    await expect(page.getByRole("heading", { level: 1, name: `${first} ${last}` })).toBeVisible();
  }

  // Invite a department head and make them responsible for Fußball
  const headEmail = uniqueEmail("leitung");
  await page.goto(`/o/${orgId}/users`);
  await page.getByLabel("Person einladen").fill(headEmail);
  await page.getByLabel("Rolle", { exact: true }).selectOption({ label: "Abteilungsleitung" });
  await page.getByRole("button", { name: "Einladen" }).click();
  const link = await linkFromMail(headEmail, "invite");
  const ctx = await browser.newContext();
  const head = await ctx.newPage();
  await head.goto(link);
  await head.getByRole("link", { name: "Konto erstellen und annehmen" }).click();
  await head.getByLabel("Name").fill("Leo Leitung");
  await head.getByLabel("E-Mail-Adresse").fill(headEmail);
  await head.getByLabel("Passwort", { exact: true }).fill(PASSWORD);
  await head.getByLabel("Passwort wiederholen").fill(PASSWORD);
  await head.getByRole("button", { name: "Konto erstellen" }).click();
  await head.getByRole("button", { name: "Einladung annehmen" }).click();
  await expect(head).toHaveURL(new RegExp(`/o/${orgId}$`));

  await page.reload();
  await page.getByRole("button", { name: "Abteilungen von Leo Leitung bearbeiten" }).click();
  await page.getByLabel("Fußball").check();
  await page.getByRole("button", { name: "Speichern" }).click();
  await expect(page.getByText("Abteilungen von Leo Leitung gespeichert.")).toBeVisible();

  // The head sees Fußball only, and cannot open the Handball member by address.
  await head.goto(`/o/${orgId}/members`);
  await expect(head.getByRole("link", { name: "Fuß, Fiona" })).toBeVisible();
  await expect(head.getByRole("link", { name: "Hand, Hanna" })).toHaveCount(0);
  await expect(head.getByText("1 Mitglied", { exact: true })).toBeVisible();
  await expect(head.getByRole("link", { name: "Mitglied anlegen" })).toHaveCount(0);

  await page.goto(`/o/${orgId}/members`);
  await page.getByRole("link", { name: "Hand, Hanna" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Hanna Hand" })).toBeVisible();
  const handballUrl = page.url().replace(/^https?:\/\/[^/]+/, "");
  await head.goto(handballUrl);
  await expect(alert(head)).toHaveText("Der Eintrag wurde nicht gefunden.");
  await ctx.close();
});
