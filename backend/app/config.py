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

    # Links in e-mails point to the web app. Tokens travel in the URL fragment (#...),
    # which browsers never send to any server.
    public_base_url: str = "http://localhost:3000"
    mail_backend: str = "console"  # smtp | console | file | memory
    mail_dir: str = "./dev-mail"
    mail_from: str = "Vereins-SaaS <no-reply@example.invalid>"
    smtp_host: str = "localhost"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""

    # Only enable when the API is reachable exclusively through a trusted proxy
    # (the Next.js app or a load balancer) that sets X-Forwarded-For.
    trust_proxy_headers: bool = False
    # Registrations per IP and hour. Raised only for end-to-end tests.
    register_ip_limit: int = 10

    # Operations (background jobs). Scheduled jobs run in this time zone.
    jobs_timezone: str = "Europe/Berlin"
    # Shared secret for GET /ops/jobs (header X-Ops-Token). Empty = endpoint disabled (404).
    ops_token: str = ""
    # Where alerts for failed or overdue jobs are e-mailed. Empty = only logged and stored.
    ops_alert_email: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
