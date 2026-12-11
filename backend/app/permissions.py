"""Permission keys and the system roles seeded into every new organisation.

Department scoping ("only my departments") is a property of the role, see
SYSTEM_ROLE_MEMBER_SCOPE and roles.member_scope.
"""

from enum import StrEnum


class Perm(StrEnum):
    ORG_MANAGE = "org.manage"
    USERS_MANAGE = "users.manage"
    ROLES_READ = "roles.read"
    ROLES_MANAGE = "roles.manage"
    DEPARTMENTS_READ = "departments.read"
    DEPARTMENTS_MANAGE = "departments.manage"
    AUDIT_READ = "audit.read"
    MEMBERS_READ = "members.read"
    MEMBERS_MANAGE = "members.manage"
    MEMBERS_IMPORT = "members.import"
    FINANCE_READ = "finance.read"
    FINANCE_MANAGE = "finance.manage"
    COMPENSATION_READ = "compensation.read"
    COMPENSATION_MANAGE = "compensation.manage"
    DOCUMENTS_READ = "documents.read"
    DOCUMENTS_MANAGE = "documents.manage"
    # HR (Phase 3). hr.manage grants no pay, payroll identifiers or health data: each has
    # its own permission (decision D5).
    HR_READ = "hr.read"
    HR_MANAGE = "hr.manage"
    HR_ABSENCES_APPROVE = "hr.absences.approve"
    HR_PAY_READ = "hr.pay.read"
    HR_PAY_MANAGE = "hr.pay.manage"
    HR_PAYROLL_DATA = "hr.payroll_data"
    HR_HEALTH = "hr.health"


ALL = frozenset(Perm)

# Permissions that only take effect for users with 2FA switched on (decision D6). A role may
# hold them, but without 2FA the backend treats them as missing.
MFA_REQUIRED: frozenset[Perm] = frozenset(
    {Perm.HR_PAY_READ, Perm.HR_PAY_MANAGE, Perm.HR_PAYROLL_DATA, Perm.HR_HEALTH}
)

# Never in a default role: the owner role hands it out explicitly (proposal, access table).
# Users with org.manage may grant these without holding them; everything else can only be
# granted by someone who holds it.
EXPLICIT_GRANT: frozenset[Perm] = frozenset({Perm.HR_HEALTH})

# Modules whose data a permission opens. Department scope is set per module on each role.
SCOPED_MODULES = ("members", "hr")


def module_of(permission: str) -> str | None:
    prefix = permission.split(".", 1)[0]
    return prefix if prefix in SCOPED_MODULES else None


# key -> (German display name, permissions)
SYSTEM_ROLES: dict[str, tuple[str, frozenset[Perm]]] = {
    # Health data is never part of a default: it is granted explicitly (proposal, access table).
    "vorstand": ("Vorstand", ALL - {Perm.HR_HEALTH}),
    "kassenwart": (
        "Kassenwart",
        frozenset(
            {
                Perm.ROLES_READ,
                Perm.DEPARTMENTS_READ,
                Perm.AUDIT_READ,
                Perm.MEMBERS_READ,
                Perm.MEMBERS_MANAGE,
                Perm.FINANCE_READ,
                Perm.FINANCE_MANAGE,
                Perm.COMPENSATION_READ,
                Perm.COMPENSATION_MANAGE,
                Perm.DOCUMENTS_READ,
                Perm.HR_READ,
                Perm.HR_PAY_READ,
            }
        ),
    ),
    "abteilungsleitung": (
        "Abteilungsleitung",
        frozenset(
            {
                Perm.DEPARTMENTS_READ,
                Perm.MEMBERS_READ,
                Perm.COMPENSATION_READ,
                Perm.DOCUMENTS_READ,
                Perm.HR_READ,
                Perm.HR_ABSENCES_APPROVE,
            }
        ),
    ),
    "mitarbeiter": ("Mitarbeiter", frozenset({Perm.DEPARTMENTS_READ})),
    "personalverwaltung": (
        "Personalverwaltung",
        frozenset(
            {
                Perm.DEPARTMENTS_READ,
                Perm.HR_READ,
                Perm.HR_MANAGE,
                Perm.HR_ABSENCES_APPROVE,
                Perm.HR_PAY_READ,
                Perm.HR_PAY_MANAGE,
                Perm.HR_PAYROLL_DATA,
                Perm.HR_HEALTH,
            }
        ),
    ),
}

OWNER_ROLE = "vorstand"

# Which members / employees a role may see and change: all, or only those in the user's
# departments (and their sub-departments). Set per module (decision D5). Seeded per system
# role; custom roles choose.
SYSTEM_ROLE_MEMBER_SCOPE: dict[str, str] = {"abteilungsleitung": "own_departments"}
SYSTEM_ROLE_HR_SCOPE: dict[str, str] = {"abteilungsleitung": "own_departments"}
