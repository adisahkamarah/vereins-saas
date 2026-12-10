"""Application settings, read from environment variables (prefix APP_)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="APP_", env_file=".env", extra="ignore")

    # Runtime connection: a NON-owner role, so Postgres row-level security applies.
    database_url: str = "postgresql+psycopg://vereins_app:vereins_app@localhost:5432/vereins"
    # Migration connection: the table owner. Never used by the running API.
    migration_database_url: str = (
        "postgresql+psycopg://vereins_owner:vereins_owner@localhost:5432/vereins"
    )
    # Fernet key (urlsafe base64, 32 bytes) for field-level encryption (TOTP secrets, later IBANs).
    encryption_key: str = "dev-only-key-change-me-dev-only-key-change-me="
    session_ttl_hours: int = 12
    cookie_secure: bool = True
    environment: str = "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()
