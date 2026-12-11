"""Append-only audit log. Every change to tenant data writes an event in the same transaction."""

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app import outbox

# Plain SQL INSERT without RETURNING: platform-level events (org_id NULL, e.g. login) are
# intentionally not readable by the API role, so they must never be read back.
INSERT = text(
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
        INSERT,
        {
            "org_id": org_id,
            "actor": actor_user_id,
            "entity": entity,
            "entity_id": str(entity_id) if entity_id is not None else None,
            "action": action,
            "diff": json.dumps(diff or {}, default=str),
        },
    )
    if org_id is not None and outbox.wanted(entity, action):
        outbox.emit(db, org_id=org_id, entity=entity, entity_id=entity_id, action=action)


def record_many(
    db: Session,
    *,
    org_id: UUID,
    actor_user_id: UUID | None,
    entity: str,
    action: str,
    events: list[tuple[Any, dict[str, Any]]],
) -> None:
    """Many events of one kind in one round trip, e.g. one per member created by an import."""
    if not events:
        return
    db.flush()
    db.execute(
        INSERT,
        [
            {
                "org_id": org_id,
                "actor": actor_user_id,
                "entity": entity,
                "entity_id": str(entity_id),
                "action": action,
                "diff": json.dumps(diff, default=str),
            }
            for entity_id, diff in events
        ],
    )
    if outbox.wanted(entity, action):
        outbox.emit_many(
            db, org_id=org_id, entity=entity, action=action, entity_ids=[e for e, _ in events]
        )
