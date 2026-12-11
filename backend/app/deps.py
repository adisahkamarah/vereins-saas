"""Request dependencies: current user, organisation context and permission checks."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import Cookie, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import permissions
from app.crypto import token_digest
from app.db import get_db, set_tenant_context
from app.models import AuthSession, Organization, OrgMembership, Role, RolePermission, User
from app.permissions import Perm

SESSION_COOKIE = "vs_session"

# scope="function": commit happens BEFORE the response is sent, so a failed commit
# can never be reported to the client as success.
DB = Annotated[Session, Depends(get_db, scope="function")]


def _unauthorized() -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail="not_authenticated")


def get_current_user(db: DB, vs_session: Annotated[str | None, Cookie()] = None) -> User:
    if not vs_session:
        raise _unauthorized()
    session = db.scalar(
        select(AuthSession).where(AuthSession.token_digest == token_digest(vs_session))
    )
    if session is None or session.revoked_at is not None:
        raise _unauthorized()
    if session.expires_at <= datetime.now(UTC):
        raise _unauthorized()
    user = db.get(User, session.user_id)
    if user is None:
        raise _unauthorized()
    set_tenant_context(db, user_id=user.id, org_id=None)
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


@dataclass(frozen=True)
class OrgContext:
    user: User
    org_id: UUID
    membership_id: UUID
    role_id: UUID
    permissions: frozenset[str]
    modules: frozenset[str]
    member_scope: str = "all"
    hr_scope: str = "all"

    # Held through the role but inactive until the user switches 2FA on.
    mfa_pending: frozenset[str] = frozenset()

    def has(self, perm: Perm) -> bool:
        return perm.value in self.permissions

    def needs_mfa_for(self, perm: Perm) -> bool:
        return perm.value in self.mfa_pending

    def grantable(self) -> frozenset[str]:
        """What this user may hand out to roles and people.

        Permissions their role holds, including 2FA-only ones they cannot use themselves
        yet: granting gives the granter no access, and the receiver needs 2FA to use them.
        Plus, for org.manage holders, the explicitly granted ones (hr.health).
        """
        held = self.permissions | self.mfa_pending
        if Perm.ORG_MANAGE.value in self.permissions:
            held |= {p.value for p in permissions.EXPLICIT_GRANT}
        return held

    def module_enabled(self, module: str) -> bool:
        return module in self.modules

    def scope_for(self, module: str) -> str:
        """Department scope of this user's role for a module (decision D5)."""
        return {"members": self.member_scope, "hr": self.hr_scope}[module]


def get_org_context(db: DB, user: CurrentUser, x_org_id: Annotated[UUID, Header()]) -> OrgContext:
    set_tenant_context(db, user_id=user.id, org_id=x_org_id)
    membership = db.scalar(
        select(OrgMembership).where(
            OrgMembership.org_id == x_org_id,
            OrgMembership.user_id == user.id,
            OrgMembership.status == "active",
        )
    )
    if membership is None:
        # Same answer for "org does not exist" and "not a member": no information leak.
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="no_access_to_organization")
    held = frozenset(
        db.scalars(
            select(RolePermission.permission_key).where(
                RolePermission.role_id == membership.role_id
            )
        ).all()
    )
    # Central rule (decision D6): a 2FA-only permission is inactive without 2FA, everywhere
    # (endpoint checks, ctx.has, what a user may grant, what the UI is told).
    pending = (
        frozenset() if user.mfa_enabled else held & {p.value for p in permissions.MFA_REQUIRED}
    )
    modules = db.scalar(select(Organization.enabled_modules).where(Organization.id == x_org_id))
    scopes = db.execute(
        select(Role.member_scope, Role.hr_scope).where(Role.id == membership.role_id)
    ).one()
    return OrgContext(
        user=user,
        org_id=x_org_id,
        membership_id=membership.id,
        role_id=membership.role_id,
        permissions=held - pending,
        mfa_pending=pending,
        modules=frozenset(modules or ()),
        member_scope=scopes.member_scope,
        hr_scope=scopes.hr_scope,
    )


Ctx = Annotated[OrgContext, Depends(get_org_context)]


def _check_module(ctx: OrgContext, module: str | None) -> None:
    if module is not None and not ctx.module_enabled(module):
        # Checked before permissions: a switched-off module is off for every role.
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=f"module_disabled:{module}")


def require(perm: Perm, *, module: str | None = None):
    """Permission check, optionally also requiring an enabled module.

    Every endpoint of a switchable module must pass `module=`, so that switching the
    module off blocks it in the backend and not only in the navigation.
    """

    def checker(ctx: Ctx) -> OrgContext:
        _check_module(ctx, module)
        if ctx.needs_mfa_for(perm):
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail=f"mfa_required_for:{perm}")
        if not ctx.has(perm):
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail=f"missing_permission:{perm}")
        return ctx

    return Depends(checker)


def require_module(module: str):
    """Module check alone, for module endpoints that need no further permission."""

    def checker(ctx: Ctx) -> OrgContext:
        _check_module(ctx, module)
        return ctx

    return Depends(checker)
