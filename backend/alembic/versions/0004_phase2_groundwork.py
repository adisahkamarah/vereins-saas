"""Phase 2 groundwork: more legal forms and the members.import permission.

- Legal forms: Genossenschaft (eg), Aktiengesellschaft (ag), Partnerschaftsgesellschaft
  (partg) and public-law bodies (kdoer). Existing values stay valid.
- members.import is a new permission (decision D6), granted to every existing Vorstand
  role. New organisations get it through the seeded Vorstand role.

Revision ID: 0004
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

OLD_FORMS = (
    "'ev', 'verein_nicht_eingetragen', 'stiftung', 'einzelunternehmen', "
    "'gbr', 'ohg', 'kg', 'gmbh', 'ug', 'gmbh_co_kg', 'sonstige'"
)
NEW_FORMS = OLD_FORMS + ", 'eg', 'ag', 'partg', 'kdoer'"


def upgrade() -> None:
    op.execute(
        f"""
        ALTER TABLE organizations DROP CONSTRAINT organizations_legal_form_check;
        ALTER TABLE organizations ADD CONSTRAINT organizations_legal_form_check
            CHECK (legal_form IN ({NEW_FORMS}));

        INSERT INTO role_permissions (org_id, role_id, permission_key)
        SELECT org_id, id, 'members.import' FROM roles WHERE key = 'vorstand' AND is_system
        ON CONFLICT DO NOTHING;
        """
    )


def downgrade() -> None:
    op.execute(
        f"""
        DELETE FROM role_permissions WHERE permission_key = 'members.import';
        ALTER TABLE organizations DROP CONSTRAINT organizations_legal_form_check;
        ALTER TABLE organizations ADD CONSTRAINT organizations_legal_form_check
            CHECK (legal_form IN ({OLD_FORMS}));
        """
    )
