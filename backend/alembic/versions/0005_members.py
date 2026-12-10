"""Members module: persons, membership categories and memberships (ADR-010).

- persons: identity and contact data only. No bank, tax or health data. A person can later
  also have other relationships (employment, volunteering, contracts) in their own tables.
- memberships: one row per membership period of a person. Status workflow:
  antrag -> aktiv <-> ruhend -> beendet (antrag can also end directly).
- Every table is tenant-protected by row-level security and linked through (org_id, id),
  so no row can reference another organisation's data.
- The API role gets no DELETE right on these tables: records are ended and archived,
  never hard-deleted through the API.

Revision ID: 0005
"""

import os

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

APP_ROLE = os.environ.get("APP_DB_APP_ROLE", "vereins_app")
TABLES = ["persons", "membership_categories", "memberships"]


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE persons (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id uuid NOT NULL REFERENCES organizations(id),
            salutation text,
            first_name text NOT NULL CHECK (length(first_name) BETWEEN 1 AND 100),
            last_name text NOT NULL CHECK (length(last_name) BETWEEN 1 AND 100),
            birth_date date,
            email text CHECK (email = lower(email)),
            phone text,
            street text,
            postal_code text,
            city text,
            country text NOT NULL DEFAULT 'DE' CHECK (country ~ '^[A-Z]{2}$'),
            source_import_id uuid,
            created_by uuid REFERENCES users(id),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            archived_at timestamptz,
            UNIQUE (org_id, id)
        );
        CREATE INDEX persons_org_name_idx ON persons (org_id, lower(last_name), lower(first_name));
        CREATE INDEX persons_org_email_idx ON persons (org_id, email) WHERE email IS NOT NULL;

        CREATE TABLE membership_categories (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id uuid NOT NULL REFERENCES organizations(id),
            name text NOT NULL CHECK (length(name) BETWEEN 1 AND 100),
            description text,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            archived_at timestamptz,
            UNIQUE (org_id, id)
        );
        CREATE UNIQUE INDEX membership_categories_name_idx
            ON membership_categories (org_id, lower(name)) WHERE archived_at IS NULL;

        CREATE TABLE memberships (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id uuid NOT NULL REFERENCES organizations(id),
            person_id uuid NOT NULL,
            member_number text,
            category_id uuid,
            status text NOT NULL DEFAULT 'aktiv'
                CHECK (status IN ('antrag', 'aktiv', 'ruhend', 'beendet')),
            entry_date date,
            exit_date date,
            exit_reason text,
            notes text,
            created_by uuid REFERENCES users(id),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            archived_at timestamptz,
            UNIQUE (org_id, id),
            FOREIGN KEY (org_id, person_id) REFERENCES persons(org_id, id),
            FOREIGN KEY (org_id, category_id) REFERENCES membership_categories(org_id, id),
            CONSTRAINT memberships_ended_needs_exit_date
                CHECK (status <> 'beendet' OR exit_date IS NOT NULL),
            CONSTRAINT memberships_exit_after_entry
                CHECK (exit_date IS NULL OR entry_date IS NULL OR exit_date >= entry_date),
            CONSTRAINT memberships_only_ended_archived
                CHECK (archived_at IS NULL OR status = 'beendet')
        );
        CREATE UNIQUE INDEX memberships_number_idx
            ON memberships (org_id, member_number) WHERE member_number IS NOT NULL;
        -- At most one open membership per person.
        CREATE UNIQUE INDEX memberships_one_open_idx
            ON memberships (org_id, person_id) WHERE status <> 'beendet';
        CREATE INDEX memberships_org_status_idx ON memberships (org_id, status);
        """
    )
    for table in TABLES:
        op.execute(
            f"""
            ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
            CREATE POLICY {table}_tenant ON {table} FOR ALL
                USING (org_id = app_current_org()) WITH CHECK (org_id = app_current_org());
            GRANT SELECT, INSERT, UPDATE ON {table} TO {APP_ROLE};
            """
        )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS memberships, membership_categories, persons CASCADE")
