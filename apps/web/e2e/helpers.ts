import { expect, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

export const PASSWORD = "correct-horse-battery-staple";
const MAIL_DIR = process.env.E2E_MAIL_DIR ?? "/tmp/e2e-mail";

export function uniqueEmail(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.org`;
}

/** Path + fragment of the last link of `kind` sent to `to` (e.g. "/invite#token=..."). */
export async function linkFromMail(to: string, kind: "invite" | "reset-password"): Promise<string> {
  for (let i = 0; i < 50; i++) {
    if (fs.existsSync(MAIL_DIR)) {
      const files = fs.readdirSync(MAIL_DIR).sort().reverse();
      for (const f of files) {
        const body = fs.readFileSync(path.join(MAIL_DIR, f), "utf8");
        if (!body.startsWith(`To: ${to}\n`)) continue;
        const m = body.match(new RegExp(`https?://[^/]+(/${kind}#token=[\\w-]+)`));
        if (m) return m[1];
      }
    }
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error(`no ${kind} mail for ${to}`);
}

export async function register(page: Page, name: string, email: string, password = PASSWORD) {
  await page.goto("/register");
  await page.getByLabel("Name").fill(name);
  await page.getByLabel("E-Mail-Adresse").fill(email);
  await page.getByLabel("Passwort", { exact: true }).fill(password);
  await page.getByLabel("Passwort wiederholen").fill(password);
  await page.getByRole("button", { name: "Konto erstellen" }).click();
  await expect(page).toHaveURL(/\/orgs\/new/);
}

/** Alerts in page content (excludes Next.js's own route announcer). */
export const alert = (page: Page) => page.locator('[role="alert"]:not(#__next-route-announcer__)');

export async function login(page: Page, email: string, password = PASSWORD) {
  await page.goto("/login");
  await page.getByLabel("E-Mail-Adresse").fill(email);
  await page.getByLabel("Passwort").fill(password);
  await page.getByRole("button", { name: "Anmelden" }).click();
}

export async function createOrg(page: Page, name: string): Promise<string> {
  await page.goto("/orgs/new");
  await page.getByLabel("Name der Organisation").fill(name);
  await page.getByRole("button", { name: "Organisation anlegen" }).click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
  const id = page.url().split("/o/")[1].split("/")[0];
  return id;
}
