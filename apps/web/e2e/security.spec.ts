import { expect, test, type Page } from "@playwright/test";
import { createOrg, login, PASSWORD, register, uniqueEmail } from "./helpers";
import { totp } from "./totp";

/** Collect every CSP violation the browser reports on this page. */
function watchCsp(page: Page): string[] {
  const violations: string[] = [];
  page.on("console", (msg) => {
    if (/Content Security Policy/i.test(msg.text())) violations.push(msg.text());
  });
  return violations;
}

test("every page is served with a nonce-based CSP and runs without violations", async ({ page }) => {
  const violations = watchCsp(page);
  const res = await page.goto("/login");
  const csp = res!.headers()["content-security-policy"];
  expect(csp).toMatch(/script-src 'self' 'nonce-[A-Za-z0-9+/=]+' 'strict-dynamic'/);
  expect(csp).toContain("frame-ancestors 'none'");
  expect(csp).not.toContain("unsafe-inline");

  // Every script Next.js rendered carries this request's nonce.
  const nonce = csp.match(/'nonce-([^']+)'/)![1];
  const scripts = await page.locator("script").evaluateAll((els) =>
    els.map((el) => (el as HTMLScriptElement).nonce),
  );
  expect(scripts.length).toBeGreaterThan(0);
  expect(scripts.every((n) => n === nonce)).toBe(true);

  // A fresh nonce per request.
  const again = await page.goto("/login");
  expect(again!.headers()["content-security-policy"]).not.toContain(nonce);

  // Walk through the main screens: nothing may be blocked.
  await register(page, "Clara CSP", uniqueEmail("csp"));
  const orgId = await createOrg(page, "CSP e.V.");
  for (const path of ["", "/members", "/members/new", "/members/import", "/departments", "/roles", "/users", "/settings"]) {
    await page.goto(`/o/${orgId}${path}`);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  }
  await page.goto("/account");
  await page.getByRole("button", { name: "Einrichten" }).click();
  await expect(page.getByRole("img", { name: "QR-Code für die Authenticator-App" })).toBeVisible();
  expect(violations).toEqual([]);
});

test("injected inline code is blocked and reported", async ({ page }) => {
  const violations = watchCsp(page);
  await page.goto("/login");
  const report = page.waitForRequest((r) => r.url().endsWith("/api/csp-report") && r.method() === "POST");
  // A typical XSS payload: markup with an inline event handler.
  await page.evaluate(() => {
    const div = document.createElement("div");
    div.innerHTML = '<img src="/does-not-exist.png" onerror="window.__pwned = true">';
    document.body.appendChild(div);
  });
  await report;
  expect(await page.evaluate(() => (window as unknown as { __pwned?: boolean }).__pwned)).toBeUndefined();
  expect(violations.length).toBeGreaterThan(0);
});

test("API responses cannot be framed or run anything", async ({ request }) => {
  const res = await request.get("/api/health");
  expect(res.headers()["content-security-policy"]).toContain("default-src 'none'");
});

test("backup codes: shown once, sign in with one, then switch 2FA off", async ({ page }) => {
  const email = uniqueEmail("backup");
  await register(page, "Berta Backup", email);
  await page.goto("/account");
  await page.getByRole("button", { name: "Einrichten" }).click();
  const secret = (await page.getByTestId("totp-secret").textContent())!.trim();
  await page.getByLabel("Bestätigungscode").fill(totp(secret));
  await page.getByRole("button", { name: "Aktivieren" }).click();

  const list = page.getByTestId("backup-codes").getByRole("listitem");
  await expect(list).toHaveCount(10);
  const codes = await list.allTextContents();
  await page.getByRole("button", { name: "Ich habe die Codes gesichert" }).click();
  await expect(page.getByTestId("backup-codes")).toBeHidden();
  await expect(page.getByText("10 unbenutzte Backup-Codes.")).toBeVisible();

  // Lost phone: sign in with a backup code instead.
  await page.context().clearCookies();
  await login(page, email);
  await page.getByLabel("Bestätigungscode").fill(codes[0]);
  await page.getByRole("button", { name: "Anmelden" }).click();
  await expect(page).toHaveURL(/\/orgs/);

  // The same code does not work twice.
  await page.context().clearCookies();
  await login(page, email);
  await page.getByLabel("Bestätigungscode").fill(codes[0]);
  await page.getByRole("button", { name: "Anmelden" }).click();
  await expect(page.locator('[role="alert"]:not(#__next-route-announcer__)')).toBeVisible();
  await page.getByLabel("Bestätigungscode").fill(codes[1]);
  await page.getByRole("button", { name: "Anmelden" }).click();
  await expect(page).toHaveURL(/\/orgs/);

  await page.goto("/account");
  await expect(page.getByText("8 unbenutzte Backup-Codes.")).toBeVisible();
  await page.getByRole("button", { name: "Zwei-Faktor-Anmeldung ausschalten" }).click();
  await page.getByLabel("Passwort").fill(PASSWORD);
  await page.getByLabel("Code oder Backup-Code").fill(codes[2]);
  await page.getByRole("button", { name: "Ausschalten" }).click();
  await expect(page.getByText("Nicht aktiv", { exact: true })).toBeVisible();

  await page.context().clearCookies();
  await login(page, email);
  await expect(page).toHaveURL(/\/orgs/);
});
