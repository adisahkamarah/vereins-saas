"""Rules for handing out access: nobody can give more than they have themselves."""

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.deps import OrgContext
from app.models import Role, RolePermission
from app.permissions import SCOPED_MODULES, module_of

SCOPE_ALL = "all"
SCOPE_OWN = "own_departments"


def touches(module: str, permissions: set[str] | list[str]) -> bool:
    return any(module_of(p) == module for p in permissions)


def touches_members(permissions: set[str] | list[str]) -> bool:
    return touches("members", permissions)


def check_scope_grantable(ctx: OrgContext, scope: str, module: str = "members") -> None:
    """A user limited to their own departments in a module cannot hand out access to
    everyone in that module."""
    if scope == SCOPE_ALL and ctx.scope_for(module) != SCOPE_ALL:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="cannot_grant_unheld_permission")


def check_scopes_grantable(ctx: OrgContext, permissions, scopes: dict[str, str]) -> None:
    """For every module the permissions touch, the role's scope there must be grantable."""
    for module in SCOPED_MODULES:
        if touches(module, permissions):
            check_scope_grantable(ctx, scopes[module], module)


def role_scopes(role: Role) -> dict[str, str]:
    return {"members": role.member_scope, "hr": role.hr_scope}


def check_role_grantable(db: Session, ctx: OrgContext, role: Role) -> None:
    perms = set(
        db.scalars(select(RolePermission.permission_key).where(RolePermission.role_id == role.id))
    )
    if not perms <= ctx.grantable():
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="cannot_grant_unheld_permission")
    check_scopes_grantable(ctx, perms, role_scopes(role))
