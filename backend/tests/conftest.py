"""Test setup: a fresh database, the two roles (owner + API), migrations, clean tables per test.

Needs a Postgres superuser URL in APP_TEST_ADMIN_URL
(default: postgresql+psycopg://postgres:postgres@localhost:5432/postgres).
"""

import os
from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, text

ADMIN_URL = os.environ.get(
    "APP_TEST_ADMIN_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/postgres"
)
HOST = ADMIN_URL.split("@", 1)[1].rsplit("/", 1)[0]
TEST_DB = "vereins_test"
OWNER_URL = f"postgresql+psycopg://vereins_owner:vereins_owner@{HOST}/{TEST_DB}"
APP_URL = f"postgresql+psycopg://vereins_app:vereins_app@{HOST}/{TEST_DB}"

os.environ["APP_DATABASE_URL"] = APP_URL
os.environ["APP_MIGRATION_DATABASE_URL"] = OWNER_URL
os.environ["APP_COOKIE_SECURE"] = "false"
os.environ["APP_ENCRYPTION_KEY"] = "test-key"
os.environ["APP_MAIL_BACKEND"] = "memory"
os.environ["APP_PUBLIC_BASE_URL"] = "http://web.test"

TABLES = (
    "outbox_events, rule_values, ops_alerts, job_runs, procrastinate_events, procrastinate_periodic_defers, procrastinate_jobs, procrastinate_workers, "
    "import_rows, import_jobs, membership_departments, user_departments, memberships, membership_categories, persons, auth_attempts, password_reset_tokens, invitations, audit_events, departments, org_memberships, role_permissions, roles, organizations, "
    "support_operators, mfa_backup_codes, sessions, users"
)


def _create_database() -> None:
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)"))
        for role in ("vereins_owner", "vereins_app"):
            exists = c.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role})
            if not exists:
                c.execute(text(f"CREATE ROLE {role} LOGIN PASSWORD '{role}'"))
        # The API role must never bypass row-level security.
        c.execute(text("ALTER ROLE vereins_app NOSUPERUSER NOBYPASSRLS"))
        c.execute(text(f"CREATE DATABASE {TEST_DB} OWNER vereins_owner"))
    admin.dispose()


@pytest.fixture(scope="session", autouse=True)
def database() -> Iterator[None]:
    _create_database()
    from alembic.config import Config

    from alembic import command

    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "alembic"))
    cfg.set_main_option("sqlalchemy.url", OWNER_URL)
    command.upgrade(cfg, "head")
    yield
    from app.db import get_engine

    get_engine().dispose()


@pytest.fixture(autouse=True)
def clean_tables(database) -> Iterator[None]:
    from app import mail

    mail.OUTBOX.clear()
    yield
    owner = create_engine(OWNER_URL)
    with owner.begin() as c:
        c.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
    owner.dispose()


@pytest.fixture
def owner_engine():
    engine = create_engine(OWNER_URL)
    yield engine
    engine.dispose()


@pytest.fixture
def app_engine():
    engine = create_engine(APP_URL)
    yield engine
    engine.dispose()
