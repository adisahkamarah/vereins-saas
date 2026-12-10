"""Department scope: which departments' members a user may access (decision D7)."""

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.deps import OrgContext

_SCOPE_SQL = text(
    """
    WITH RECURSIVE scope(id) AS (
        SELECT department_id FROM user_departments WHERE org_membership_id = :m
        UNION
        SELECT d.id FROM departments d JOIN scope s ON d.parent_id = s.id
    )
    SELECT id FROM scope
    """
)


def scope_departments(db: Session, ctx: OrgContext) -> set[UUID] | None:
    """None = all members; otherwise the departments whose members the user may access."""
    if ctx.member_scope == "all":
        return None
    return set(db.scalars(_SCOPE_SQL, {"m": ctx.membership_id}))
