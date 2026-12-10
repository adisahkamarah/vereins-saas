"""Scheduled maintenance, meant to run once a day (cron or the job runner).

Usage: uv run python -m app.maintenance
Runs with the API's database role (APP_DATABASE_URL); it needs no organisation context.
"""

import logging

from sqlalchemy import text

from app.db import get_engine

log = logging.getLogger("maintenance")


def purge_expired_imports() -> int:
    """Delete the raw rows of imports older than 30 days (decision D8). Returns the count
    of imports purged. Members created by those imports are not touched."""
    with get_engine().begin() as conn:
        return int(conn.scalar(text("SELECT purge_expired_imports()")) or 0)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    log.info("purged imports: %d", purge_expired_imports())


if __name__ == "__main__":
    main()
