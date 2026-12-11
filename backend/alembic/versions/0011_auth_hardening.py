"""Auth hardening: TOTP replay protection, device-marker revocation, support operators.

Additive only: two columns with safe defaults on users and one new table, so it can run
before the new code is deployed and the previous code keeps working.

Revision ID: 0011
"""

import os

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

APP_ROLE = os.environ.get("APP_DB_APP_ROLE", "vereins_app")


def upgrade() -> None:
    op.execute(
        f"""
        -- Last accepted TOTP time step (RFC 6238 section 5.2: a code is accepted once).
        ALTER TABLE users ADD COLUMN totp_last_step bigint;
        -- Raised to revoke every known-device marker of the user at once.
        ALTER TABLE users ADD COLUMN device_epoch integer NOT NULL DEFAULT 0;

        -- People allowed to run support commands such as the 2FA reset. Each has their own
        -- authenticator. Only the owner role (deployment credentials) can add or deactivate
        -- them; the API role may read them and record a used code, nothing else.
        CREATE TABLE support_operators (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            name text NOT NULL UNIQUE CHECK (name ~ '^[a-z][a-z0-9._-]{{1,40}}$'),
            totp_secret_enc text NOT NULL,
            totp_last_step bigint,
            active boolean NOT NULL DEFAULT true,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        GRANT SELECT ON support_operators TO {APP_ROLE};
        GRANT UPDATE (totp_last_step) ON support_operators TO {APP_ROLE};
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS support_operators;
        ALTER TABLE users DROP COLUMN IF EXISTS device_epoch;
        ALTER TABLE users DROP COLUMN IF EXISTS totp_last_step;
        """
    )
