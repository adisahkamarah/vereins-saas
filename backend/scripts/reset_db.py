"""Create (or recreate) a local database with the two roles and run all migrations.

Usage: uv run python scripts/reset_db.py vereins_dev
Needs APP_ADMIN_URL (a Postgres superuser), default postgres:postgres@localhost.
For local development and end-to-end tests only.
"""

import os
import sys

from alembic.config import Config
from sqlalchemy import create_engine, text

from alembic import command

ADMIN_URL = os.environ.get(
    "APP_ADMIN_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/postgres"
)


def main(db: str) -> None:
    if not db.replace("_", "").isalnum():
        raise SystemExit("invalid database name")
    host = ADMIN_URL.split("@", 1)[1].rsplit("/", 1)[0]
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)"))
        for role in ("vereins_owner", "vereins_app"):
            if not c.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role}):
                c.execute(text(f"CREATE ROLE {role} LOGIN PASSWORD '{role}'"))
        c.execute(text("ALTER ROLE vereins_app NOSUPERUSER NOBYPASSRLS"))
        c.execute(text(f"CREATE DATABASE {db} OWNER vereins_owner"))
    admin.dispose()
    here = os.path.dirname(os.path.abspath(__file__))
    cfg = Config(os.path.join(here, "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(here, "..", "alembic"))
    cfg.set_main_option(
        "sqlalchemy.url", f"postgresql+psycopg://vereins_owner:vereins_owner@{host}/{db}"
    )
    command.upgrade(cfg, "head")
    print(f"database {db} ready")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "vereins_dev")
