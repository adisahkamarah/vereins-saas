"""Which jobs run on a schedule, and the watchdog that notices when one stops running.

SCHEDULED lists every periodic job with its cron line and how long it may go without a
successful run before it counts as overdue. The worker registers exactly these jobs
(see app.jobs.worker), and the watchdog and GET /ops/jobs check exactly these.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.db import get_engine
from app.jobs.alerts import raise_alert


@dataclass(frozen=True)
class Scheduled:
    name: str
    cron: str  # in APP_JOBS_TIMEZONE
    max_age: timedelta  # longest allowed gap between successful runs


PURGE_IMPORTS = Scheduled("purge_expired_imports", "30 3 * * *", timedelta(hours=26))
WATCHDOG = Scheduled("watchdog", "5 * * * *", timedelta(hours=3))

SCHEDULED: tuple[Scheduled, ...] = (PURGE_IMPORTS, WATCHDOG)


@dataclass(frozen=True)
class JobHealth:
    name: str
    last_success_at: datetime | None
    last_status: str | None
    overdue: bool


def job_health(now: datetime | None = None) -> list[JobHealth]:
    """Health of every scheduled job.

    A job is overdue when its last success is older than its max_age. A job that has never
    succeeded is measured from the first recorded run of any job, so a fresh deployment
    does not raise alerts in its first hours. With no recorded run at all the scheduler
    has never started, and every job counts as overdue.
    """
    now = now or datetime.now(UTC)
    with get_engine().connect() as c:
        first_run = c.scalar(text("SELECT min(started_at) FROM job_runs"))
        rows = {
            r.job: r
            for r in c.execute(
                text(
                    """
                    SELECT job,
                           max(finished_at) FILTER (WHERE status = 'succeeded') AS last_ok,
                           (array_agg(status ORDER BY started_at DESC))[1] AS last_status
                    FROM job_runs GROUP BY job
                    """
                )
            )
        }
    result = []
    for job in SCHEDULED:
        row = rows.get(job.name)
        last_ok = row.last_ok if row else None
        # No run of any job yet means the scheduler has never started: overdue.
        since = last_ok or first_run
        overdue = since is None or now - since > job.max_age
        result.append(JobHealth(job.name, last_ok, row.last_status if row else None, overdue))
    return result


def watchdog(now: datetime | None = None) -> int:
    """Raise one alert per overdue job and day. Returns the number of new alerts."""
    now = now or datetime.now(UTC)
    raised = 0
    for h in job_health(now):
        if h.overdue and h.name != WATCHDOG.name:
            last = h.last_success_at.isoformat() if h.last_success_at else "never"
            if raise_alert(
                "job_stale",
                h.name,
                now.date().isoformat(),
                f"Job {h.name} has had no successful run within its allowed interval. "
                f"Last success: {last}.",
            ):
                raised += 1
    return raised
