"""Permission keys and the system roles seeded into every new organisation.

Department-scoped permissions ("only my department") are planned for phase 2, when
members and engagements are linked to departments.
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


ALL = frozenset(Perm)

# key -> (German display name, permissions)
SYSTEM_ROLES: dict[str, tuple[str, frozenset[Perm]]] = {
    "vorstand": ("Vorstand", ALL),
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
            }
        ),
    ),
    "mitarbeiter": ("Mitarbeiter", frozenset({Perm.DEPARTMENTS_READ})),
}

OWNER_ROLE = "vorstand"
