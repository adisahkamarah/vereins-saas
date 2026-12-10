"""Procrastinate app, tasks and periodic schedule (ADR-016).

Run the worker (it also runs the schedule):  uv run python -m app.jobs
Every task body goes through run_tracked, so it is idempotent per run key, counted,
retried with backoff by the queue, and raises an alert once it is dead.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from procrastinate import App, PsycopgConnector, RetryStrategy

from app.config import get_settings
from app.jobs.schedule import PURGE_IMPORTS, WATCHDOG, watchdog
from app.jobs.tracking import MAX_ATTEMPTS, run_tracked
from app.maintenance import purge_expired_imports

QUEUE = "maintenance"
# Waits between attempts: 30 s + 6^(n+1) s, i.e. about 36 s, 66 s, 4 min, 22 min.
RETRY = RetryStrategy(max_attempts=MAX_ATTEMPTS, wait=30, exponential_wait=6)


def _conninfo() -> str:
    # SQLAlchemy URL -> libpq URL. The worker uses the API's role: no owner rights.
    return get_settings().database_url.replace("postgresql+psycopg://", "postgresql://", 1)


app = App(connector=PsycopgConnector(conninfo=_conninfo()))


def run_key_for(timestamp: int, fmt: str) -> str:
    """Run key from the scheduled time in the jobs time zone (e.g. the local day)."""
    tz = ZoneInfo(get_settings().jobs_timezone)
    return datetime.fromtimestamp(timestamp, tz).strftime(fmt)


@app.periodic(
    cron=PURGE_IMPORTS.cron, periodic_id=PURGE_IMPORTS.name, tzinfo=get_settings().jobs_timezone
)
@app.task(name=PURGE_IMPORTS.name, queue=QUEUE, retry=RETRY, queueing_lock=PURGE_IMPORTS.name)
def purge_expired_imports_task(timestamp: int) -> None:
    run_tracked(PURGE_IMPORTS.name, run_key_for(timestamp, "%Y-%m-%d"), purge_expired_imports)


@app.periodic(cron=WATCHDOG.cron, periodic_id=WATCHDOG.name, tzinfo=get_settings().jobs_timezone)
@app.task(name=WATCHDOG.name, queue=QUEUE, retry=RETRY, queueing_lock=WATCHDOG.name)
def watchdog_task(timestamp: int) -> None:
    run_tracked(WATCHDOG.name, run_key_for(timestamp, "%Y-%m-%dT%H"), watchdog)
