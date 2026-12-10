"""Maintenance work that runs on a schedule.

In production the worker runs it daily (uv run python -m app.jobs, see app.jobs.worker).
`uv run python -m app.maintenance` runs today's purge by hand through the same run
record, so it does nothing if today's scheduled run has already succeeded.
Both use the API's database role (APP_DATABASE_URL) and need no organisation context.
"""

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import text

from app.config import get_settings
from app.db import get_engine

log = logging.getLogger("maintenance")


def purge_expired_imports() -> int:
    """Delete the raw rows of imports older than 30 days (decision D8). Returns the count
    of imports purged. Members created by those imports are not touched. Safe to repeat:
    already purged imports are skipped by the database function."""
    with get_engine().begin() as conn:
        return int(conn.scalar(text("SELECT purge_expired_imports()")) or 0)


def main() -> None:
    from app.jobs.tracking import run_tracked

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    today = datetime.now(ZoneInfo(get_settings().jobs_timezone)).strftime("%Y-%m-%d")
    result = run_tracked("purge_expired_imports", today, purge_expired_imports)
    if result is None:
        log.info("today's purge has already run (or is running); nothing to do")
    else:
        log.info("purged imports: %d", result)


if __name__ == "__main__":
    main()
