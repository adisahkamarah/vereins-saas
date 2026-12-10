"""Second factor: TOTP verification, single-use backup codes and turning 2FA off."""

import hmac
import re
import time
from datetime import UTC, datetime

import pyotp
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from app.crypto import (
    BACKUP_CODE_COUNT,
    backup_code_digest,
    decrypt,
    new_backup_code,
)
from app.models import MfaBackupCode, SupportOperator, User

TOTP_RE = re.compile(r"^\d{6}$")
# Below this many unused codes the user is warned (account page, /auth/me).
LOW_BACKUP_CODES = 3


def issue_backup_codes(db: Session, user: User) -> list[str]:
    """Replace all of the user's backup codes with a fresh set and return them once."""
    db.execute(delete(MfaBackupCode).where(MfaBackupCode.user_id == user.id))
    codes = [new_backup_code() for _ in range(BACKUP_CODE_COUNT)]
    db.add_all(
        MfaBackupCode(user_id=user.id, code_digest=backup_code_digest(user.id, c)) for c in codes
    )
    db.flush()
    return codes


def remaining_backup_codes(db: Session, user_id: object) -> int:
    return db.scalar(
        select(func.count())
        .select_from(MfaBackupCode)
        .where(MfaBackupCode.user_id == user_id, MfaBackupCode.used_at.is_(None))
    )


TOTP_STEP_SECONDS = 30
# Clock drift tolerated: the previous, current and next 30-second step are accepted.
TOTP_DRIFT_STEPS = 1


def matching_step(secret: str, code: str, now: float | None = None) -> int | None:
    """The time step whose code equals `code`, within the tolerated drift, else None."""
    if not TOTP_RE.match(code):
        return None
    totp = pyotp.TOTP(secret)
    current = int((time.time() if now is None else now) // TOTP_STEP_SECONDS)
    for step in range(current - TOTP_DRIFT_STEPS, current + TOTP_DRIFT_STEPS + 1):
        if hmac.compare_digest(totp.at(step * TOTP_STEP_SECONDS), code):
            return step
    return None


def claim_totp_step(db: Session, model: type[User] | type[SupportOperator], row_id, step) -> bool:
    """Record `step` as used, only if it is newer than the last accepted one.

    RFC 6238 section 5.2: a code must not be accepted a second time. One conditional
    UPDATE: of two requests with the same code, the second waits for the first's row lock,
    re-checks the condition and matches nothing. Older steps are refused as well, so a code
    observed earlier cannot be used after a newer one.
    """
    claimed = db.execute(
        update(model)
        .where(
            model.id == row_id,
            or_(model.totp_last_step.is_(None), model.totp_last_step < step),
        )
        .values(totp_last_step=step)
        .returning(model.id)
        .execution_options(synchronize_session=False)
    ).first()
    return claimed is not None


def verify_totp(db: Session, user: User, code: str) -> bool:
    """Valid authenticator code that has not been used before. Uses it up."""
    if not user.totp_secret_enc:
        return False
    step = matching_step(decrypt(user.totp_secret_enc), code)
    return step is not None and claim_totp_step(db, User, user.id, step)


def use_backup_code(db: Session, user: User, code: str) -> bool:
    """Consume a backup code. A single UPDATE, so a code can never be used twice."""
    if TOTP_RE.match(code):
        return False
    used = db.execute(
        update(MfaBackupCode)
        .where(
            MfaBackupCode.user_id == user.id,
            MfaBackupCode.code_digest == backup_code_digest(user.id, code),
            MfaBackupCode.used_at.is_(None),
        )
        .values(used_at=datetime.now(UTC))
        .returning(MfaBackupCode.id)
    ).first()
    return used is not None


def verify_second_factor(db: Session, user: User, code: str) -> str | None:
    """'totp' or 'backup' when the code is valid (a backup code is then used up), else None."""
    code = code.strip()
    if verify_totp(db, user, code):
        return "totp"
    if use_backup_code(db, user, code):
        return "backup"
    return None


def revoke_known_devices(db: Session, user_id) -> None:
    """Every known-device marker of the user stops counting (crypto.device_token_valid)."""
    db.execute(
        update(User)
        .where(User.id == user_id)
        .values(device_epoch=User.device_epoch + 1)
        .execution_options(synchronize_session=False)
    )


def turn_off(db: Session, user: User) -> None:
    """Switch 2FA off: secret, used-step record and backup codes go, known devices too."""
    user.mfa_enabled = False
    user.totp_secret_enc = None
    user.totp_last_step = None
    db.execute(delete(MfaBackupCode).where(MfaBackupCode.user_id == user.id))
    revoke_known_devices(db, user.id)
