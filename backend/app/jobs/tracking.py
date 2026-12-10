"""Run records for scheduled jobs: once per run key, attempts counted, outcome stored.

`run_tracked(job, run_key, fn)` is the only way scheduled work runs (ADR-016):

- Idempotent: (job, run_key) is unique. A run that already succeeded is skipped, so a
  second trigger on the same day does nothing. A run that is still marked running is
  skipped too, unless it started more than STALE_RUNNING ago (a crashed worker), in which
  case it is taken over as a new attempt.
- Retries: a failure marks the run failed and re-raises, so the job queue schedules the
  next attempt. After MAX_ATTEMPTS failures the run is marked dead and an alert is raised.
- Observable: start, end, attempts, affected rows and an error code (the exception class,
  never its message, which could contain personal data) are stored in job_runs.

The work itself (`fn`) commits in its own transaction before the run is marked
succeeded, so a crash in between leads to a harmless repeat, never to a lost run.
"""

import logging
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import text

from app.db import get_engine
from app.jobs.alerts import raise_alert

log = logging.getLogger("vereins.jobs")

MAX_ATTEMPTS = 5
STALE_RUNNING = timedelta(hours=1)

_CLAIM = text(
    """
    INSERT INTO job_runs (job, run_key, status, attempts, started_at)
    VALUES (:job, :key, 'running', 1, now())
    ON CONFLICT (job, run_key) DO UPDATE
        SET status = 'running', attempts = job_runs.attempts + 1, started_at = now(),
            finished_at = NULL, error_code = NULL, affected_count = NULL
        WHERE job_runs.status = 'failed'
           OR (job_runs.status = 'running'
               AND job_runs.started_at < now() - make_interval(secs => :stale))
    RETURNING attempts
    """
)


def run_tracked(job: str, run_key: str, fn: Callable[[], int]) -> int | None:
    """Run `fn` once for (job, run_key). Returns the affected count, or None if skipped."""
    with get_engine().begin() as c:
        attempt = c.scalar(
            _CLAIM, {"job": job, "key": run_key, "stale": STALE_RUNNING.total_seconds()}
        )
    if attempt is None:
        log.info("job %s run %s skipped: already done, running or dead", job, run_key)
        return None
    log.info("job %s run %s attempt %d started", job, run_key, attempt)
    try:
        affected = int(fn())
    except Exception as exc:
        dead = attempt >= MAX_ATTEMPTS
        with get_engine().begin() as c:
            c.execute(
                text(
                    "UPDATE job_runs SET status = :s, finished_at = now(), error_code = :e "
                    "WHERE job = :job AND run_key = :key"
                ),
                {
                    "s": "dead" if dead else "failed",
                    "e": type(exc).__name__,
                    "job": job,
                    "key": run_key,
                },
            )
        log.error("job %s run %s attempt %d failed: %s", job, run_key, attempt, type(exc).__name__)
        if dead:
            raise_alert(
                "job_dead",
                job,
                run_key,
                f"Job {job} ({run_key}) failed {attempt} times and will not be retried. "
                f"Last error: {type(exc).__name__}.",
            )
        raise
    with get_engine().begin() as c:
        c.execute(
            text(
                "UPDATE job_runs SET status = 'succeeded', finished_at = now(), "
                "affected_count = :n WHERE job = :job AND run_key = :key"
            ),
            {"n": affected, "job": job, "key": run_key},
        )
    log.info("job %s run %s succeeded: %d affected", job, run_key, affected)
    return affected
