"""Role and permission management.

System roles are fixed. Custom roles can be created, changed and deleted by users with
roles.manage. Nobody can grant a permission they do not hold themselves.
"""

import re
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import delete, func, select

from app import audit
from app.deps import DB, OrgContext, require
from app.grants import check_scopes_grantable, role_scopes
from app.models import Invitation, OrgMembership, Role, RolePermission
from app.permissions import Perm
from app.schemas import RoleCreateIn, RoleOut, RoleUpdateIn

router = APIRouter(tags=["roles"])


@router.get("/permissions", response_model=list[str])
def permission_catalogue() -> list[str]:
    return sorted(p.value for p in Perm)


def _role_out(db: DB, role: Role) -> RoleOut:
    perms = db.scalars(
        select(RolePermission.permission_key).where(RolePermission.role_id == role.id)
    ).all()
    return RoleOut(
        id=role.id,
        key=role.key,
        name=role.name,
        is_system=role.is_system,
        permissions=sorted(perms),
        member_scope=role.member_scope,
        hr_scope=role.hr_scope,
    )


def _check_grantable(ctx: OrgContext, permissions: list[str]) -> None:
    unknown = set(permissions) - {p.value for p in Perm}
    if unknown:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="unknown_permission")
    if not set(permissions) <= ctx.grantable():
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="cannot_grant_unheld_permission")


def _slug(name: str) -> str:
    base = re.sub(
        r"[^a-z0-9]+",
        "_",
        name.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss"),
    ).strip("_")
    return f"custom_{base or 'role'}"[:60]


def _custom_role(db: DB, role_id: UUID) -> Role:
    role = db.get(Role, role_id)
    if role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="not_found")
    if role.is_system:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="system_role_readonly")
    return role


@router.post("/org/roles", response_model=RoleOut, status_code=status.HTTP_201_CREATED)
def create_role(
    body: RoleCreateIn, db: DB, ctx: OrgContext = require(Perm.ROLES_MANAGE)
) -> RoleOut:
    _check_grantable(ctx, body.permissions)
    check_scopes_grantable(
        ctx, body.permissions, {"members": body.member_scope, "hr": body.hr_scope}
    )
    key = _slug(body.name)
    if db.scalar(select(Role).where(Role.key == key)):
        raise HTTPException(status.HTTP_409_CONFLICT, detail="role_exists")
    role = Role(
        org_id=ctx.org_id,
        key=key,
        name=body.name,
        is_system=False,
        member_scope=body.member_scope,
        hr_scope=body.hr_scope,
    )
    db.add(role)
    db.flush()
    db.add_all(
        RolePermission(org_id=ctx.org_id, role_id=role.id, permission_key=p)
        for p in sorted(set(body.permissions))
    )
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        entity="role",
        entity_id=role.id,
        action="create",
        diff=body.model_dump(),
    )
    return _role_out(db, role)


@router.patch("/org/roles/{role_id}", response_model=RoleOut)
def update_role(
    role_id: UUID, body: RoleUpdateIn, db: DB, ctx: OrgContext = require(Perm.ROLES_MANAGE)
) -> RoleOut:
    role = _custom_role(db, role_id)
    before = _role_out(db, role).model_dump(mode="json")
    if body.name is not None:
        role.name = body.name
    if body.member_scope is not None:
        role.member_scope = body.member_scope
    if body.hr_scope is not None:
        role.hr_scope = body.hr_scope
    if any(v is not None for v in (body.member_scope, body.hr_scope, body.permissions)):
        held = db.scalars(
            select(RolePermission.permission_key).where(RolePermission.role_id == role.id)
        ).all()
        perms = body.permissions if body.permissions is not None else held
        check_scopes_grantable(ctx, perms, role_scopes(role))
    if body.permissions is not None:
        _check_grantable(ctx, body.permissions)
        db.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
        db.add_all(
            RolePermission(org_id=ctx.org_id, role_id=role.id, permission_key=p)
            for p in sorted(set(body.permissions))
        )
    db.flush()
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        entity="role",
        entity_id=role.id,
        action="update",
        diff={"before": before, "after": body.model_dump(exclude_unset=True)},
    )
    return _role_out(db, role)


@router.delete("/org/roles/{role_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_role(role_id: UUID, db: DB, ctx: OrgContext = require(Perm.ROLES_MANAGE)) -> None:
    role = _custom_role(db, role_id)
    in_use = db.scalar(
        select(func.count()).select_from(OrgMembership).where(OrgMembership.role_id == role.id)
    ) or db.scalar(
        select(func.count())
        .select_from(Invitation)
        .where(
            Invitation.role_id == role.id,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
            Invitation.expires_at > func.now(),
        )
    )
    if in_use:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="role_in_use")
    db.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
    db.delete(role)
    db.flush()
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        entity="role",
        entity_id=role_id,
        action="delete",
        diff={"key": role.key},
    )
