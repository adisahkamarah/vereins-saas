"""Append-only audit log. Every change to tenant data writes an event in the same transaction."""

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

# Plain SQL INSERT without RETURNING: platform-level events (org_id NULL, e.g. login) are
# intentionally not readable by the API role, so they must never be read back.
_INSERT = text(
    "INSERT INTO audit_events (org_id, actor_user_id, entity, entity_id, action, diff) "
    "VALUES (:org_id, :actor, :entity, :entity_id, :action, CAST(:diff AS jsonb))"
)


def record(
    db: Session,
    *,
    org_id: UUID | None,
    actor_user_id: UUID | None,
    entity: str,
    entity_id: Any,
    action: str,
    diff: dict[str, Any] | None = None,
) -> None:
    db.flush()  # write pending ORM changes first, so the event follows the change it records
    db.execute(
        _INSERT,
        {
            "org_id": org_id,
            "actor": actor_user_id,
            "entity": entity,
            "entity_id": str(entity_id) if entity_id is not None else None,
            "action": action,
            "diff": json.dumps(diff or {}, default=str),
        },
    )
