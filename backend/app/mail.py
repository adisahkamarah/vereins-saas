"""Outgoing e-mail.

Backends (APP_MAIL_BACKEND):
- "smtp": real delivery via SMTP with STARTTLS (production).
- "console": logs the message, including links, to the server log. Development only;
  refused when APP_ENVIRONMENT=production.
- "memory": keeps messages in `OUTBOX` (automated tests).
- "file": writes each message as a text file into APP_MAIL_DIR (local development and
  end-to-end tests). Refused in production.
"""

import logging
import smtplib
import time
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path

from app.config import get_settings

log = logging.getLogger("vereins.mail")


@dataclass(frozen=True)
class Mail:
    to: str
    subject: str
    body: str


OUTBOX: list[Mail] = []


def send(mail: Mail) -> None:
    settings = get_settings()
    backend = settings.mail_backend
    if backend == "memory":
        OUTBOX.append(mail)
    elif backend == "console":
        if settings.environment == "production":
            raise RuntimeError("console mail backend is not allowed in production")
        log.warning("DEV MAIL to=%s subject=%s\n%s", mail.to, mail.subject, mail.body)
    elif backend == "file":
        if settings.environment == "production":
            raise RuntimeError("file mail backend is not allowed in production")
        folder = Path(settings.mail_dir)
        folder.mkdir(parents=True, exist_ok=True)
        name = f"{time.time_ns()}-{mail.to.replace('@', '_at_')}.txt"
        (folder / name).write_text(f"To: {mail.to}\nSubject: {mail.subject}\n\n{mail.body}")
    elif backend == "smtp":
        msg = EmailMessage()
        msg["From"] = settings.mail_from
        msg["To"] = mail.to
        msg["Subject"] = mail.subject
        msg.set_content(mail.body)
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            smtp.starttls()
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(msg)
    else:
        raise RuntimeError(f"unknown mail backend {backend!r}")


def invitation_mail(to: str, org_name: str, inviter: str, role: str, link: str) -> Mail:
    return Mail(
        to=to,
        subject=f"Einladung zu {org_name}",
        body=(
            f"Hallo,\n\n{inviter} hat dich zu {org_name} eingeladen (Rolle: {role}).\n\n"
            f"Einladung annehmen:\n{link}\n\n"
            "Der Link ist 7 Tage gültig. Wenn du diese Einladung nicht erwartet hast, "
            "kannst du diese E-Mail ignorieren.\n"
        ),
    )


def reset_mail(to: str, link: str) -> Mail:
    return Mail(
        to=to,
        subject="Passwort zurücksetzen",
        body=(
            "Hallo,\n\nfür dein Konto wurde das Zurücksetzen des Passworts angefordert.\n\n"
            f"Neues Passwort festlegen:\n{link}\n\n"
            "Der Link ist 1 Stunde gültig und kann nur einmal benutzt werden. Wenn du das "
            "nicht angefordert hast, kannst du diese E-Mail ignorieren; dein Passwort bleibt "
            "unverändert.\n"
        ),
    )
