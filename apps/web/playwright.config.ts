import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests: real browser -> Next.js (port 3000) -> FastAPI (port 8000) -> Postgres.
 * The backend runs against a throw-away database (vereins_e2e) and writes e-mails to files.
 */
const MAIL_DIR = process.env.E2E_MAIL_DIR ?? "/tmp/e2e-mail";

const backendEnv = {
  APP_DATABASE_URL: "postgresql+psycopg://vereins_app:vereins_app@localhost:5432/vereins_e2e",
  APP_COOKIE_SECURE: "false",
  APP_MAIL_BACKEND: "file",
  APP_MAIL_DIR: MAIL_DIR,
  APP_PUBLIC_BASE_URL: "http://localhost:3000",
  APP_TRUST_PROXY_HEADERS: "true",
  APP_ENCRYPTION_KEY: "e2e-only-key",
  APP_REGISTER_IP_LIMIT: "100",
};

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: "http://localhost:3000",
    trace: "retain-on-failure",
    launchOptions: process.env.PW_CHROME_PATH ? { executablePath: process.env.PW_CHROME_PATH } : {},
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
  ],
  webServer: [
    {
      command: `rm -rf ${MAIL_DIR} && uv run python scripts/reset_db.py vereins_e2e && uv run uvicorn app.main:app --port 8000`,
      cwd: "../../backend",
      url: "http://127.0.0.1:8000/health",
      env: backendEnv,
      reuseExistingServer: !process.env.CI,
      timeout: 120_000,
    },
    {
      command: "pnpm start -p 3000",
      url: "http://localhost:3000/login",
      env: { API_URL: "http://127.0.0.1:8000" },
      reuseExistingServer: !process.env.CI,
      timeout: 120_000,
    },
  ],
});
