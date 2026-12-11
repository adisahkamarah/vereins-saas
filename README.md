# Vereins-SaaS

Administration platform for German Vereine that pay people (members, volunteers,
Übungsleiter, Minijobber, staff). Product UI is German.

Strategy, MVP scope, architecture and decisions live in the central project document
(Claude Doc, linked from the project). This repository holds the code.

## Status

Phase 1 (foundation), backend part: authentication with TOTP 2FA, multi-tenant
organisations with Postgres row-level security, roles and permissions, departments,
append-only audit log. No member, payroll or finance features yet. Everything uses
synthetic test data; nothing here is certified or legally validated.

Phase 2 (membership management and CSV import) is in progress, in small increments.
Increment 2.0 (groundwork): switchable modules are enforced by the backend
(`require(..., module="members")` answers `module_disabled` when a module is off), more
legal forms (eG, AG, PartG, public-law bodies), default modules per legal form, and the
`members.import` permission.
Increment 2.1: persons, memberships and membership categories (API only): paginated member
list with search and filters, status workflow (antrag, aktiv, ruhend, beendet), archiving
instead of deletion, automatic member numbers, audit without personal values.
Increment 2.2: member screens in the web app (list, search, filters, add, edit, status
changes, archive, categories), shown only while the module is on.
Increment 2.3: departments for members and users; roles can be limited to members of
the user's own departments (and sub-departments), enforced in every member endpoint.
Increment 2.4: member import, part 1 (API only): CSV upload (max. 5 MB / 5,000 rows;
UTF-8, UTF-8 with BOM, UTF-16, Windows-1252; separator `;`, `,` or tab), column mapping
with German header suggestions, row validation with German messages, and a preview.
Nothing is written to members until the commit.
Increment 2.5: member import, part 2 (API only): duplicate detection against existing
members and within the file (same member number: certain; same e-mail or name and birth
date: likely, can be taken in on purpose; same name: warning), row selection, an
all-or-nothing commit that checks rules and duplicates again, summary, `GET
/org/members?import_id=`, an error report CSV with formulas neutralised, and
`purge_expired_imports()` for the 30-day clean-up (to be scheduled daily in production).
Increment 2.6: import wizard in the web app (Mitglieder → Importieren): upload, column
mapping with sample values, preview with filters and per-row choice, confirmation,
summary with links to the new members, and the error report download.
Phase 2 is complete. Saved mappings and undo of an import (increment 2.7) are in the
backlog.

Phase 3 (employee management and HR) is in progress. Increment 3.0: reliable background
jobs. A Procrastinate worker (`uv run python -m app.jobs`) runs the daily import purge at
03:30 German time and an hourly watchdog; every run is recorded once per day in
`job_runs`, retried up to 5 times, and alerts are raised for dead or overdue jobs.
`GET /ops/jobs` (header `X-Ops-Token`) reports job health for an uptime monitor.
Container images and a staging compose setup are in `backend/Dockerfile`,
`apps/web/Dockerfile` and `deploy/` (see `deploy/README.md`).

Increment 3.1: security. 2FA backup codes (10, single use, shown once), switching 2FA off
with password plus code, an operator-only 2FA reset (`python -m app.admin reset-2fa`), a
rule that some permissions only work with 2FA (`permissions.MFA_REQUIRED`),
a nonce-based Content-Security-Policy on every page (`apps/web/src/proxy.ts`) with
violation reports logged by `POST /csp-report`, and a login lockout that a stranger cannot
trigger from elsewhere (see Security notes).

Increment 3.2: HR groundwork (backend). Modules follow two setup answers ("has members?",
"employs people?"); the legal form only names roles and departments (e.g. GmbH:
Geschäftsführung, Teams) and pre-fills the answers, and never switches HR on. New
`hr` module, HR permissions (`hr.read`, `hr.manage`, `hr.absences.approve`, and
`hr.pay.read`, `hr.pay.manage`, `hr.payroll_data`, `hr.health`, which need 2FA), a
Personalverwaltung role, a department scope per module (`roles.hr_scope`), `GET
/legal-forms`, versioned data keys with rotation, the data classification registry and
presenter, `rule_values` (marked unverified) with `GET /rule-values`, and the outbox. No
employee records yet (increment 3.3); setup question screens come in 3.4.

## Layout

- `backend/` FastAPI app (`app/`), Alembic migrations, pytest suite
- `apps/web/` Next.js frontend
- `deploy/` container setup for staging (provider-neutral)

## Run the backend tests

Needs Python 3.12+, [uv](https://docs.astral.sh/uv/) and a local PostgreSQL 16 with a
superuser. The tests create their own database `vereins_test` and two roles:

- `vereins_owner` owns the tables and runs migrations
- `vereins_app` is what the API connects as; it is not the owner, so row-level security
  always applies to it

```bash
cd backend
uv sync
APP_TEST_ADMIN_URL=postgresql+psycopg://postgres:postgres@localhost:5432/postgres uv run pytest -q
```

## Security notes

- Every org-owned table has `org_id` and a row-level security policy on
  `app_current_org()`, set per request transaction from the `X-Org-Id` header after a
  membership check.
- Session tokens are stored only as SHA-256 digests; TOTP secrets are encrypted at rest;
  2FA backup codes are stored only as keyed digests (HMAC) bound to the user.
- Login lockout: 5 failures lock the pair (e-mail, IP), or (e-mail, known device) for a
  browser that signed in to the account before. Across all IPs, 20 failures per hour block
  further attempts from unknown browsers for that account and e-mail the owner once; known
  devices keep working, and a password reset lifts the block. 30 failures per IP per
  15 minutes still apply.
- Known-device marker (`vs_device` cookie): HMAC-signed over user, device epoch and issue
  time; grants no access. Checked on the server: ignored after 90 days, and revoked for
  all browsers at once (users.device_epoch) by a password reset, switching 2FA off and an
  operator 2FA reset.
- TOTP codes are accepted once (RFC 6238 section 5.2): the last accepted 30-second step is
  stored per user and raised by one conditional UPDATE, for login, switching 2FA on and
  off, and new backup codes. Codes from the previous and next step are accepted for clock
  drift, but never one older than or equal to the last used. Backup codes are used up by
  the same kind of conditional UPDATE; both are tested with concurrent requests.
- 2FA reset by support: only via `python -m app.admin reset-2fa` on the server, with two
  different enrolled support operators who each confirm with their own authenticator
  code, and a ticket. Operators are enrolled with the owner database credentials only.
  See `deploy/README.md`.
- Pages carry a strict CSP (per-request nonce, `'strict-dynamic'`, no inline scripts,
  `frame-ancestors 'none'`); API responses carry `default-src 'none'`.
- Writes require an `X-Requested-With` header (CSRF protection for cookie sessions).
- The API role can only `SELECT` and `INSERT` audit events.
- Field encryption uses versioned data keys (`v<n>$` prefix; values from before 3.2 are
  version 1). `python -m app.key_rotation report|rotate` re-encrypts old values with a
  compare-and-set per value; steps in `backend/app/key_rotation.py`. The root secret
  `APP_ENCRYPTION_KEY` (HMAC for backup codes and device markers) is not rotated by it.
- Data classification (`app/classification.py`): every field of every member and HR API
  model has a class (internal, personal, contact, pay, payroll_id, special), shown in
  OpenAPI as `x-data-class`. Pay, payroll identifiers and special-category data need
  `hr.pay.read`, `hr.payroll_data` and `hr.health` (all three only with 2FA); the presenter
  withholds them otherwise and audits every read (field names and ids, never values).
  CI fails on an unclassified field or a protected field without an encrypted column.
- Legal values (`rule_values`, `python -m app.rules`) carry a source and start
  "unverified"; nothing here has been checked by a legal expert.
- Outbox: every member change writes an event (ids only) in the same transaction; the API
  role can insert events but not read or change them.
