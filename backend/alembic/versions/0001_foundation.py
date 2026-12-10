"""Foundation: users, sessions, organisations, roles, memberships, departments, audit log.

Row-level security: every org-owned table is filtered by app_current_org(), which reads
the transaction-local setting `app.org_id`. The API connects as a non-owner role, so
these policies always apply to it.

Revision ID: 0001
"""

import os

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

APP_ROLE = os.environ.get("APP_DB_APP_ROLE", "vereins_app")

ORG_TABLES = ["roles", "role_permissions", "departments"]


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")

    op.execute(
        """
        CREATE FUNCTION app_current_org() RETURNS uuid LANGUAGE sql STABLE AS
        $$ SELECT NULLIF(current_setting('app.org_id', true), '')::uuid $$;
        CREATE FUNCTION app_current_user() RETURNS uuid LANGUAGE sql STABLE AS
        $$ SELECT NULLIF(current_setting('app.user_id', true), '')::uuid $$;
        """
    )

    op.execute(
        """
        CREATE TABLE users (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            email text NOT NULL,
            name text NOT NULL,
            password_hash text NOT NULL,
            mfa_enabled boolean NOT NULL DEFAULT false,
            totp_secret_enc text,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT users_email_lower CHECK (email = lower(email))
        );
        CREATE UNIQUE INDEX users_email_key ON users (email);

        CREATE TABLE sessions (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            token_digest text NOT NULL UNIQUE,
            created_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL,
            revoked_at timestamptz
        );
        CREATE INDEX sessions_user_idx ON sessions (user_id);

        CREATE TABLE organizations (
            id uuid PRIMARY KEY,
            name text NOT NULL,
            legal_form text NOT NULL CHECK (legal_form IN (
                'ev', 'verein_nicht_eingetragen', 'stiftung', 'einzelunternehmen',
                'gbr', 'ohg', 'kg', 'gmbh', 'ug', 'gmbh_co_kg', 'sonstige')),
            is_nonprofit boolean NOT NULL DEFAULT false,
            creditor_id text,
            fiscal_year_start_month smallint NOT NULL DEFAULT 1
                CHECK (fiscal_year_start_month BETWEEN 1 AND 12),
            enabled_modules text[] NOT NULL DEFAULT '{}',
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            archived_at timestamptz
        );

        CREATE TABLE roles (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id uuid NOT NULL REFERENCES organizations(id),
            key text NOT NULL,
            name text NOT NULL,
            is_system boolean NOT NULL DEFAULT false,
            UNIQUE (org_id, key),
            UNIQUE (org_id, id)
        );

        CREATE TABLE role_permissions (
            org_id uuid NOT NULL,
            role_id uuid NOT NULL,
            permission_key text NOT NULL,
            PRIMARY KEY (role_id, permission_key),
            FOREIGN KEY (org_id, role_id) REFERENCES roles(org_id, id) ON DELETE CASCADE
        );

        CREATE TABLE org_memberships (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id uuid NOT NULL REFERENCES organizations(id),
            user_id uuid NOT NULL REFERENCES users(id),
            role_id uuid NOT NULL,
            status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended')),
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (org_id, user_id),
            FOREIGN KEY (org_id, role_id) REFERENCES roles(org_id, id)
        );

        CREATE TABLE departments (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id uuid NOT NULL REFERENCES organizations(id),
            parent_id uuid,
            name text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            archived_at timestamptz,
            UNIQUE (org_id, id),
            FOREIGN KEY (org_id, parent_id) REFERENCES departments(org_id, id)
        );

        CREATE TABLE audit_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            org_id uuid REFERENCES organizations(id),
            actor_user_id uuid REFERENCES users(id),
            entity text NOT NULL,
            entity_id text,
            action text NOT NULL,
            diff jsonb NOT NULL DEFAULT '{}'::jsonb,
            at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX audit_events_org_at_idx ON audit_events (org_id, at DESC);
        """
    )

    # --- Row-level security -------------------------------------------------------------
    op.execute(
        """
        ALTER TABLE organizations ENABLE ROW LEVEL SECURITY;
        CREATE POLICY org_select ON organizations FOR SELECT USING (
            id = app_current_org()
            OR id IN (SELECT org_id FROM org_memberships WHERE user_id = app_current_user())
        );
        -- A new organisation's id is generated by the API and set as app.org_id first.
        CREATE POLICY org_insert ON organizations FOR INSERT
            WITH CHECK (id = app_current_org() AND app_current_user() IS NOT NULL);
        CREATE POLICY org_update ON organizations FOR UPDATE
            USING (id = app_current_org()) WITH CHECK (id = app_current_org());

        ALTER TABLE org_memberships ENABLE ROW LEVEL SECURITY;
        CREATE POLICY membership_select ON org_memberships FOR SELECT
            USING (org_id = app_current_org() OR user_id = app_current_user());
        CREATE POLICY membership_write ON org_memberships FOR ALL
            USING (org_id = app_current_org()) WITH CHECK (org_id = app_current_org());

        ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY;
        CREATE POLICY audit_select ON audit_events FOR SELECT
            USING (org_id = app_current_org());
        CREATE POLICY audit_insert ON audit_events FOR INSERT
            WITH CHECK (org_id IS NULL OR org_id = app_current_org());
        """
    )
    for table in ORG_TABLES:
        op.execute(
            f"""
            ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
            CREATE POLICY {table}_tenant ON {table} FOR ALL
                USING (org_id = app_current_org()) WITH CHECK (org_id = app_current_org());
            """
        )

    # --- Grants for the API role (not the owner, so RLS applies) ------------------------
    op.execute(
        f"""
        GRANT USAGE ON SCHEMA public TO {APP_ROLE};
        GRANT SELECT, INSERT, UPDATE, DELETE ON users, sessions TO {APP_ROLE};
        GRANT SELECT, INSERT, UPDATE ON organizations TO {APP_ROLE};
        GRANT SELECT, INSERT, UPDATE, DELETE ON roles, role_permissions, org_memberships,
            departments TO {APP_ROLE};
        -- Audit log is append-only for the API: no UPDATE, no DELETE.
        GRANT SELECT, INSERT ON audit_events TO {APP_ROLE};
        GRANT EXECUTE ON FUNCTION app_current_org(), app_current_user() TO {APP_ROLE};
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS audit_events, departments, org_memberships, role_permissions,
            roles, organizations, sessions, users CASCADE;
        DROP FUNCTION IF EXISTS app_current_org(), app_current_user();
        """
    )
