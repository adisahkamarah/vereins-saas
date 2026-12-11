"""Organisations, their users (logins) and roles."""

from typing import get_args
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import delete, func, select

from app import audit
from app.db import set_tenant_context
from app.deps import DB, Ctx, CurrentUser, OrgContext, require
from app.grants import check_role_grantable, check_scope_grantable
from app.legal_forms import modules_for, profile
from app.models import (
    AuditEvent,
    Department,
    Organization,
    OrgMembership,
    Role,
    RolePermission,
    User,
    UserDepartment,
)
from app.permissions import (
    OWNER_ROLE,
    SYSTEM_ROLE_HR_SCOPE,
    SYSTEM_ROLE_MEMBER_SCOPE,
    SYSTEM_ROLES,
    Perm,
)
from app.schemas import (
    AuditEventOut,
    DashboardOut,
    LegalFormOut,
    MyOrgOut,
    OrgCreateIn,
    OrgOut,
    OrgSessionOut,
    OrgUpdateIn,
    OrgUserOut,
    OrgUserUpdateIn,
    RoleOut,
    UserDepartmentsIn,
)
from app.scope import scope_departments

router = APIRouter(tags=["organizations"])


@router.post("/orgs", response_model=OrgOut, status_code=status.HTTP_201_CREATED)
def create_org(body: OrgCreateIn, db: DB, user: CurrentUser) -> Organization:
    org_id = uuid4()
    # The new id becomes the tenant context first, so the RLS insert check passes.
    set_tenant_context(db, user_id=user.id, org_id=org_id)
    form = profile(body.legal_form)
    has_members = body.has_members if body.has_members is not None else form.suggest_has_members
    employs_people = bool(body.employs_people)  # never switched on by legal form alone
    modules = (
        sorted(set(body.enabled_modules))
        if body.enabled_modules is not None
        else modules_for(has_members, employs_people)
    )
    org = Organization(
        id=org_id,
        name=body.name,
        legal_form=body.legal_form,
        is_nonprofit=body.is_nonprofit,
        enabled_modules=modules,
        has_members=body.has_members,
        employs_people=body.employs_people,
    )
    db.add(org)
    db.flush()

    owner_role_id = None
    for key, (_default_name, perms) in SYSTEM_ROLES.items():
        role = Role(
            org_id=org_id,
            key=key,
            name=form.role_names[key],  # labels follow the legal form
            is_system=True,
            member_scope=SYSTEM_ROLE_MEMBER_SCOPE.get(key, "all"),
            hr_scope=SYSTEM_ROLE_HR_SCOPE.get(key, "all"),
        )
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


@router.get("/legal-forms", response_model=list[LegalFormOut])
def legal_forms(user: CurrentUser) -> list[LegalFormOut]:
    """Role and department labels and suggested setup answers per legal form."""
    forms = get_args(OrgCreateIn.model_fields["legal_form"].annotation)
    return [LegalFormOut(**vars(profile(f))) for f in forms]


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
        mfa_pending_permissions=sorted(ctx.mfa_pending),
        member_scope=ctx.member_scope,
        hr_scope=ctx.hr_scope,
        scope_department_ids=(
            None if (scope := scope_departments(db, ctx)) is None else sorted(scope, key=str)
        ),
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
    # A changed setup answer switches its module, unless a module list is sent as well.
    if "enabled_modules" not in changes:
        answers = {"has_members": "members", "employs_people": "hr"}
        if any(changes.get(k) is not None for k in answers):
            modules = set(org.enabled_modules)
            for answer, module in answers.items():
                if changes.get(answer) is True:
                    modules.add(module)
                elif changes.get(answer) is False:
                    modules.discard(module)
            changes["enabled_modules"] = sorted(modules)
    before = {k: getattr(org, k) for k in changes}
    for k, v in changes.items():
        setattr(org, k, sorted(set(v)) if k == "enabled_modules" else v)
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
            member_scope=r.member_scope,
            hr_scope=r.hr_scope,
        )
        for r in roles
    ]


def _role_by_key(db: DB, key: str) -> Role:
    role = db.scalar(select(Role).where(Role.key == key))
    if role is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="unknown_role")
    return role


def _user_rows(db: DB) -> list[OrgUserOut]:
    rows = db.execute(
        select(OrgMembership, User, Role)
        .join(User, User.id == OrgMembership.user_id)
        .join(Role, Role.id == OrgMembership.role_id)
        .where(OrgMembership.org_id == func.app_current_org())
        .order_by(User.name)
    ).all()
    deps: dict[UUID, list[UUID]] = {}
    for mid, did in db.execute(
        select(UserDepartment.org_membership_id, UserDepartment.department_id)
    ):
        deps.setdefault(mid, []).append(did)
    return [
        OrgUserOut(
            membership_id=m.id,
            user_id=u.id,
            email=u.email,
            name=u.name,
            role_key=r.key,
            status=m.status,
            department_ids=sorted(deps.get(m.id, []), key=str),
        )
        for m, u, r in rows
    ]


@router.get("/org/users", response_model=list[OrgUserOut])
def list_users(db: DB, ctx: OrgContext = require(Perm.ROLES_READ)) -> list[OrgUserOut]:
    return _user_rows(db)


def _active_owner_count(db: DB, owner_role_id: UUID) -> int:
    return db.scalar(
        select(func.count())
        .select_from(OrgMembership)
        .where(OrgMembership.role_id == owner_role_id, OrgMembership.status == "active")
    )


@router.patch("/org/users/{membership_id}", response_model=OrgUserOut)
def update_user(
    membership_id: UUID,
    body: OrgUserUpdateIn,
    db: DB,
    ctx: OrgContext = require(Perm.USERS_MANAGE),
) -> OrgUserOut:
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
        check_role_grantable(db, ctx, new_role)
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
    return next(r for r in _user_rows(db) if r.membership_id == m.id)


@router.put("/org/users/{membership_id}/departments", response_model=OrgUserOut)
def set_user_departments(
    membership_id: UUID,
    body: UserDepartmentsIn,
    db: DB,
    ctx: OrgContext = require(Perm.USERS_MANAGE),
) -> OrgUserOut:
    """Departments a user is responsible for (limits roles scoped to own departments)."""
    # Someone limited to their own departments (in any module) could otherwise widen
    # anyone's access, including their own.
    check_scope_grantable(ctx, "all", "members")
    check_scope_grantable(ctx, "all", "hr")
    m = db.scalar(
        select(OrgMembership).where(
            OrgMembership.id == membership_id, OrgMembership.org_id == ctx.org_id
        )
    )
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="not_found")
    wanted = set(body.department_ids)
    found = set(db.scalars(select(Department.id).where(Department.id.in_(wanted))))
    if found != wanted:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="unknown_department")
    before = set(
        db.scalars(
            select(UserDepartment.department_id).where(UserDepartment.org_membership_id == m.id)
        )
    )
    if wanted != before:
        db.execute(delete(UserDepartment).where(UserDepartment.org_membership_id == m.id))
        db.add_all(
            UserDepartment(org_id=ctx.org_id, org_membership_id=m.id, department_id=d)
            for d in wanted
        )
        db.flush()
        audit.record(
            db,
            org_id=ctx.org_id,
            actor_user_id=ctx.user.id,
            entity="org_membership",
            entity_id=m.id,
            action="departments",
            diff={"before": sorted(map(str, before)), "after": sorted(map(str, wanted))},
        )
    return next(r for r in _user_rows(db) if r.membership_id == m.id)
