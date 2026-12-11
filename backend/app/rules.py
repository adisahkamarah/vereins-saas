"""Rule values: legal and configurable values as dated data with a source and a status.

Nothing legal is hard-coded (ADR-005). A feature asks `rule_value(db, domain, key, on=day)`
and gets the value valid on that day together with its status. Until a qualified expert has
verified a value, its status is "unverified" and every screen that uses it must show it as
"ungeprüft"; the retention job only reports while its periods are unverified.

Values are managed with owner credentials, never through the API:

    uv run python -m app.rules list
    uv run python -m app.rules add DOMAIN KEY JSON_VALUE VALID_FROM SOURCE_URL [NOTE]
    uv run python -m app.rules end ID VALID_TO
    uv run python -m app.rules verify ID "Name, qualification"

A value is never edited (the database refuses it): end it and add the new one, which
starts unverified. No values are seeded in increment 3.2; each feature adds its own with a
source, starting unverified.
"""

import json
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from app import audit


@dataclass(frozen=True)
class RuleValue:
    id: int
    domain: str
    key: str
    value: Any
    valid_from: date
    valid_to: date | None
    source_url: str
    note: str | None
    status: str
    verified_by: str | None
    verified_at: datetime | None

    @property
    def verified(self) -> bool:
        return self.status == "verified"


_COLUMNS = (
    "id, domain, key, value, valid_from, valid_to, source_url, note, status, verified_by, "
    "verified_at"
)


def rule_value(
    db: Session | Connection, domain: str, key: str, on: date | None = None
) -> RuleValue | None:
    """The value valid on `on` (default today), or None if there is none."""
    row = db.execute(
        text(
            f"SELECT {_COLUMNS} FROM rule_values WHERE domain = :d AND key = :k "
            "AND valid_from <= :on AND (valid_to IS NULL OR valid_to > :on)"
        ),
        {"d": domain, "k": key, "on": on or date.today()},
    ).one_or_none()
    return RuleValue(*row) if row else None


def all_values(db: Session | Connection) -> list[RuleValue]:
    rows = db.execute(text(f"SELECT {_COLUMNS} FROM rule_values ORDER BY domain, key, valid_from"))
    return [RuleValue(*r) for r in rows]


def _audit(conn: Connection, action: str, rule_id: int, diff: dict) -> None:
    conn.execute(
        audit.INSERT,
        {
            "org_id": None,
            "actor": None,
            "entity": "rule_value",
            "entity_id": str(rule_id),
            "action": action,
            "diff": json.dumps(diff, default=str),
        },
    )


def add(
    conn: Connection,
    domain: str,
    key: str,
    value: Any,
    valid_from: date,
    source_url: str,
    note: str | None = None,
) -> int:
    rule_id = conn.scalar(
        text(
            "INSERT INTO rule_values (domain, key, value, valid_from, source_url, note) "
            "VALUES (:d, :k, CAST(:v AS jsonb), :f, :s, :n) RETURNING id"
        ),
        {
            "d": domain,
            "k": key,
            "v": json.dumps(value),
            "f": valid_from,
            "s": source_url,
            "n": note,
        },
    )
    _audit(conn, "create", rule_id, {"domain": domain, "key": key, "value": value})
    return int(rule_id)


def end(conn: Connection, rule_id: int, valid_to: date) -> None:
    conn.execute(
        text("UPDATE rule_values SET valid_to = :t WHERE id = :i"), {"t": valid_to, "i": rule_id}
    )
    _audit(conn, "end", rule_id, {"valid_to": valid_to})


def verify(conn: Connection, rule_id: int, verified_by: str) -> None:
    if not verified_by.strip():
        raise ValueError("verified_by is required")
    conn.execute(
        text(
            "UPDATE rule_values SET status = 'verified', verified_by = :b, verified_at = :t "
            "WHERE id = :i"
        ),
        {"b": verified_by.strip(), "t": datetime.now(UTC), "i": rule_id},
    )
    _audit(conn, "verify", rule_id, {"verified_by": verified_by.strip()})


def main(argv: list[str]) -> int:
    from app.key_rotation import owner_engine

    cmd, args = (argv[1], argv[2:]) if len(argv) > 1 else ("", [])
    engine = owner_engine()
    try:
        with engine.begin() as conn:
            if cmd == "list" and not args:
                for r in all_values(conn):
                    state = "geprüft" if r.verified else "UNGEPRÜFT"
                    until = r.valid_to or "open"
                    print(
                        f"{r.id}\t{r.domain}.{r.key}\t{json.dumps(r.value)}\t"
                        f"{r.valid_from}..{until}\t{state}\t{r.source_url}"
                    )
            elif cmd == "add" and len(args) in (5, 6):
                d, k, v, f, s, *n = args
                rid = add(conn, d, k, json.loads(v), date.fromisoformat(f), s, n[0] if n else None)
                print("added", rid, "(unverified)")
            elif cmd == "end" and len(args) == 2:
                end(conn, int(args[0]), date.fromisoformat(args[1]))
            elif cmd == "verify" and len(args) == 2:
                verify(conn, int(args[0]), args[1])
            else:
                print(__doc__)
                return 2
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
