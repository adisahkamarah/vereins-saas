"""Registration, login with optional TOTP 2FA, logout and the current user."""

from datetime import UTC, datetime, timedelta

import pyotp
from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app import audit
from app.config import get_settings
from app.crypto import (
    decrypt,
    encrypt,
    hash_password,
    new_session_token,
    token_digest,
    verify_password,
)
from app.deps import DB, SESSION_COOKIE, CurrentUser
from app.models import AuthSession, User
from app.schemas import LoginIn, MfaCodeIn, MfaSetupOut, RegisterIn, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])

# Used to keep login timing similar whether or not the e-mail exists.
_DUMMY_HASH = hash_password("dummy-password-for-timing")


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(body: RegisterIn, db: DB) -> User:
    user = User(email=body.email, name=body.name, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="email_taken") from None
    audit.record(
        db, org_id=None, actor_user_id=user.id, entity="user", entity_id=user.id, action="register"
    )
    return user


def _invalid() -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail="invalid_credentials")


@router.post("/login", response_model=UserOut)
def login(body: LoginIn, response: Response, db: DB) -> User:
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None:
        verify_password(_DUMMY_HASH, body.password)
        raise _invalid()
    if not verify_password(user.password_hash, body.password):
        raise _invalid()
    if user.mfa_enabled:
        if not body.totp_code:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="mfa_required")
        totp = pyotp.TOTP(decrypt(user.totp_secret_enc or ""))
        if not totp.verify(body.totp_code, valid_window=1):
            raise _invalid()

    settings = get_settings()
    token = new_session_token()
    db.add(
        AuthSession(
            user_id=user.id,
            token_digest=token_digest(token),
            expires_at=datetime.now(UTC) + timedelta(hours=settings.session_ttl_hours),
        )
    )
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )
    audit.record(
        db, org_id=None, actor_user_id=user.id, entity="user", entity_id=user.id, action="login"
    )
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, db: DB, user: CurrentUser) -> None:
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> User:
    return user


@router.post("/2fa/setup", response_model=MfaSetupOut)
def mfa_setup(db: DB, user: CurrentUser) -> MfaSetupOut:
    if user.mfa_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="mfa_already_enabled")
    secret = pyotp.random_base32()
    user.totp_secret_enc = encrypt(secret)
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name="Vereins-SaaS")
    return MfaSetupOut(secret=secret, otpauth_uri=uri)


@router.post("/2fa/enable", response_model=UserOut)
def mfa_enable(body: MfaCodeIn, db: DB, user: CurrentUser) -> User:
    if not user.totp_secret_enc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="mfa_setup_missing")
    if not pyotp.TOTP(decrypt(user.totp_secret_enc)).verify(body.code, valid_window=1):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="invalid_code")
    user.mfa_enabled = True
    audit.record(
        db,
        org_id=None,
        actor_user_id=user.id,
        entity="user",
        entity_id=user.id,
        action="mfa_enabled",
    )
    return user
