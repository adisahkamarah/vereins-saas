from fastapi import APIRouter, Query
from sqlalchemy import select

from app.deps import DB, OrgContext, require
from app.models import AuditEvent
from app.permissions import Perm
from app.schemas import AuditEventOut

router = APIRouter(prefix="/org/audit-events", tags=["audit"])


@router.get("", response_model=list[AuditEventOut])
def list_events(
    db: DB,
    limit: int = Query(100, ge=1, le=500),
    before_id: int | None = None,
    ctx: OrgContext = require(Perm.AUDIT_READ),
) -> list[AuditEvent]:
    q = select(AuditEvent).order_by(AuditEvent.id.desc()).limit(limit)
    if before_id:
        q = q.where(AuditEvent.id < before_id)
    return list(db.scalars(q).all())
