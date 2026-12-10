"""Operational alerts for background jobs.

An alert is stored once per (kind, job, run_key), logged at ERROR level and, when
APP_OPS_ALERT_EMAIL is set, e-mailed through the configured mail backend. Raising the
same alert again does nothing, so checks can run as often as needed without spamming.
Alert texts never contain personal data.
"""

import logging

from sqlalchemy import text

from app import mail
from app.config import get_settings
from app.db import get_engine

log = logging.getLogger("vereins.alerts")


def raise_alert(kind: str, job: str, run_key: str, message: str) -> bool:
    """Store and send an alert. Returns False if this alert was already raised."""
    with get_engine().begin() as c:
        new = c.scalar(
            text(
                "INSERT INTO ops_alerts (kind, job, run_key, message) "
                "VALUES (:kind, :job, :key, :msg) ON CONFLICT DO NOTHING RETURNING id"
            ),
            {"kind": kind, "job": job, "key": run_key, "msg": message},
        )
    if new is None:
        return False
    log.error("ALERT %s %s %s: %s", kind, job, run_key, message)
    to = get_settings().ops_alert_email
    if to:
        try:
            mail.send(mail.Mail(to=to, subject=f"[Vereins-SaaS] {kind}: {job}", body=message))
        except Exception:  # the alert is stored and logged even if mail delivery fails
            log.exception("could not e-mail alert %s %s %s", kind, job, run_key)
    return True
