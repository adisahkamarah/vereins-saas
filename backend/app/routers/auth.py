"""Registration, login with optional 2FA (TOTP or backup code), logout and the current user."""

import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated

import pyotp
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Cookie,
    HTTPException,
    Request,
    Response,
    status,
)
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app import audit, mail, mfa, ratelimit
from app.config import get_settings
from app.crypto import (
    DEVICE_MAX_AGE_SECONDS,
    device_token_id,
    device_token_valid,
    encrypt,
    hash_password,
    new_device_token,
    new_session_token,
    token_digest,
    verify_password,
)
from app.deps import DB, SESSION_COOKIE, CurrentUser
from app.models import AuthSession, PasswordResetToken, User
from app.schemas import (
    BackupCodesOut,
    LoginIn,
    MfaCodeIn,
    MfaConfirmIn,
    MfaEnabledOut,
    MfaSetupOut,
    PasswordResetConfirmIn,
    PasswordResetRequestIn,
    RegisterIn,
    UserOut,
)

router = APIRouter(prefix="/auth", tags=["auth"])
log = logging.getLogger("vereins.auth")

# Used to keep login timing similar whether or not the e-mail exists.
_DUMMY_HASH = hash_password("dummy-password-for-timing")


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(body: RegisterIn, request: Request, db: DB) -> User:
    ratelimit.check_and_hit("register_ip", ratelimit.client_ip(request))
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


DEVICE_COOKIE = "vs_device"
DEVICE_TTL = timedelta(seconds=DEVICE_MAX_AGE_SECONDS)


@router.post("/login", response_model=UserOut)
def login(
    body: LoginIn,
    request: Request,
    response: Response,
    background: BackgroundTasks,
    db: DB,
    vs_device: Annotated[str | None, Cookie()] = None,
) -> User:
    email = body.email.lower()
    ip = ratelimit.client_ip(request)
    user = db.scalar(select(User).where(User.email == email))

    # Lockout keys (see ratelimit.LIMITS). A browser that signed in to this account before
    # is counted on its own, so failures from strangers cannot lock the owner out of it.
    known_device = user is not None and device_token_valid(vs_device, user.id, user.device_epoch)
    if known_device:
        pair_scope, pair_key = "login_device", f"{email}|{device_token_id(vs_device)}"
    else:
        pair_scope, pair_key = "login_pair", f"{email}|{ip}"

    # Checked BEFORE the password: once locked, even the right password is refused.
    ratelimit.check(pair_scope, pair_key)
    if not known_device:
        ratelimit.check("login_email", email)
    ratelimit.check("login_ip", ip)

    def fail(detail: str = "invalid_credentials") -> HTTPException:
        ratelimit.hit(pair_scope, pair_key)
        ratelimit.hit("login_ip", ip)
        if not known_device:
            ratelimit.hit("login_email", email)
            # Tell the owner once, when the account-wide guard starts blocking new devices.
            limit = ratelimit.limit_of("login_email")
            if user is not None and ratelimit.count("login_email", email) == limit:
                # Sent right away: background tasks do not run for an error response.
                # Happens at most once per window, so the delay cannot be used to probe.
                try:
                    mail.send(mail.login_failures_mail(user.email))
                except Exception:
                    log.exception("could not send the failed-logins notice")
        return HTTPException(status.HTTP_401_UNAUTHORIZED, detail=detail)

    if user is None:
        verify_password(_DUMMY_HASH, body.password)
        raise fail()
    if not verify_password(user.password_hash, body.password):
        raise fail()
    if user.mfa_enabled:
        if not body.totp_code:
            # Correct password, second factor still missing: not counted as a failure.
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="mfa_required")
        method = mfa.verify_second_factor(db, user, body.totp_code)
        if method is None:
            raise fail()
        if method == "backup":
            remaining = mfa.remaining_backup_codes(db, user.id)
            audit.record(
                db,
                org_id=None,
                actor_user_id=user.id,
                entity="user",
                entity_id=user.id,
                action="mfa_backup_code_used",
                diff={"remaining": remaining},
            )
            background.add_task(mail.send, mail.backup_code_used_mail(user.email, remaining))
    ratelimit.clear(pair_scope, pair_key)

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
    if not known_device:
        response.set_cookie(
            DEVICE_COOKIE,
            new_device_token(user.id, user.device_epoch),
            httponly=True,
            secure=settings.cookie_secure,
            samesite="strict",
            max_age=int(DEVICE_TTL.total_seconds()),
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
def me(db: DB, user: CurrentUser) -> UserOut:
    out = UserOut.model_validate(user)
    if user.mfa_enabled:
        out.backup_codes_remaining = mfa.remaining_backup_codes(db, user.id)
    return out


@router.post("/2fa/setup", response_model=MfaSetupOut)
def mfa_setup(db: DB, user: CurrentUser) -> MfaSetupOut:
    if user.mfa_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="mfa_already_enabled")
    secret = pyotp.random_base32()
    user.totp_secret_enc = encrypt(secret)
    user.totp_last_step = None  # a new secret starts a new sequence of steps
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name="Vereins-SaaS")
    return MfaSetupOut(secret=secret, otpauth_uri=uri)


@router.post("/2fa/enable", response_model=MfaEnabledOut)
def mfa_enable(body: MfaCodeIn, db: DB, user: CurrentUser) -> MfaEnabledOut:
    if user.mfa_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="mfa_already_enabled")
    if not user.totp_secret_enc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="mfa_setup_missing")
    ratelimit.check_and_hit("mfa_user", str(user.id))
    if not mfa.verify_totp(db, user, body.code):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="invalid_code")
    user.mfa_enabled = True
    codes = mfa.issue_backup_codes(db, user)
    audit.record(
        db,
        org_id=None,
        actor_user_id=user.id,
        entity="user",
        entity_id=user.id,
        action="mfa_enabled",
    )
    return MfaEnabledOut(
        **UserOut.model_validate(user).model_dump(exclude={"backup_codes_remaining"}),
        backup_codes_remaining=len(codes),
        backup_codes=codes,
    )


def _confirm_second_factor_change(db: DB, user: User, body: MfaConfirmIn) -> None:
    """Password plus a current authenticator or backup code, rate limited per user."""
    if not user.mfa_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="mfa_not_enabled")
    ratelimit.check_and_hit("mfa_user", str(user.id))
    if not verify_password(user.password_hash, body.password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="invalid_credentials")
    if mfa.verify_second_factor(db, user, body.code) is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="invalid_code")


@router.post("/2fa/backup-codes", response_model=BackupCodesOut)
def mfa_new_backup_codes(body: MfaConfirmIn, db: DB, user: CurrentUser) -> BackupCodesOut:
    """New set of backup codes; every older code stops working."""
    _confirm_second_factor_change(db, user, body)
    codes = mfa.issue_backup_codes(db, user)
    audit.record(
        db,
        org_id=None,
        actor_user_id=user.id,
        entity="user",
        entity_id=user.id,
        action="mfa_backup_codes_regenerated",
    )
    return BackupCodesOut(backup_codes=codes)


@router.post("/2fa/disable", response_model=UserOut)
def mfa_disable(body: MfaConfirmIn, background: BackgroundTasks, db: DB, user: CurrentUser) -> User:
    _confirm_second_factor_change(db, user, body)
    mfa.turn_off(db, user)
    audit.record(
        db,
        org_id=None,
        actor_user_id=user.id,
        entity="user",
        entity_id=user.id,
        action="mfa_disabled",
    )
    background.add_task(mail.send, mail.mfa_disabled_mail(user.email))
    return user


RESET_TTL = timedelta(hours=1)


@router.post("/password-reset/request", status_code=status.HTTP_202_ACCEPTED)
def request_password_reset(
    body: PasswordResetRequestIn, request: Request, background: BackgroundTasks, db: DB
) -> dict[str, str]:
    """Always answers 202, whether or not the e-mail has an account (no enumeration)."""
    email = body.email.lower()
    ratelimit.check_and_hit("reset_ip", ratelimit.client_ip(request))
    try:
        ratelimit.check_and_hit("reset_email", email)
    except HTTPException:
        return {"status": "accepted"}  # silently drop: no signal to the requester
    user = db.scalar(select(User).where(User.email == email))
    if user is not None:
        token = new_session_token()
        db.add(
            PasswordResetToken(
                user_id=user.id,
                token_digest=token_digest(token),
                expires_at=datetime.now(UTC) + RESET_TTL,
            )
        )
        audit.record(
            db,
            org_id=None,
            actor_user_id=user.id,
            entity="user",
            entity_id=user.id,
            action="password_reset_requested",
        )
        link = f"{get_settings().public_base_url}/reset-password#token={token}"
        background.add_task(mail.send, mail.reset_mail(user.email, link))
    return {"status": "accepted"}


@router.post("/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT)
def confirm_password_reset(body: PasswordResetConfirmIn, request: Request, db: DB) -> None:
    ratelimit.check_and_hit("token_ip", ratelimit.client_ip(request))
    now = datetime.now(UTC)
    prt = db.scalar(
        select(PasswordResetToken).where(
            PasswordResetToken.token_digest == token_digest(body.token),
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.expires_at > now,
        )
    )
    if prt is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="invalid_or_expired_token")
    user = db.get(User, prt.user_id)
    user.password_hash = hash_password(body.password)
    # Every outstanding reset link and every session of this user stops working.
    db.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None))
        .values(used_at=now)
    )
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    # Known-device markers stop counting too: the password may have been known to others.
    mfa.revoke_known_devices(db, user.id)
    audit.record(
        db,
        org_id=None,
        actor_user_id=user.id,
        entity="user",
        entity_id=user.id,
        action="password_reset_completed",
    )
    # The account-wide guard is lifted: the person proved control of the mailbox.
    ratelimit.clear("login_email", user.email)
