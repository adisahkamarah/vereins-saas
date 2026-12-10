"""Database engine and tenant-scoped sessions.

Every request runs in ONE transaction. Before any query, the transaction sets
`app.user_id` and (for org-scoped requests) `app.org_id` with set_config(..., true),
which is transaction-local. Row-level security policies read these settings, so a
query can never see another organisation's rows, even if application code forgets
a WHERE clause.
"""

from collections.abc import Iterator
from functools import lru_cache
from uuid import UUID

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True)


@lru_cache
def _session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def set_tenant_context(db: Session, *, user_id: UUID | None, org_id: UUID | None) -> None:
    db.execute(
        text("SELECT set_config('app.user_id', :u, true), set_config('app.org_id', :o, true)"),
        {"u": str(user_id) if user_id else "", "o": str(org_id) if org_id else ""},
    )


def get_db() -> Iterator[Session]:
    db = _session_factory()()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
