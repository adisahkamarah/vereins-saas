"""Organisations, their users (logins) and roles."""

from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select

from app import audit
from app.db import set_tenant_context
from app.deps import DB, Ctx, CurrentUser, OrgContext, require
from app.models import (
    AuditEvent,
    Department,
    Organization,
    OrgMembership,
    Role,
    RolePermission,
    User,
)
from app.permissions import OWNER_ROLE, SYSTEM_ROLES, Perm
from app.schemas import (
    AuditEventOut,
    DashboardOut,
    MemberAddIn,
    MemberOut,
    MemberUpdateIn,
    MyOrgOut,
    OrgCreateIn,
    OrgOut,
    OrgSessionOut,
    OrgUpdateIn,
    RoleOut,
)

router = APIRouter(tags=["organizations"])


@router.post("/orgs", response_model=OrgOut, status_code=status.HTTP_201_CREATED)
def create_org(body: OrgCreateIn, db: DB, user: CurrentUser) -> Organization:
    org_id = uuid4()
    # The new id becomes the tenant context first, so the RLS insert check passes.
    set_tenant_context(db, user_id=user.id, org_id=org_id)
    org = Organization(
        id=org_id,
        name=body.name,
        legal_form=body.legal_form,
        is_nonprofit=body.is_nonprofit,
        enabled_modules=list(body.enabled_modules),
    )
    db.add(org)
    db.flush()

    owner_role_id = None
    for key, (name, perms) in SYSTEM_ROLES.items():
        role = Role(org_id=org_id, key=key, name=name, is_system=True)
        db.add(role)
        db.flush()
        db.add_all(
            RolePermission(org_id=org_id, role_id=role.id, permission_key=p.value)
            for p in sorted(perms)
        )
        if key == OWNER_ROLE:
            owner_role_id = role.id
    db.add(OrgMembership(org_id=org_id, user_id=user.id, role_id=owner_role_id))
    audit.record(
        db,
        org_id=org_id,
        actor_user_id=user.id,
        entity="organization",
        entity_id=org_id,
        action="create",
        diff=body.model_dump(),
    )
    db.flush()
    return org


@router.get("/orgs", response_model=list[MyOrgOut])
def my_orgs(db: DB, user: CurrentUser) -> list[MyOrgOut]:
    # Roles are tenant-protected, so they are read per organisation below.
    memberships = db.scalars(
        select(OrgMembership).where(
            OrgMembership.user_id == user.id, OrgMembership.status == "active"
        )
    ).all()
    result = []
    for m in memberships:
        set_tenant_context(db, user_id=user.id, org_id=m.org_id)
        org = db.get(Organization, m.org_id)
        role = db.get(Role, m.role_id)
        if org is None or role is None or org.archived_at is not None:
            continue
        result.append(
            MyOrgOut(org=OrgOut.model_validate(org), role_key=role.key, role_name=role.name)
        )
    set_tenant_context(db, user_id=user.id, org_id=None)
    return sorted(result, key=lambda r: r.org.name.lower())


@router.get("/org/me", response_model=OrgSessionOut)
def org_session(db: DB, ctx: Ctx) -> OrgSessionOut:
    org = db.get(Organization, ctx.org_id)
    role = db.get(Role, ctx.role_id)
    return OrgSessionOut(
        org=OrgOut.model_validate(org),
        role_key=role.key,
        role_name=role.name,
        permissions=sorted(ctx.permissions),
    )


@router.get("/org/dashboard", response_model=DashboardOut)
def dashboard(db: DB, ctx: Ctx) -> DashboardOut:
    def count(model, *where) -> int:
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0

    recent = None
    if ctx.has(Perm.AUDIT_READ):
        recent = [
            AuditEventOut.model_validate(e)
            for e in db.scalars(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(8))
        ]
    return DashboardOut(
        active_users=count(
            OrgMembership, OrgMembership.org_id == ctx.org_id, OrgMembership.status == "active"
        ),
        departments=count(Department, Department.archived_at.is_(None)),
        roles=count(Role),
        recent_activity=recent,
    )


@router.get("/org", response_model=OrgOut)
def get_org(db: DB, ctx: Ctx) -> Organization:
    return db.get(Organization, ctx.org_id)


@router.patch("/org", response_model=OrgOut)
def update_org(
    body: OrgUpdateIn, db: DB, ctx: OrgContext = require(Perm.ORG_MANAGE)
) -> Organization:
    org = db.get(Organization, ctx.org_id)
    changes = body.model_dump(exclude_unset=True)
    before = {k: getattr(org, k) for k in changes}
    for k, v in changes.items():
        setattr(org, k, list(v) if k == "enabled_modules" else v)
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        entity="organization",
        entity_id=org.id,
        action="update",
        diff={"before": before, "after": changes},
    )
    db.flush()
    return org


@router.get("/org/roles", response_model=list[RoleOut])
def list_roles(db: DB, ctx: OrgContext = require(Perm.ROLES_READ)) -> list[RoleOut]:
    roles = db.scalars(select(Role).order_by(Role.name)).all()
    perms = db.execute(select(RolePermission.role_id, RolePermission.permission_key)).all()
    by_role: dict[UUID, list[str]] = {}
    for role_id, key in perms:
        by_role.setdefault(role_id, []).append(key)
    return [
        RoleOut(
            id=r.id,
            key=r.key,
            name=r.name,
            is_system=r.is_system,
            permissions=sorted(by_role.get(r.id, [])),
        )
        for r in roles
    ]


def _role_by_key(db: DB, key: str) -> Role:
    role = db.scalar(select(Role).where(Role.key == key))
    if role is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="unknown_role")
    return role


def _member_rows(db: DB) -> list[MemberOut]:
    rows = db.execute(
        select(OrgMembership, User, Role)
        .join(User, User.id == OrgMembership.user_id)
        .join(Role, Role.id == OrgMembership.role_id)
        .where(OrgMembership.org_id == func.app_current_org())
        .order_by(User.name)
    ).all()
    return [
        MemberOut(
            membership_id=m.id,
            user_id=u.id,
            email=u.email,
            name=u.name,
            role_key=r.key,
            status=m.status,
        )
        for m, u, r in rows
    ]


@router.get("/org/users", response_model=list[MemberOut])
def list_users(db: DB, ctx: OrgContext = require(Perm.ROLES_READ)) -> list[MemberOut]:
    return _member_rows(db)


@router.post("/org/users", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
def add_user(body: MemberAddIn, db: DB, ctx: OrgContext = require(Perm.USERS_MANAGE)) -> MemberOut:
    # Phase 1: only existing accounts can be added. E-mail invitations follow in phase 2.
    target = db.scalar(select(User).where(User.email == body.email.lower()))
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="user_not_found")
    role = _role_by_key(db, body.role_key)
    exists = db.scalar(
        select(OrgMembership).where(
            OrgMembership.user_id == target.id, OrgMembership.org_id == ctx.org_id
        )
    )
    if exists:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="already_member")
    m = OrgMembership(org_id=ctx.org_id, user_id=target.id, role_id=role.id)
    db.add(m)
    db.flush()
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        entity="org_membership",
        entity_id=m.id,
        action="create",
        diff={"user_id": str(target.id), "role": role.key},
    )
    return MemberOut(
        membership_id=m.id,
        user_id=target.id,
        email=target.email,
        name=target.name,
        role_key=role.key,
        status=m.status,
    )


def _active_owner_count(db: DB, owner_role_id: UUID) -> int:
    return db.scalar(
        select(func.count())
        .select_from(OrgMembership)
        .where(OrgMembership.role_id == owner_role_id, OrgMembership.status == "active")
    )


@router.patch("/org/users/{membership_id}", response_model=MemberOut)
def update_user(
    membership_id: UUID,
    body: MemberUpdateIn,
    db: DB,
    ctx: OrgContext = require(Perm.USERS_MANAGE),
) -> MemberOut:
    m = db.scalar(
        select(OrgMembership).where(
            OrgMembership.id == membership_id, OrgMembership.org_id == ctx.org_id
        )
    )
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="not_found")
    owner = _role_by_key(db, OWNER_ROLE)
    before = {"role_id": str(m.role_id), "status": m.status}
    new_role = _role_by_key(db, body.role_key) if body.role_key else None
    loses_owner = (
        m.role_id == owner.id
        and m.status == "active"
        and ((new_role is not None and new_role.id != owner.id) or body.status == "suspended")
    )
    if loses_owner and _active_owner_count(db, owner.id) <= 1:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="last_owner")
    if new_role:
        m.role_id = new_role.id
    if body.status:
        m.status = body.status
    db.flush()
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        entity="org_membership",
        entity_id=m.id,
        action="update",
        diff={"before": before, "after": body.model_dump(exclude_unset=True)},
    )
    return next(r for r in _member_rows(db) if r.membership_id == m.id)
