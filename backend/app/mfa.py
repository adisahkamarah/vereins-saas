"""Second factor: TOTP verification, single-use backup codes and turning 2FA off."""

import re
from datetime import UTC, datetime

import pyotp
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.crypto import (
    BACKUP_CODE_COUNT,
    backup_code_digest,
    decrypt,
    new_backup_code,
)
from app.models import MfaBackupCode, User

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


def verify_totp(user: User, code: str) -> bool:
    if not user.totp_secret_enc or not TOTP_RE.match(code):
        return False
    return pyotp.TOTP(decrypt(user.totp_secret_enc)).verify(code, valid_window=1)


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
    if verify_totp(user, code):
        return "totp"
    if use_backup_code(db, user, code):
        return "backup"
    return None


def turn_off(db: Session, user: User) -> None:
    user.mfa_enabled = False
    user.totp_secret_enc = None
    db.execute(delete(MfaBackupCode).where(MfaBackupCode.user_id == user.id))
