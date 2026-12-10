"""Operator commands for support cases. Run on the server, never exposed over HTTP.

    uv run python -m app.admin reset-2fa person@example.org --ticket SUP-123

Resetting 2FA is the last resort when a person has lost both their authenticator and all
backup codes. Organisation admins deliberately cannot do this: an account can belong to
several organisations, so one organisation's admin must not be able to weaken it. The
operator must first verify the person's identity by a channel other than the account's
e-mail (deploy/README.md, "Support: 2FA reset"). The reset is audited, ends every session
and e-mails the account.
"""

import argparse
import sys
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import audit, mail, mfa
from app.db import get_engine
from app.models import AuthSession, User


def reset_2fa(db: Session, email: str, ticket: str) -> bool:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None or not user.mfa_enabled:
        return False
    mfa.turn_off(db, user)
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    audit.record(
        db,
        org_id=None,
        actor_user_id=None,
        entity="user",
        entity_id=user.id,
        action="mfa_reset_by_operator",
        diff={"ticket": ticket},
    )
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.admin")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("reset-2fa", help="turn off 2FA for an account (support case)")
    p.add_argument("email")
    p.add_argument("--ticket", required=True, help="support ticket that records the check")
    args = parser.parse_args(argv)

    with Session(get_engine()) as db, db.begin():
        done = reset_2fa(db, args.email, args.ticket)
    if not done:
        print("no account with 2FA found for that e-mail; nothing changed", file=sys.stderr)
        return 1
    mail.send(mail.mfa_reset_mail(args.email.strip().lower()))
    print("2FA reset, sessions ended, account e-mailed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
