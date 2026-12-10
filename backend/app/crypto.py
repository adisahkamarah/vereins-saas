"""Password hashing, session tokens and field-level encryption."""

import base64
import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet

from app.config import get_settings

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def token_digest(token: str) -> str:
    """Only the SHA-256 digest of a session token is stored in the database."""
    return hashlib.sha256(token.encode()).hexdigest()


def _fernet() -> Fernet:
    raw = get_settings().encryption_key.encode()
    # Accept any configured string by deriving a proper 32-byte Fernet key from it.
    key = base64.urlsafe_b64encode(hashlib.sha256(raw).digest())
    return Fernet(key)


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _fernet().decrypt(value.encode()).decode()


def _derived_key(purpose: str) -> bytes:
    """A separate key per purpose, derived from the configured secret."""
    return hashlib.sha256(f"{purpose}:{get_settings().encryption_key}".encode()).digest()


# 2FA backup codes: 10 random characters from an alphabet without look-alikes (no 0/o,
# 1/l/i), about 50 bits each. Stored only as a keyed digest bound to the user, so a copy of
# the database alone is not enough to test guesses offline.
BACKUP_CODE_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
BACKUP_CODE_COUNT = 10


def new_backup_code() -> str:
    raw = "".join(secrets.choice(BACKUP_CODE_ALPHABET) for _ in range(10))
    return f"{raw[:5]}-{raw[5:]}"


def normalize_backup_code(code: str) -> str:
    return "".join(ch for ch in code.lower() if ch.isalnum())


def backup_code_digest(user_id: object, code: str) -> str:
    msg = f"{user_id}:{normalize_backup_code(code)}".encode()
    return hmac.new(_derived_key("mfa-backup-code"), msg, hashlib.sha256).hexdigest()


# Known-device cookie: proves that this browser has signed in to this account before. It
# grants no access by itself; it only lets the owner's own browser bypass the per-account
# limit that protects against distributed guessing (see ratelimit / auth.login).
def new_device_token(user_id: object) -> str:
    nonce = secrets.token_urlsafe(16)
    sig = hmac.new(_derived_key("device"), f"{user_id}.{nonce}".encode(), hashlib.sha256)
    return f"{nonce}.{sig.hexdigest()}"


def device_token_valid(token: str | None, user_id: object) -> bool:
    if not token or token.count(".") != 1:
        return False
    nonce, sig = token.split(".")
    expected = hmac.new(_derived_key("device"), f"{user_id}.{nonce}".encode(), hashlib.sha256)
    return hmac.compare_digest(sig, expected.hexdigest())
