"""Invitations, password reset tokens and auth rate limiting.

Revision ID: 0003
"""

import os

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

APP_ROLE = os.environ.get("APP_DB_APP_ROLE", "vereins_app")


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE invitations (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id uuid NOT NULL REFERENCES organizations(id),
            email text NOT NULL CHECK (email = lower(email)),
            role_id uuid NOT NULL,
            token_digest text NOT NULL UNIQUE,
            invited_by uuid NOT NULL REFERENCES users(id),
            created_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL,
            accepted_at timestamptz,
            accepted_by uuid REFERENCES users(id),
            revoked_at timestamptz,
            -- Closed invitations go with a deleted role; open ones block the delete (API).
            FOREIGN KEY (org_id, role_id) REFERENCES roles(org_id, id) ON DELETE CASCADE
        );
        -- At most one open invitation per e-mail and organisation.
        CREATE UNIQUE INDEX invitations_open_idx ON invitations (org_id, email)
            WHERE accepted_at IS NULL AND revoked_at IS NULL;

        ALTER TABLE invitations ENABLE ROW LEVEL SECURITY;
        CREATE POLICY invitations_tenant ON invitations FOR ALL
            USING (org_id = app_current_org()) WITH CHECK (org_id = app_current_org());

        -- The invitee has no organisation context yet. This function finds an open
        -- invitation by token digest only, and returns just what the invitee needs to see.
        CREATE FUNCTION invitation_lookup(p_digest text)
        RETURNS TABLE (id uuid, org_id uuid, org_name text, email text, role_name text,
                       expires_at timestamptz)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
            SELECT i.id, i.org_id, o.name, i.email, r.name, i.expires_at
            FROM invitations i
            JOIN organizations o ON o.id = i.org_id
            JOIN roles r ON r.id = i.role_id
            WHERE i.token_digest = p_digest
              AND i.accepted_at IS NULL AND i.revoked_at IS NULL
              AND i.expires_at > now()
              AND o.archived_at IS NULL
        $$;
        REVOKE ALL ON FUNCTION invitation_lookup(text) FROM PUBLIC;

        CREATE TABLE password_reset_tokens (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            token_digest text NOT NULL UNIQUE,
            created_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL,
            used_at timestamptz
        );

        -- Rate limiting. Keys are SHA-256 digests: no e-mail addresses or IPs stored.
        CREATE TABLE auth_attempts (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            scope text NOT NULL,
            key_digest text NOT NULL,
            at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX auth_attempts_lookup_idx ON auth_attempts (scope, key_digest, at);
        """
    )
    op.execute(
        f"""
        GRANT SELECT, INSERT, UPDATE ON invitations TO {APP_ROLE};
        GRANT EXECUTE ON FUNCTION invitation_lookup(text) TO {APP_ROLE};
        GRANT SELECT, INSERT, UPDATE ON password_reset_tokens TO {APP_ROLE};
        GRANT SELECT, INSERT, DELETE ON auth_attempts TO {APP_ROLE};
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP FUNCTION IF EXISTS invitation_lookup(text);
        DROP TABLE IF EXISTS auth_attempts, password_reset_tokens, invitations;
        """
    )
