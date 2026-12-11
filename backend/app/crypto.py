"""Password hashing, session tokens and field-level encryption."""

import base64
import hashlib
import hmac
import secrets
import time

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


# --- Field-level encryption with key versions (decision D4) ---------------------------------
# Stored form: "v<version>$<Fernet token>". Values written before key versions existed have
# no prefix and belong to version 1 (the old single key). Rotation re-encrypts old values
# with the current version (app.key_rotation); a key can be removed from the configuration
# once the rotation report shows no value left on it.


class UnknownKeyVersion(Exception):
    """A stored value names a key version that is not configured."""


def _fernet_from(secret: str) -> Fernet:
    # Accept any configured string by deriving a proper 32-byte Fernet key from it.
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def data_keys() -> dict[int, str]:
    """Configured data keys by version."""
    settings = get_settings()
    if not settings.data_keys.strip():
        return {1: settings.encryption_key}
    keys: dict[int, str] = {}
    for part in settings.data_keys.split(","):
        version, sep, secret = part.strip().partition(":")
        if not sep or not version.isdigit() or int(version) < 1 or not secret:
            raise ValueError("APP_DATA_KEYS must look like '1:<secret>,2:<secret>'")
        if int(version) in keys:
            raise ValueError(f"APP_DATA_KEYS lists version {version} twice")
        keys[int(version)] = secret
    return keys


def current_key_version() -> int:
    keys = data_keys()
    current = get_settings().data_key_current
    if current is None:
        return max(keys)
    if current not in keys:
        raise ValueError(f"APP_DATA_KEY_CURRENT={current} is not in APP_DATA_KEYS")
    return current


def key_version_of(stored: str) -> int:
    head, sep, _ = stored.partition("$")
    if sep and head.startswith("v") and head[1:].isdigit():
        return int(head[1:])
    return 1  # written before key versions existed


def encrypt(value: str) -> str:
    version = current_key_version()
    token = _fernet_from(data_keys()[version]).encrypt(value.encode()).decode()
    return f"v{version}${token}"


def decrypt(stored: str) -> str:
    version = key_version_of(stored)
    secret = data_keys().get(version)
    if secret is None:
        raise UnknownKeyVersion(f"data key version {version} is not configured")
    token = stored.split("$", 1)[1] if "$" in stored else stored
    return _fernet_from(secret).decrypt(token.encode()).decode()


def needs_rotation(stored: str) -> bool:
    return key_version_of(stored) != current_key_version()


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


# Known-device marker (cookie vs_device): proves that this browser signed in to this account
# before. It grants no access by itself; it only lets the owner's browser keep its own
# lockout counter instead of the account-wide one (ratelimit.LIMITS, auth.login).
# Signed payload: user, the user's device epoch and the issue time. Checked on the server:
# - expiry: older than DEVICE_MAX_AGE is ignored, whatever the browser keeps;
# - revocation: raising users.device_epoch (password reset, 2FA off or reset) voids every
#   marker issued before.
DEVICE_MAX_AGE_SECONDS = 90 * 24 * 3600


def _device_sig(user_id: object, epoch: int, issued: int, nonce: str) -> str:
    msg = f"{user_id}.{epoch}.{issued}.{nonce}".encode()
    return hmac.new(_derived_key("device"), msg, hashlib.sha256).hexdigest()


def new_device_token(user_id: object, epoch: int, issued: int | None = None) -> str:
    issued = int(time.time()) if issued is None else issued
    nonce = secrets.token_urlsafe(16)
    return f"{epoch}.{issued}.{nonce}.{_device_sig(user_id, epoch, issued, nonce)}"


def device_token_valid(
    token: str | None, user_id: object, epoch: int, now: float | None = None
) -> bool:
    parts = (token or "").split(".")
    if len(parts) != 4 or not parts[0].isdigit() or not parts[1].isdigit():
        return False
    tok_epoch, issued, nonce, sig = int(parts[0]), int(parts[1]), parts[2], parts[3]
    if not hmac.compare_digest(sig, _device_sig(user_id, tok_epoch, issued, nonce)):
        return False
    age = (time.time() if now is None else now) - issued
    return tok_epoch == epoch and 0 <= age < DEVICE_MAX_AGE_SECONDS


def device_token_id(token: str) -> str:
    """Stable per-browser key for the lockout counter (the random part, not the signature)."""
    return token.split(".")[2]
