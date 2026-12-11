"""Department scope: which departments' people a user may access (decisions D7, D5).

The scope is set per module on the role: a role can see all members but only the
employees of its own departments, or the other way round.
"""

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


def scope_departments(db: Session, ctx: OrgContext, module: str = "members") -> set[UUID] | None:
    """None = everyone; otherwise the departments whose people (in `module`) the user may
    access."""
    if ctx.scope_for(module) == "all":
        return None
    return set(db.scalars(_SCOPE_SQL, {"m": ctx.membership_id}))
