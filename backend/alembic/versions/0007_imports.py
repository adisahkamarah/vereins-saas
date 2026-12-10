"""CSV import staging tables (Phase 2, increments 2.4 and 2.5).

- import_jobs: one row per uploaded file. Holds the detected format, the column mapping,
  the options and the result summary. Raw content is purged after 30 days (decision D8):
  purge_after is set on upload; the clean-up itself comes with increment 2.5.
- import_rows: one row per data line of the file: the raw cells, the normalised values,
  errors and warnings. Member screens never read this table.
- Both tables are tenant-protected by row-level security and linked through (org_id, id).
- persons.source_import_id now points to the import that created the person.

Revision ID: 0007
"""

import os

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

APP_ROLE = os.environ.get("APP_DB_APP_ROLE", "vereins_app")


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE import_jobs (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id uuid NOT NULL REFERENCES organizations(id),
            kind text NOT NULL CHECK (kind IN ('members')),
            status text NOT NULL DEFAULT 'uploaded'
                CHECK (status IN ('uploaded', 'validated', 'committed', 'cancelled')),
            file_name text NOT NULL CHECK (length(file_name) BETWEEN 1 AND 255),
            file_sha256 text NOT NULL CHECK (file_sha256 ~ '^[0-9a-f]{64}$'),
            file_size integer NOT NULL CHECK (file_size > 0),
            encoding text NOT NULL,
            delimiter text NOT NULL CHECK (delimiter IN (',', ';', E'\\t')),
            header jsonb NOT NULL,
            row_count integer NOT NULL CHECK (row_count >= 0),
            mapping jsonb,
            options jsonb,
            summary jsonb,
            created_by uuid REFERENCES users(id),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            committed_by uuid REFERENCES users(id),
            committed_at timestamptz,
            purge_after timestamptz NOT NULL DEFAULT now() + interval '30 days',
            purged_at timestamptz,
            UNIQUE (org_id, id)
        );
        CREATE INDEX import_jobs_org_created_idx ON import_jobs (org_id, created_at DESC);
        CREATE INDEX import_jobs_purge_idx ON import_jobs (purge_after) WHERE purged_at IS NULL;

        CREATE TABLE import_rows (
            org_id uuid NOT NULL,
            import_id uuid NOT NULL,
            row_no integer NOT NULL CHECK (row_no >= 1),
            raw jsonb NOT NULL,
            normalized jsonb,
            errors jsonb NOT NULL DEFAULT '[]',
            warnings jsonb NOT NULL DEFAULT '[]',
            duplicate_of uuid,
            duplicate_reason text,
            action text CHECK (action IN ('create', 'skip')),
            result_membership_id uuid,
            PRIMARY KEY (import_id, row_no),
            FOREIGN KEY (org_id, import_id) REFERENCES import_jobs(org_id, id),
            FOREIGN KEY (org_id, duplicate_of) REFERENCES memberships(org_id, id),
            FOREIGN KEY (org_id, result_membership_id) REFERENCES memberships(org_id, id)
        );

        ALTER TABLE persons ADD CONSTRAINT persons_source_import_fk
            FOREIGN KEY (org_id, source_import_id) REFERENCES import_jobs(org_id, id);
        """
    )
    op.execute(
        f"""
        ALTER TABLE import_jobs ENABLE ROW LEVEL SECURITY;
        CREATE POLICY import_jobs_tenant ON import_jobs FOR ALL
            USING (org_id = app_current_org()) WITH CHECK (org_id = app_current_org());
        -- Jobs are kept as a record of what was imported; only their raw rows are purged.
        GRANT SELECT, INSERT, UPDATE ON import_jobs TO {APP_ROLE};

        ALTER TABLE import_rows ENABLE ROW LEVEL SECURITY;
        CREATE POLICY import_rows_tenant ON import_rows FOR ALL
            USING (org_id = app_current_org()) WITH CHECK (org_id = app_current_org());
        -- Staging data: deleted on cancel and by the 30-day purge (decision D8).
        GRANT SELECT, INSERT, UPDATE, DELETE ON import_rows TO {APP_ROLE};
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE persons DROP CONSTRAINT IF EXISTS persons_source_import_fk;
        DROP TABLE IF EXISTS import_rows, import_jobs;
        """
    )
