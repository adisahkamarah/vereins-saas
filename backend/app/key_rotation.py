"""Data key rotation: report which key version encrypts what, and re-encrypt old values.

    uv run python -m app.key_rotation report
    uv run python -m app.key_rotation rotate

Uses the owner connection (APP_MIGRATION_DATABASE_URL): it must reach every organisation's
rows, which the API role cannot. Rotating a key:

1. Add the new key to APP_DATA_KEYS on every instance (API, worker); keep the old ones.
2. Set APP_DATA_KEY_CURRENT to the new version and restart: new values use it.
3. Run `rotate` until `report` shows nothing left on the old version.
4. Remove the old key from APP_DATA_KEYS.

Each value is replaced with a compare-and-set (UPDATE ... WHERE value = old), so a value
changed by a user during the run is left alone and keeps its newer content; it was written
with the current key anyway. Re-running is safe: only values not on the current key are read.
The root secret APP_ENCRYPTION_KEY (HMAC for backup codes and device markers) is not rotated
by this: changing it voids all backup codes and known-device markers.
"""

import json
import sys
from collections import Counter
from dataclasses import dataclass

from sqlalchemy import Engine, create_engine, text

from app import audit
from app.config import get_settings
from app.crypto import current_key_version, decrypt, encrypt, key_version_of


@dataclass(frozen=True)
class EncryptedColumn:
    table: str
    column: str
    key: str = "id"

    @property
    def name(self) -> str:
        return f"{self.table}.{self.column}"


# Every column that holds values from crypto.encrypt. The classification check
# (app.classification.check_registry) requires that pay, payroll and special-category fields
# are stored in one of these, so new sensitive columns cannot skip rotation.
ENCRYPTED_COLUMNS: tuple[EncryptedColumn, ...] = (
    EncryptedColumn("users", "totp_secret_enc"),
    EncryptedColumn("support_operators", "totp_secret_enc"),
)
ENCRYPTED_COLUMN_NAMES = frozenset(c.name for c in ENCRYPTED_COLUMNS)

BATCH = 500


def owner_engine() -> Engine:
    return create_engine(get_settings().migration_database_url)


def report(engine: Engine) -> dict[str, dict[int, int]]:
    """Count of stored values per column and key version."""
    out: dict[str, dict[int, int]] = {}
    with engine.connect() as conn:
        for col in ENCRYPTED_COLUMNS:
            values = conn.scalars(
                text(f"SELECT {col.column} FROM {col.table} WHERE {col.column} IS NOT NULL")
            )
            out[col.name] = dict(Counter(key_version_of(v) for v in values))
    return out


def rotate(engine: Engine, batch: int = BATCH) -> dict[str, int]:
    """Re-encrypt every value not on the current key. Returns the count per column."""
    current = current_key_version()
    prefix = f"v{current}$"
    done: dict[str, int] = {}
    for col in ENCRYPTED_COLUMNS:
        count = 0
        last = None
        while True:
            # Keyset paging on the primary key; each batch commits on its own.
            with engine.begin() as conn:
                rows = conn.execute(
                    text(
                        f"SELECT {col.key}, {col.column} FROM {col.table} "
                        f"WHERE {col.column} IS NOT NULL AND {col.column} NOT LIKE :p "
                        f"AND (CAST(:last AS text) IS NULL OR {col.key}::text > :last) "
                        f"ORDER BY {col.key}::text LIMIT :n"
                    ),
                    {"p": prefix.replace("$", "\\$") + "%", "last": last, "n": batch},
                ).all()
                for key, old in rows:
                    result = conn.execute(
                        text(
                            f"UPDATE {col.table} SET {col.column} = :new "
                            f"WHERE {col.key} = :key AND {col.column} = :old"
                        ),
                        {"new": encrypt(decrypt(old)), "key": key, "old": old},
                    )
                    count += result.rowcount
            if len(rows) < batch:
                break
            last = str(rows[-1][0])
        done[col.name] = count
    with engine.begin() as conn:
        conn.execute(
            audit.INSERT,
            {
                "org_id": None,
                "actor": None,
                "entity": "data_key",
                "entity_id": str(current),
                "action": "rotate",
                "diff": json.dumps({"rotated": done}),
            },
        )
    return done


def main(argv: list[str]) -> int:
    if argv[1:] not in (["report"], ["rotate"]):
        print(__doc__)
        return 2
    engine = owner_engine()
    try:
        if argv[1] == "rotate":
            print("re-encrypted:", rotate(engine))
        print("current key version:", current_key_version())
        for name, versions in report(engine).items():
            print(
                f"{name}: " + (", ".join(f"v{v}={n}" for v, n in sorted(versions.items())) or "-")
            )
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
