"""Alembic runs as the table OWNER role (APP_MIGRATION_DATABASE_URL), never as the API role."""

from sqlalchemy import create_engine

from alembic import context
from app.config import get_settings

url = context.config.get_main_option("sqlalchemy.url") or get_settings().migration_database_url


def run_migrations_online() -> None:
    engine = create_engine(url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=None)
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
