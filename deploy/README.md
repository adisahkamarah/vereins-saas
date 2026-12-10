# Deployment (provider-neutral, ADR-016)

The same container images run on any host. The hosting provider is chosen before the
pilot (Phase 3 decision D10); until then `compose.yaml` is the reference setup for staging.

| Service | Image | Command | Notes |
| --- | --- | --- | --- |
| `db` | postgres:16 | | Staging only; production uses a managed EU Postgres. `initdb/01-roles.sh` creates the owner and app roles. |
| `migrate` | backend | `alembic upgrade head` | One-off, as the owner role, before `api` and `worker` start |
| `api` | backend | `uvicorn app.main:app` | Not published; reached only through `web` |
| `worker` | backend | `python -m app.jobs` | Runs background jobs and the daily schedule; run exactly one per environment for now |
| `web` | web | `next start` | The only published port; put a TLS proxy in front |

```bash
cp deploy/.env.example deploy/.env   # set real secrets; never commit deploy/.env
docker compose -f deploy/compose.yaml --env-file deploy/.env up -d --build
```

## Scheduled jobs

| Job | When (Europe/Berlin) | Allowed gap |
| --- | --- | --- |
| `purge_expired_imports` | daily 03:30 | 26 hours |
| `watchdog` | hourly at :05 | 3 hours |

Every run is recorded in `job_runs` once per run key (the day, or the hour for the
watchdog). A failed run is retried up to 5 times with growing waits; then it is marked
dead and an alert is stored in `ops_alerts`, logged, and e-mailed to
`APP_OPS_ALERT_EMAIL`. The watchdog raises one alert per day for a job that is overdue.
`python -m app.maintenance` runs today's purge by hand and does nothing if it already ran.

## Monitoring (required before production)

The in-process watchdog cannot notice a stopped worker. Point an external uptime monitor
at `GET https://<web-host>/api/ops/jobs` with header `X-Ops-Token: $APP_OPS_TOKEN`. It
answers 200 when every scheduled job is on time and 503 when one is overdue, dead, or the
scheduler has never run.

## Support: 2FA reset

Only for a person who has lost both their authenticator app and every backup code.
Organisation admins cannot do this by design.

**Operators.** Support operators are named people with their own authenticator app.
They are enrolled with the owner database credentials (`APP_MIGRATION_DATABASE_URL`),
which the running API does not have; the API role can only read the list:

    docker compose run --rm migrate python -m app.admin add-operator alice
    docker compose run --rm migrate python -m app.admin add-operator bob --approved-by alice
    docker compose run --rm migrate python -m app.admin deactivate-operator bob --approved-by alice

The first operator needs no approval (recorded as `support_operator_bootstrapped`); every
later change needs a current code from another active operator. The authenticator secret
is shown once.

**Reset.**

1. Open a support ticket (format `SUP-123`). Verify the person's identity by a channel
   other than the account's e-mail, for example a call back to a number already known to
   their organisation's board, confirmed by a second board member. This identity check is
   a manual process that has not been reviewed yet; agree on it before the pilot.
2. Run, with a second operator present:
   `docker compose exec api python -m app.admin reset-2fa <email> --ticket SUP-123 --operator alice --approved-by bob`
   Both operators are asked for a current code from their own authenticator (typed, not
   passed on the command line). Each code works once.
3. The command turns 2FA off, ends every session, revokes every known-device marker,
   records `mfa_reset_by_operator` in the audit log with ticket, operator, approver and the
   server account (`user@host`) that ran it, and e-mails the account.

**Limits.** Whoever controls the server or the owner database credentials can bypass this
procedure; the two-operator rule protects against a single operator acting alone and
against social engineering of one person, not against a compromised server. The ticket
number is checked for its format only, not against a ticket system.

## Content-Security-Policy reports

Browsers send CSP violations to `/api/csp-report`; the API logs them as
`CSP violation: directive=… blocked=… page=…` (URLs without query or fragment), at most 60
per IP per 15 minutes. Watch these after each release: a new entry usually means a change
loads something the policy does not allow.

## Prerequisites still open

- Hosting provider with managed Postgres, object storage and a data processing agreement.
- A sending domain and e-mail provider (increment 3.E); until then alerts are only stored
  and logged unless SMTP is configured.
- An external uptime monitor for `/api/ops/jobs`.
- TLS termination in front of `web`; keep `APP_COOKIE_SECURE=true` there.
