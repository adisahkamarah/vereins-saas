"""Departments for members and users; department-scoped member access (decision D7).

- membership_departments: which departments (Sparten) a membership belongs to.
- user_departments: which departments a login user is responsible for.
- roles.member_scope: 'all' (default, today's behaviour) or 'own_departments'. Users with
  the latter only see and change members of their departments and their sub-departments.
  The system role Abteilungsleitung becomes 'own_departments'.

Revision ID: 0006
"""

import os

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

APP_ROLE = os.environ.get("APP_DB_APP_ROLE", "vereins_app")


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE roles ADD COLUMN member_scope text NOT NULL DEFAULT 'all'
            CHECK (member_scope IN ('all', 'own_departments'));
        UPDATE roles SET member_scope = 'own_departments'
            WHERE key = 'abteilungsleitung' AND is_system;

        ALTER TABLE org_memberships ADD CONSTRAINT org_memberships_org_id_id_key
            UNIQUE (org_id, id);

        CREATE TABLE membership_departments (
            org_id uuid NOT NULL,
            membership_id uuid NOT NULL,
            department_id uuid NOT NULL,
            PRIMARY KEY (membership_id, department_id),
            FOREIGN KEY (org_id, membership_id) REFERENCES memberships(org_id, id),
            FOREIGN KEY (org_id, department_id) REFERENCES departments(org_id, id)
        );
        CREATE INDEX membership_departments_dep_idx
            ON membership_departments (org_id, department_id);

        CREATE TABLE user_departments (
            org_id uuid NOT NULL,
            org_membership_id uuid NOT NULL,
            department_id uuid NOT NULL,
            PRIMARY KEY (org_membership_id, department_id),
            FOREIGN KEY (org_id, org_membership_id) REFERENCES org_memberships(org_id, id)
                ON DELETE CASCADE,
            FOREIGN KEY (org_id, department_id) REFERENCES departments(org_id, id)
        );
        """
    )
    for table in ("membership_departments", "user_departments"):
        op.execute(
            f"""
            ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
            CREATE POLICY {table}_tenant ON {table} FOR ALL
                USING (org_id = app_current_org()) WITH CHECK (org_id = app_current_org());
            -- Assignments are links, not records: removing one is a normal change.
            GRANT SELECT, INSERT, DELETE ON {table} TO {APP_ROLE};
            """
        )


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS user_departments, membership_departments;
        ALTER TABLE org_memberships DROP CONSTRAINT IF EXISTS org_memberships_org_id_id_key;
        ALTER TABLE roles DROP COLUMN IF EXISTS member_scope;
        """
    )
