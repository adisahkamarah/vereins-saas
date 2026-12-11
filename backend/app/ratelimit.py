"""Rate limiting for authentication endpoints, stored in Postgres.

Attempts are written on a separate autocommit connection, so a failed login is counted
even though the request's own transaction is rolled back. Keys are hashed.
"""

import hashlib
from datetime import timedelta

from fastapi import HTTPException, Request, status
from sqlalchemy import text

from app.config import get_settings
from app.db import get_engine

MINUTE = timedelta(minutes=1)

# scope -> (max attempts, window)
#
# Login (see auth.login): failed attempts lock the pair (e-mail, IP), or (e-mail, known
# device) for a browser that has signed in to the account before, so a stranger cannot lock
# the owner out from elsewhere. "login_email" is the slower brute-force guard across all
# IPs; it only applies to browsers that are not a known device of the account.
LIMITS: dict[str, tuple[int, timedelta]] = {
    "login_pair": (5, 15 * MINUTE),
    "login_device": (5, 15 * MINUTE),
    "login_email": (20, 60 * MINUTE),
    "login_ip": (30, 15 * MINUTE),
    "register_ip": (10, 60 * MINUTE),
    "reset_email": (3, 60 * MINUTE),
    "reset_ip": (10, 60 * MINUTE),
    "token_ip": (30, 15 * MINUTE),
    "mfa_user": (5, 15 * MINUTE),
    "csp_ip": (60, 15 * MINUTE),
}


def _digest(key: str) -> str:
    return hashlib.sha256(key.strip().lower().encode()).hexdigest()


def client_ip(request: Request) -> str:
    if get_settings().trust_proxy_headers:
        fwd = request.headers.get("x-forwarded-for")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _limit(scope: str) -> tuple[int, timedelta]:
    limit, window = LIMITS[scope]
    if scope == "register_ip":
        limit = get_settings().register_ip_limit
    return limit, window


def limit_of(scope: str) -> int:
    return _limit(scope)[0]


def count(scope: str, key: str) -> int:
    return _count(scope, key)


def _count(scope: str, key: str) -> int:
    _, window = _limit(scope)
    with get_engine().connect() as c:
        return c.scalar(
            text(
                "SELECT count(*) FROM auth_attempts WHERE scope = :s AND key_digest = :k "
                "AND at > now() - make_interval(secs => :w)"
            ),
            {"s": scope, "k": _digest(key), "w": window.total_seconds()},
        )


def check(scope: str, key: str) -> None:
    """Raise 429 when the limit for this scope and key is reached."""
    limit, window = _limit(scope)
    if _count(scope, key) >= limit:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail="too_many_attempts",
            headers={"Retry-After": str(int(window.total_seconds()))},
        )


def hit(scope: str, key: str) -> None:
    with get_engine().begin() as c:
        c.execute(
            text("INSERT INTO auth_attempts (scope, key_digest) VALUES (:s, :k)"),
            {"s": scope, "k": _digest(key)},
        )
        # Housekeeping: nothing older than a day is ever needed.
        c.execute(text("DELETE FROM auth_attempts WHERE at < now() - interval '1 day'"))


def check_and_hit(scope: str, key: str) -> None:
    check(scope, key)
    hit(scope, key)


def clear(scope: str, key: str) -> None:
    with get_engine().begin() as c:
        c.execute(
            text("DELETE FROM auth_attempts WHERE scope = :s AND key_digest = :k"),
            {"s": scope, "k": _digest(key)},
        )
