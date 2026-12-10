"""Rules for handing out access: nobody can give more than they have themselves."""

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.deps import OrgContext
from app.models import Role, RolePermission

SCOPE_ALL = "all"
SCOPE_OWN = "own_departments"


def touches_members(permissions: set[str] | list[str]) -> bool:
    return any(p.startswith("members.") for p in permissions)


def check_scope_grantable(ctx: OrgContext, scope: str) -> None:
    """A user limited to their own departments cannot hand out access to all members."""
    if scope == SCOPE_ALL and ctx.member_scope != SCOPE_ALL:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="cannot_grant_unheld_permission")


def check_role_grantable(db: Session, ctx: OrgContext, role: Role) -> None:
    perms = set(
        db.scalars(select(RolePermission.permission_key).where(RolePermission.role_id == role.id))
    )
    if not perms <= ctx.permissions:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="cannot_grant_unheld_permission")
    if touches_members(perms):
        check_scope_grantable(ctx, role.member_scope)
