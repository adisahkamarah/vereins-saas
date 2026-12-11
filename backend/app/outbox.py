"""Outbox: one event per change of member (later HR and file) data, in the same transaction.

Events carry ids and names only, never personal values: a consumer (notification, webhook,
payroll change detection; later increments) reads the current record itself, under its
own permissions. `emit` checks the payload so a personal value cannot slip in by mistake.

Every audited change of an entity in OUTBOX_ENTITIES emits an event automatically (see
app.audit), so a new endpoint cannot forget it: all changes to tenant data are audited.
"""

import json
from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

# Entities (as named in the audit log) whose changes go to the outbox.
OUTBOX_ENTITIES = frozenset({"member", "membership_category"})

# Audited reads (the presenter's "view", later "reveal" and "export") are not changes.
READ_ACTIONS = frozenset({"view", "reveal", "export"})


def wanted(entity: str, action: str) -> bool:
    return entity in OUTBOX_ENTITIES and action not in READ_ACTIONS


# The only payload keys that may hold free strings (fixed vocabularies, not personal data).
_STR_KEYS = frozenset({"action", "status", "from_status", "to_status", "module", "kind"})
_SCALARS = (bool, int, UUID, date, datetime, type(None))

# No RETURNING: the API role may insert events but not read them.
_INSERT = text(
    "INSERT INTO outbox_events (org_id, type, entity, entity_id, payload) "
    "VALUES (:org_id, :type, :entity, :entity_id, CAST(:payload AS jsonb))"
)


class UnsafePayload(ValueError):
    pass


def check_payload(payload: dict[str, Any]) -> None:
    for key, value in payload.items():
        if key == "fields":
            if not (isinstance(value, list) and all(isinstance(v, str) for v in value)):
                raise UnsafePayload("fields must be a list of field names")
        elif key == "ids":
            if not (isinstance(value, list) and all(isinstance(v, _SCALARS) for v in value)):
                raise UnsafePayload("ids must be a list of ids")
        elif isinstance(value, str):
            if key not in _STR_KEYS:
                raise UnsafePayload(f"free text not allowed in outbox payload: {key}")
        elif not isinstance(value, _SCALARS):
            raise UnsafePayload(f"unsupported value in outbox payload: {key}")


def _row(org_id: UUID, entity: str, entity_id: Any, action: str, payload: dict) -> dict:
    check_payload(payload)
    return {
        "org_id": org_id,
        "type": f"{entity}.{action}",
        "entity": entity,
        "entity_id": str(entity_id) if entity_id is not None else None,
        "payload": json.dumps(payload, default=str),
    }


def emit(
    db: Session,
    *,
    org_id: UUID,
    entity: str,
    entity_id: Any,
    action: str,
    payload: dict[str, Any] | None = None,
) -> None:
    db.execute(_INSERT, _row(org_id, entity, entity_id, action, payload or {}))


def emit_many(
    db: Session, *, org_id: UUID, entity: str, action: str, entity_ids: list[Any]
) -> None:
    if entity_ids:
        db.execute(_INSERT, [_row(org_id, entity, i, action, {}) for i in entity_ids])
