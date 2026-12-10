"""Request dependencies: current user, organisation context and permission checks."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import Cookie, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.crypto import token_digest
from app.db import get_db, set_tenant_context
from app.models import AuthSession, OrgMembership, RolePermission, User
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

    def has(self, perm: Perm) -> bool:
        return perm.value in self.permissions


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
    perms = db.scalars(
        select(RolePermission.permission_key).where(RolePermission.role_id == membership.role_id)
    ).all()
    return OrgContext(
        user=user,
        org_id=x_org_id,
        membership_id=membership.id,
        role_id=membership.role_id,
        permissions=frozenset(perms),
    )


Ctx = Annotated[OrgContext, Depends(get_org_context)]


def require(perm: Perm):
    def checker(ctx: Ctx) -> OrgContext:
        if not ctx.has(perm):
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail=f"missing_permission:{perm}")
        return ctx

    return Depends(checker)
