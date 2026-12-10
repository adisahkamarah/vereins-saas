"""E-mail invitations: the only way to add a person to an organisation.

Adding accounts directly by e-mail was removed on purpose: it let an organisation attach
any registered person without consent and revealed whether an e-mail had an account.
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, status
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app import audit, mail, ratelimit
from app.config import get_settings
from app.crypto import new_session_token, token_digest
from app.db import set_tenant_context
from app.deps import DB, CurrentUser, OrgContext, require
from app.models import Invitation, Organization, OrgMembership, Role, RolePermission, User
from app.permissions import Perm
from app.schemas import (
    InvitationAcceptedOut,
    InvitationIn,
    InvitationOut,
    InvitationPreviewOut,
    TokenIn,
)

router = APIRouter(tags=["invitations"])

INVITATION_TTL = timedelta(days=7)


def _open(q):
    return q.where(
        Invitation.accepted_at.is_(None),
        Invitation.revoked_at.is_(None),
        Invitation.expires_at > func.now(),
    )


@router.get("/org/invitations", response_model=list[InvitationOut])
def list_invitations(db: DB, ctx: OrgContext = require(Perm.USERS_MANAGE)) -> list[InvitationOut]:
    rows = db.execute(
        _open(select(Invitation, Role.key).join(Role, Role.id == Invitation.role_id)).order_by(
            Invitation.created_at.desc()
        )
    ).all()
    return [
        InvitationOut(
            id=i.id, email=i.email, role_key=key, created_at=i.created_at, expires_at=i.expires_at
        )
        for i, key in rows
    ]


@router.post("/org/invitations", response_model=InvitationOut, status_code=status.HTTP_201_CREATED)
def create_invitation(
    body: InvitationIn,
    background: BackgroundTasks,
    db: DB,
    ctx: OrgContext = require(Perm.USERS_MANAGE),
) -> InvitationOut:
    role = db.scalar(select(Role).where(Role.key == body.role_key))
    if role is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="unknown_role")
    # Only someone holding every permission of a role may hand it out.
    role_perms = set(
        db.scalars(select(RolePermission.permission_key).where(RolePermission.role_id == role.id))
    )
    if not role_perms <= ctx.permissions:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="cannot_grant_unheld_permission")
    already = db.scalar(
        select(OrgMembership.id)
        .join(User, User.id == OrgMembership.user_id)
        .where(OrgMembership.org_id == ctx.org_id, User.email == body.email)
    )
    if already:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="already_member")

    token = new_session_token()
    inv = Invitation(
        org_id=ctx.org_id,
        email=body.email,
        role_id=role.id,
        token_digest=token_digest(token),
        invited_by=ctx.user.id,
        expires_at=datetime.now(UTC) + INVITATION_TTL,
    )
    db.add(inv)
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="invitation_pending") from None
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        entity="invitation",
        entity_id=inv.id,
        action="create",
        diff={"email": body.email, "role": role.key},
    )

    org = db.get(Organization, ctx.org_id)
    link = f"{get_settings().public_base_url}/invite#token={token}"
    background.add_task(
        mail.send, mail.invitation_mail(body.email, org.name, ctx.user.name, role.name, link)
    )
    return InvitationOut(
        id=inv.id,
        email=inv.email,
        role_key=role.key,
        created_at=inv.created_at,
        expires_at=inv.expires_at,
    )


@router.delete("/org/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_invitation(
    invitation_id: UUID, db: DB, ctx: OrgContext = require(Perm.USERS_MANAGE)
) -> None:
    inv = db.scalar(_open(select(Invitation).where(Invitation.id == invitation_id)))
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="not_found")
    inv.revoked_at = datetime.now(UTC)
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        entity="invitation",
        entity_id=inv.id,
        action="revoke",
        diff={"email": inv.email},
    )


def _lookup(db: DB, token: str):
    row = (
        db.execute(text("SELECT * FROM invitation_lookup(:d)"), {"d": token_digest(token)})
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="invalid_or_expired_token")
    return row


@router.post("/invitations/preview", response_model=InvitationPreviewOut)
def preview_invitation(body: TokenIn, request: Request, db: DB) -> InvitationPreviewOut:
    """Public: shows the invitee which organisation invited them. Token in the body, not
    the URL, so it does not end up in access logs."""
    ratelimit.check_and_hit("token_ip", ratelimit.client_ip(request))
    row = _lookup(db, body.token)
    return InvitationPreviewOut(
        org_name=row["org_name"],
        email=row["email"],
        role_name=row["role_name"],
        expires_at=row["expires_at"],
    )


@router.post("/invitations/accept", response_model=InvitationAcceptedOut)
def accept_invitation(
    body: TokenIn, request: Request, db: DB, user: CurrentUser
) -> InvitationAcceptedOut:
    ratelimit.check_and_hit("token_ip", ratelimit.client_ip(request))
    row = _lookup(db, body.token)
    if row["email"] != user.email:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="invitation_email_mismatch")
    org_id = row["org_id"]
    set_tenant_context(db, user_id=user.id, org_id=org_id)
    inv = db.get(Invitation, row["id"])
    existing = db.scalar(
        select(OrgMembership).where(
            OrgMembership.org_id == org_id, OrgMembership.user_id == user.id
        )
    )
    if existing is None:
        db.add(OrgMembership(org_id=org_id, user_id=user.id, role_id=inv.role_id))
    inv.accepted_at = datetime.now(UTC)
    inv.accepted_by = user.id
    audit.record(
        db,
        org_id=org_id,
        actor_user_id=user.id,
        entity="invitation",
        entity_id=inv.id,
        action="accept",
    )
    return InvitationAcceptedOut(org_id=org_id)
