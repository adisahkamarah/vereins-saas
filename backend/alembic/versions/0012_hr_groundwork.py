"""HR groundwork part 1: setup answers, HR permissions, Personalverwaltung role, HR scope.

Additive. Existing organisations keep their modules (HR stays off); their system roles
get the new HR permission defaults, which have no effect until the HR module is on, and a
Personalverwaltung role is added. Role names are not changed for existing organisations.

Revision ID: 0012
"""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

# Defaults as in app.permissions.SYSTEM_ROLES at this revision (copied: migrations must not
# change when the application code changes later).
HR_DEFAULTS = {
    "vorstand": [
        "hr.read",
        "hr.manage",
        "hr.absences.approve",
        "hr.pay.read",
        "hr.pay.manage",
        "hr.payroll_data",
    ],
    "kassenwart": ["hr.read", "hr.pay.read"],
    "abteilungsleitung": ["hr.read", "hr.absences.approve"],
    "personalverwaltung": [
        "departments.read",
        "hr.read",
        "hr.manage",
        "hr.absences.approve",
        "hr.pay.read",
        "hr.pay.manage",
        "hr.payroll_data",
        "hr.health",
    ],
}


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE organizations ADD COLUMN has_members boolean;
        ALTER TABLE organizations ADD COLUMN employs_people boolean;

        ALTER TABLE roles ADD COLUMN hr_scope text NOT NULL DEFAULT 'all'
            CHECK (hr_scope IN ('all', 'own_departments'));
        UPDATE roles SET hr_scope = 'own_departments'
            WHERE is_system AND key = 'abteilungsleitung';

        INSERT INTO roles (org_id, key, name, is_system, member_scope, hr_scope)
        SELECT o.id, 'personalverwaltung', 'Personalverwaltung', true, 'all', 'all'
        FROM organizations o
        WHERE NOT EXISTS (
            SELECT 1 FROM roles r WHERE r.org_id = o.id AND r.key = 'personalverwaltung'
        );
        """
    )
    for role_key, perms in HR_DEFAULTS.items():
        values = ", ".join(f"('{p}')" for p in perms)
        op.execute(
            f"""
            INSERT INTO role_permissions (org_id, role_id, permission_key)
            SELECT r.org_id, r.id, p.key
            FROM roles r CROSS JOIN (VALUES {values}) AS p(key)
            WHERE r.is_system AND r.key = '{role_key}'
            ON CONFLICT DO NOTHING
            """
        )


def downgrade() -> None:
    op.execute(
        """
        DELETE FROM role_permissions WHERE permission_key LIKE 'hr.%';
        DELETE FROM role_permissions WHERE role_id IN (
            SELECT id FROM roles WHERE is_system AND key = 'personalverwaltung'
        );
        DELETE FROM roles WHERE is_system AND key = 'personalverwaltung'
            AND NOT EXISTS (SELECT 1 FROM org_memberships m WHERE m.role_id = roles.id);
        ALTER TABLE roles DROP COLUMN IF EXISTS hr_scope;
        ALTER TABLE organizations DROP COLUMN IF EXISTS employs_people;
        ALTER TABLE organizations DROP COLUMN IF EXISTS has_members;
        """
    )
