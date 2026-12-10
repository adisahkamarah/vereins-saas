import { expect, test } from "@playwright/test";
import fs from "node:fs";
import { alert, createOrg, register, uniqueEmail } from "./helpers";

/** A member list as German Excel saves it: Windows-1252, semicolons, CRLF. Synthetic data. */
const EXCEL_CSV = Buffer.from(
  [
    "Mitgliedsnr.;Vorname;Nachname;Geburtsdatum;Straße;PLZ;Ort;E-Mail",
    "101;Jürgen;Weiß;01.02.1980;Hauptstraße 5;1067;Dresden;familie.weiss@example.org",
    "102;Grete;Weiß;31.02.1985;Hauptstraße 5;1067;Dresden;familie.weiss@example.org",
    "103;Ömer;Kaya;15.06.1992;Ringweg 2;10115;Berlin;bestand@example.org",
    "104;Lea;Lang;03.03.2001;Am Markt 1;20095;Hamburg;",
    "105;Lukas;Weiß;07.07.2010;Hauptstraße 5;1067;Dresden;familie.weiss@example.org",
    "106;=HYPERLINK(1);Formel;;;;;kein-at",
  ].join("\r\n") + "\r\n",
  "latin1",
);

test("import members from a German Excel CSV: map, preview, choose, import, report", async ({ page }) => {
  await register(page, "Vera Vorstand", uniqueEmail("import"));
  const orgId = await createOrg(page, "TSV Import e.V.");

  // An existing member whose e-mail appears in the file.
  const res = await page.request.post("/api/org/members", {
    headers: { "X-Org-Id": orgId, "X-Requested-With": "e2e" },
    data: { first_name: "Bea", last_name: "Bestand", email: "bestand@example.org" },
  });
  expect(res.status()).toBe(201);

  await page.getByRole("link", { name: "Mitglieder" }).first().click();
  await page.getByRole("link", { name: "Importieren" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Mitglieder importieren" })).toBeVisible();
  await expect(page.getByText("Noch keine Importe")).toBeVisible();

  // Step 1: upload
  await page.getByLabel("CSV-Datei").setInputFiles({ name: "mitglieder.csv", mimeType: "text/csv", buffer: EXCEL_CSV });
  await page.getByRole("button", { name: "Hochladen und weiter" }).click();

  // Step 2: the German headers are mapped automatically.
  await expect(page.getByRole("heading", { name: "Spalten zuordnen" })).toBeVisible();
  await expect(page.getByText("mitglieder.csv · 6 Zeilen")).toBeVisible();
  await expect(page.getByLabel("Übernehmen als für Spalte Vorname")).toHaveValue("first_name");
  await expect(page.getByLabel("Übernehmen als für Spalte Straße")).toHaveValue("street");
  await expect(page.getByLabel("Übernehmen als für Spalte Mitgliedsnr.")).toHaveValue("member_number");
  await page.getByRole("button", { name: "Zeilen prüfen" }).click();

  // Step 3: preview. Nothing has been written yet.
  const tile = (label: string) => page.locator("dt", { hasText: new RegExp(`^${label}$`) }).locator("+ dd");
  await expect(tile("Zeilen")).toHaveText("6");
  await expect(tile("Werden importiert")).toHaveText("2");
  await expect(tile("Fehler")).toHaveText("2");
  await expect(tile("Duplikate")).toHaveText("2");

  await page.getByRole("tab", { name: "Fehler" }).click();
  await expect(page.getByText("Geburtsdatum: Kein gültiges Datum")).toBeVisible();
  await expect(page.getByText("E-Mail: Keine gültige E-Mail-Adresse")).toBeVisible();

  await page.getByRole("tab", { name: "Duplikate" }).click();
  await expect(page.getByText(/gleiche E-Mail-Adresse wie ein bestehendes Mitglied/)).toBeVisible();
  await expect(page.getByText(/gleiche E-Mail-Adresse wie eine frühere Zeile der Datei \(Zeile 2\)/)).toBeVisible();
  // The child shares the family e-mail: import it on purpose.
  await page.getByLabel("Zeile 6 (Weiß, Lukas) importieren").check();
  await expect(tile("Werden importiert")).toHaveText("3");

  // Step 4: import after confirming.
  await page.getByRole("button", { name: "3 Mitglieder importieren" }).click();
  await page.getByRole("button", { name: "Jetzt importieren" }).click();
  await expect(page.getByText("Import abgeschlossen: 3 Mitglieder wurden angelegt.")).toBeVisible();
  await expect(tile("Fehlerhaft")).toHaveText("2");
  await expect(tile("Duplikate übersprungen")).toHaveText("1");

  // Error report: rows not imported, formulas neutralised.
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Fehlerbericht herunterladen" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe("fehlerbericht-mitglieder.csv");
  const report = fs.readFileSync((await download.path())!, "utf8").replace(/^﻿/, "");
  expect(report.split("\r\n")[0]).toBe("Zeile;Ergebnis;Grund;Mitgliedsnr.;Vorname;Nachname;Geburtsdatum;Straße;PLZ;Ort;E-Mail");
  expect(report).toContain("3;Fehler;Geburtsdatum: Kein gültiges Datum");
  expect(report).toContain("4;Duplikat;");
  expect(report).toContain("'=HYPERLINK(1)");
  expect(report).not.toMatch(/;=HYPERLINK/);

  // New members are linked and in the member list, with the postcode's lost zero restored.
  await page.getByRole("link", { name: "Weiß, Jürgen" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Jürgen Weiß" })).toBeVisible();
  await expect(page.getByLabel("PLZ")).toHaveValue("01067");
  await page.getByRole("link", { name: "Alle Mitglieder" }).click();
  await expect(page.getByText("4 Mitglieder")).toBeVisible();
  await expect(page.getByRole("link", { name: "Lang, Lea" })).toBeVisible();

  // The import is listed as done and cannot run twice.
  await page.getByRole("link", { name: "Importieren" }).click();
  await expect(page.getByRole("listitem").filter({ hasText: "mitglieder.csv" })).toContainText("3 angelegt");
  await expect(page.getByRole("listitem").filter({ hasText: "mitglieder.csv" })).toContainText("Importiert");
});

test("an unusable file is rejected with a German message and an import can be cancelled", async ({ page }) => {
  await register(page, "Vera Vorstand", uniqueEmail("import2"));
  await createOrg(page, "SV Abbruch e.V.");
  await page.getByRole("link", { name: "Mitglieder" }).first().click();
  await page.getByRole("link", { name: "Importieren" }).click();

  await page.getByLabel("CSV-Datei").setInputFiles({ name: "liste.xlsx", mimeType: "application/octet-stream", buffer: Buffer.from("PK") });
  await page.getByRole("button", { name: "Hochladen und weiter" }).click();
  await expect(alert(page)).toContainText("Bitte wähle eine CSV-Datei");

  await page.getByLabel("CSV-Datei").setInputFiles({ name: "leer.csv", mimeType: "text/csv", buffer: Buffer.from("Vorname;Nachname\r\n") });
  await page.getByRole("button", { name: "Hochladen und weiter" }).click();
  await expect(alert(page)).toContainText("nur eine Kopfzeile");

  await page.getByLabel("CSV-Datei").setInputFiles({ name: "ok.csv", mimeType: "text/csv", buffer: Buffer.from("Vorname;Nachname\r\nAnna;Schmidt\r\n") });
  await page.getByRole("button", { name: "Hochladen und weiter" }).click();
  await expect(page.getByRole("heading", { name: "Spalten zuordnen" })).toBeVisible();
  await page.getByRole("button", { name: "Import abbrechen" }).click();
  await expect(page.getByText("Dieser Import wurde abgebrochen. Die Inhalte der Datei wurden gelöscht.")).toBeVisible();
  await page.getByRole("link", { name: "Alle Importe" }).click();
  await expect(page.getByRole("listitem").filter({ hasText: "ok.csv" })).toContainText("Abgebrochen");
  await page.getByRole("link", { name: "Alle Mitglieder" }).click();
  await expect(page.getByText("Noch keine Mitglieder")).toBeVisible();
});
