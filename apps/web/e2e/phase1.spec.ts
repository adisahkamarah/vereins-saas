import { expect, test } from "@playwright/test";
import { alert, createOrg, linkFromMail, login, PASSWORD, register, uniqueEmail } from "./helpers";
import { totp } from "./totp";

test("protected pages redirect to login", async ({ page }) => {
  await page.goto("/orgs");
  await expect(page).toHaveURL(/\/login\?next=%2Forgs/);
});

test("register, create organisation, see dashboard, log out", async ({ page }) => {
  const email = uniqueEmail("owner");
  await register(page, "Olga Owner", email);
  await createOrg(page, "TSV Beispiel e.V.");
  await expect(page.getByText("Aktive Benutzer")).toBeVisible();
  await expect(page.getByText("Organisation angelegt")).toBeVisible();
  await page.getByRole("button", { name: "Abmelden" }).click();
  await expect(page).toHaveURL(/\/login/);
  await page.goto("/orgs");
  await expect(page).toHaveURL(/\/login/);
});

test("wrong password shows a neutral error and locks after five attempts", async ({ page }) => {
  const email = uniqueEmail("lock");
  await register(page, "Lisa Lock", email);
  await page.context().clearCookies();
  for (let i = 0; i < 5; i++) {
    await login(page, email, "wrong-password-123");
    await expect(alert(page)).toHaveText("E-Mail-Adresse oder Passwort ist falsch.");
  }
  await login(page, email, PASSWORD);
  await expect(alert(page)).toHaveText("Zu viele Versuche. Bitte warte einige Minuten.");
});

test("invite a member, member accepts and only sees what their role allows", async ({ page, browser }) => {
  const ownerEmail = uniqueEmail("vorstand");
  await register(page, "Vera Vorstand", ownerEmail);
  const orgId = await createOrg(page, "SC Einladung e.V.");

  await page.getByRole("link", { name: "Benutzer" }).first().click();
  const memberEmail = uniqueEmail("trainer");
  await page.getByLabel("Person einladen").fill(memberEmail);
  await page.getByLabel("Rolle", { exact: true }).selectOption({ label: "Mitarbeiter" });
  await page.getByRole("button", { name: "Einladen" }).click();
  await expect(page.getByText(`Einladung an ${memberEmail} wurde verschickt.`)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Offene Einladungen" })).toBeVisible();

  const link = await linkFromMail(memberEmail, "invite");
  const ctx = await browser.newContext();
  const member = await ctx.newPage();
  await member.goto(link);
  await expect(member.getByRole("heading", { name: "Einladung zu SC Einladung e.V." })).toBeVisible();
  // The token is removed from the address bar after reading.
  expect(member.url()).not.toContain("token=");
  await member.getByRole("link", { name: "Konto erstellen und annehmen" }).click();
  await member.getByLabel("Name").fill("Tom Trainer");
  await member.getByLabel("E-Mail-Adresse").fill(memberEmail);
  await member.getByLabel("Passwort", { exact: true }).fill(PASSWORD);
  await member.getByLabel("Passwort wiederholen").fill(PASSWORD);
  await member.getByRole("button", { name: "Konto erstellen" }).click();
  await member.getByRole("button", { name: "Einladung annehmen" }).click();
  await expect(member).toHaveURL(new RegExp(`/o/${orgId}$`));

  // Navigation hides what the role may not open...
  await expect(member.getByRole("link", { name: "Übersicht" }).first()).toBeVisible();
  await expect(member.getByRole("link", { name: "Benutzer" })).toHaveCount(0);
  await expect(member.getByRole("link", { name: "Einstellungen" })).toHaveCount(0);
  // ...and the backend refuses it even when called directly.
  const res = await member.request.patch("/api/org", {
    headers: { "X-Org-Id": orgId, "X-Requested-With": "e2e" },
    data: { name: "Hijacked" },
  });
  expect(res.status()).toBe(403);
  await member.goto(`/o/${orgId}/settings`);
  await expect(member.getByText("Dafür fehlen dir die Rechte.")).toBeVisible();

  // Owner sees the new member in the list.
  await page.reload();
  await expect(page.getByText("Tom Trainer", { exact: true })).toBeVisible();
  await ctx.close();
});

test("another user cannot open a foreign organisation", async ({ page, browser }) => {
  await register(page, "Anke A", uniqueEmail("a"));
  const orgA = await createOrg(page, "Club A e.V.");
  const ctx = await browser.newContext();
  const other = await ctx.newPage();
  await register(other, "Bernd B", uniqueEmail("b"));
  await other.goto(`/o/${orgA}`);
  await expect(other.getByText("Du hast keinen Zugriff auf diese Organisation.")).toBeVisible();
  await expect(other.getByText("Club A e.V.")).toHaveCount(0);
  await ctx.close();
});

test("create a custom role with selected permissions", async ({ page }) => {
  await register(page, "Rita Rollen", uniqueEmail("roles"));
  await createOrg(page, "Rollen e.V.");
  await page.getByRole("link", { name: "Rollen & Rechte" }).first().click();
  await page.getByRole("button", { name: "Neue Rolle" }).click();
  await page.getByLabel("Name der Rolle").fill("Jugendwart");
  await page.getByLabel("Mitglieder ansehen").check();
  await page.getByLabel("Abteilungen ansehen").check();
  await page.getByRole("button", { name: "Speichern" }).click();
  await expect(page.getByText("Rolle „Jugendwart“ angelegt.")).toBeVisible();
  const card = page.getByRole("article", { name: "Jugendwart" });
  await expect(card.getByText("Eigene Rolle")).toBeVisible();
  await expect(card.getByText("Mitglieder ansehen")).toBeVisible();
  // System roles cannot be edited.
  const vorstand = page.getByRole("article", { name: "Vorstand" });
  await expect(vorstand.getByText("Standardrolle")).toBeVisible();
  await expect(vorstand.getByRole("button", { name: "Bearbeiten" })).toHaveCount(0);
});

test("password reset by e-mail", async ({ page }) => {
  const email = uniqueEmail("reset");
  await register(page, "Rudi Reset", email);
  await page.context().clearCookies();
  await page.goto("/forgot-password");
  await page.getByLabel("E-Mail-Adresse").fill(email);
  await page.getByRole("button", { name: "Link anfordern" }).click();
  await expect(page.getByText(/Wenn ein Konto zu dieser E-Mail-Adresse existiert/)).toBeVisible();

  const link = await linkFromMail(email, "reset-password");
  await page.goto(link);
  const newPassword = "brand-new-passphrase-2026";
  await page.getByLabel("Neues Passwort").fill(newPassword);
  await page.getByLabel("Passwort wiederholen").fill(newPassword);
  await page.getByRole("button", { name: "Passwort speichern" }).click();
  await expect(page.getByText("Dein Passwort wurde geändert.")).toBeVisible();
  await login(page, email, newPassword);
  await expect(page).toHaveURL(/\/orgs/);
});

test("mobile layout uses a menu button", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await register(page, "Mia Mobil", uniqueEmail("mobile"));
  await createOrg(page, "Mobil e.V.");
  await expect(page.getByRole("navigation", { name: "Hauptnavigation" })).toBeHidden();
  await page.getByRole("button", { name: "Menü öffnen" }).click();
  await page.getByRole("dialog", { name: "Menü" }).getByRole("link", { name: "Rollen & Rechte" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Rollen & Rechte" })).toBeVisible();
});

test("switch on two-factor login and sign in with a code", async ({ page }) => {
  const email = uniqueEmail("mfa");
  await register(page, "Max MFA", email);
  await page.goto("/account");
  await page.getByRole("button", { name: "Einrichten" }).click();
  await expect(page.getByRole("img", { name: "QR-Code für die Authenticator-App" })).toBeVisible();
  const secret = (await page.getByTestId("totp-secret").textContent())!.trim();
  const enableCode = totp(secret);
  await page.getByLabel("Bestätigungscode").fill(enableCode);
  await page.getByRole("button", { name: "Aktivieren" }).click();
  await expect(page.getByText("Aktiv", { exact: true })).toBeVisible();

  await page.context().clearCookies();
  await login(page, email);
  // The code that switched 2FA on is used up (each code works once); the next step's works.
  await page.getByLabel("Bestätigungscode").fill(enableCode);
  await page.getByRole("button", { name: "Anmelden" }).click();
  await expect(page.locator('[role="alert"]:not(#__next-route-announcer__)')).toBeVisible();
  await page.getByLabel("Bestätigungscode").fill(totp(secret, Date.now() + 30_000));
  await page.getByRole("button", { name: "Anmelden" }).click();
  await expect(page).toHaveURL(/\/orgs/);
});
