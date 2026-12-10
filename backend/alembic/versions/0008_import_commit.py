"""Member import, part 2: duplicate references and the 30-day purge (decision D8).

- import_rows.duplicate_row: the earlier row of the same file that a row duplicates.
- purge_expired_imports(): deletes the raw rows of every import whose purge date has
  passed and marks the import as purged. It runs with the owner's rights because it
  works across organisations; it only ever deletes expired staging rows and takes no
  arguments, so the API role may call it from a scheduled job.

Revision ID: 0008
"""

import os

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

APP_ROLE = os.environ.get("APP_DB_APP_ROLE", "vereins_app")


def upgrade() -> None:
    op.execute(
        f"""
        ALTER TABLE import_rows ADD COLUMN duplicate_row integer;

        CREATE FUNCTION purge_expired_imports() RETURNS integer
            LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
        DECLARE
            n integer;
        BEGIN
            UPDATE import_jobs SET purged_at = now(), updated_at = now()
                WHERE purged_at IS NULL AND purge_after <= now();
            GET DIAGNOSTICS n = ROW_COUNT;
            DELETE FROM import_rows r USING import_jobs j
                WHERE r.import_id = j.id AND j.purged_at IS NOT NULL;
            RETURN n;
        END $$;
        REVOKE ALL ON FUNCTION purge_expired_imports() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION purge_expired_imports() TO {APP_ROLE};
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP FUNCTION IF EXISTS purge_expired_imports();
        ALTER TABLE import_rows DROP COLUMN IF EXISTS duplicate_row;
        """
    )
