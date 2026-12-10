"""Add the roles.manage permission to every existing Vorstand role.

Revision ID: 0002
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO role_permissions (org_id, role_id, permission_key)
        SELECT org_id, id, 'roles.manage' FROM roles WHERE key = 'vorstand' AND is_system
        ON CONFLICT DO NOTHING
        """
    )


def downgrade() -> None:
    op.execute("DELETE FROM role_permissions WHERE permission_key = 'roles.manage'")
