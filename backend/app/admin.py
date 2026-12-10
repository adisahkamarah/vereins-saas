"""Operator commands for support cases. Run on the server, never exposed over HTTP.

Support operators are people with their own authenticator app, enrolled with the
deployment's owner credentials (APP_MIGRATION_DATABASE_URL); the API's database role can
read them but not add, change or remove them:

    uv run python -m app.admin add-operator alice              # first operator
    uv run python -m app.admin add-operator bob --approved-by alice
    uv run python -m app.admin deactivate-operator bob --approved-by alice

Resetting a user's 2FA is the last resort when the person has lost both their
authenticator and every backup code. It needs two different active operators, each
confirming with a current code from their own authenticator (asked interactively, never
on the command line), and a support ticket:

    uv run python -m app.admin reset-2fa person@example.org --ticket SUP-123 \\
        --operator alice --approved-by bob

Organisation admins deliberately cannot reset 2FA: an account can belong to several
organisations, so one organisation's admin must not be able to weaken it. Before running a
reset, the operators verify the person's identity as described in deploy/README.md
("Support: 2FA reset"). The reset turns 2FA off, revokes every session and known-device
marker, is audited with both operators, the server account and the ticket, and e-mails
the account.
"""

import argparse
import getpass
import os
import re
import socket
import sys
from collections.abc import Callable
from datetime import UTC, datetime

import pyotp
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from app import audit, mail, mfa
from app.config import get_settings
from app.crypto import decrypt, encrypt
from app.db import get_engine
from app.models import AuthSession, SupportOperator, User

TICKET_RE = re.compile(r"^[A-Z][A-Z0-9]{1,9}-\d{1,9}$")

Ask = Callable[[str], str]


class AdminError(Exception):
    """A refused command; the message is safe to print."""


def server_account() -> str:
    """Who ran the command on which machine, as far as the server can tell."""
    try:
        user = getpass.getuser()
    except Exception:  # noqa: BLE001 - no login name in some containers
        user = f"uid:{os.getuid()}"
    return f"{user}@{socket.gethostname()}"


def _operator(db: Session, name: str) -> SupportOperator:
    op = db.scalar(select(SupportOperator).where(SupportOperator.name == name))
    if op is None or not op.active:
        raise AdminError(f"{name!r} is not an active support operator")
    return op


def _confirm_operator(db: Session, op: SupportOperator, code: str) -> None:
    """The operator's own current code; each code is accepted once (replay protection)."""
    step = mfa.matching_step(decrypt(op.totp_secret_enc), code.strip())
    if step is None or not mfa.claim_totp_step(db, SupportOperator, op.id, step):
        raise AdminError(f"code for operator {op.name!r} is wrong or already used")


def _two_operators(db: Session, operator: str, approver: str, ask: Ask) -> None:
    if operator == approver:
        raise AdminError("operator and approver must be two different people")
    first, second = _operator(db, operator), _operator(db, approver)
    _confirm_operator(db, first, ask(f"Current code of {operator}: "))
    _confirm_operator(db, second, ask(f"Current code of {approver}: "))


def reset_2fa(db: Session, email: str, ticket: str, operator: str, approver: str, ask: Ask) -> User:
    if not TICKET_RE.match(ticket):
        raise AdminError("ticket must look like SUP-123")
    _two_operators(db, operator, approver, ask)
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None or not user.mfa_enabled:
        raise AdminError("no account with 2FA for that e-mail; nothing changed")
    mfa.turn_off(db, user)  # also revokes known-device markers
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
        diff={
            "ticket": ticket,
            "operator": operator,
            "approved_by": approver,
            "server_account": server_account(),
        },
    )
    return user


def add_operator(db: Session, name: str, approver: str | None, ask: Ask) -> str:
    """Enrol an operator; returns their authenticator secret (shown once). Owner role only."""
    active = db.scalars(select(SupportOperator.name).where(SupportOperator.active)).all()
    if active:
        if approver is None:
            raise AdminError("an existing operator must approve: --approved-by NAME")
        if approver == name:
            raise AdminError("operators cannot approve themselves")
        _confirm_operator(db, _operator(db, approver), ask(f"Current code of {approver}: "))
    elif approver is not None:
        raise AdminError("there is no operator yet who could approve")
    secret = pyotp.random_base32()
    db.add(SupportOperator(name=name, totp_secret_enc=encrypt(secret)))
    audit.record(
        db,
        org_id=None,
        actor_user_id=None,
        entity="support_operator",
        entity_id=name,
        action="support_operator_added" if active else "support_operator_bootstrapped",
        diff={"approved_by": approver, "server_account": server_account()},
    )
    return secret


def deactivate_operator(db: Session, name: str, approver: str, ask: Ask) -> None:
    if approver == name:
        raise AdminError("operators cannot approve their own deactivation")
    target = _operator(db, name)
    _confirm_operator(db, _operator(db, approver), ask(f"Current code of {approver}: "))
    target.active = False
    audit.record(
        db,
        org_id=None,
        actor_user_id=None,
        entity="support_operator",
        entity_id=name,
        action="support_operator_deactivated",
        diff={"approved_by": approver, "server_account": server_account()},
    )


def _owner_engine():
    return create_engine(get_settings().migration_database_url)


def main(argv: list[str] | None = None, ask: Ask = getpass.getpass) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.admin")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("reset-2fa", help="turn off 2FA for an account (support case)")
    p.add_argument("email")
    p.add_argument("--ticket", required=True, help="support ticket, e.g. SUP-123")
    p.add_argument("--operator", required=True)
    p.add_argument("--approved-by", required=True, dest="approver")
    p = sub.add_parser("add-operator", help="enrol a support operator (owner credentials)")
    p.add_argument("name")
    p.add_argument("--approved-by", dest="approver")
    p = sub.add_parser("deactivate-operator", help="remove a support operator")
    p.add_argument("name")
    p.add_argument("--approved-by", required=True, dest="approver")
    args = parser.parse_args(argv)

    try:
        if args.command == "reset-2fa":
            with Session(get_engine()) as db, db.begin():
                user = reset_2fa(db, args.email, args.ticket, args.operator, args.approver, ask)
                to = user.email
            mail.send(mail.mfa_reset_mail(to))
            print("2FA reset, sessions and known devices revoked, account e-mailed")
        elif args.command == "add-operator":
            engine = _owner_engine()
            with Session(engine) as db, db.begin():
                secret = add_operator(db, args.name, args.approver, ask)
            engine.dispose()
            uri = pyotp.TOTP(secret).provisioning_uri(
                name=args.name, issuer_name="Vereins-SaaS Support"
            )
            print(
                f"Operator {args.name} added. Add this to their authenticator now; it is not shown again:\n{uri}"
            )
        else:
            engine = _owner_engine()
            with Session(engine) as db, db.begin():
                deactivate_operator(db, args.name, args.approver, ask)
            engine.dispose()
            print(f"Operator {args.name} deactivated")
    except AdminError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
