"""2FA backup codes.

Revision ID: 0010
"""

import os

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

APP_ROLE = os.environ.get("APP_DB_APP_ROLE", "vereins_app")


def upgrade() -> None:
    op.execute(
        f"""
        -- Single-use recovery codes. Only a keyed digest is stored (app.crypto).
        CREATE TABLE mfa_backup_codes (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            code_digest text NOT NULL UNIQUE,
            created_at timestamptz NOT NULL DEFAULT now(),
            used_at timestamptz
        );
        CREATE INDEX mfa_backup_codes_user_idx ON mfa_backup_codes (user_id);
        GRANT SELECT, INSERT, UPDATE, DELETE ON mfa_backup_codes TO {APP_ROLE};
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS mfa_backup_codes")
