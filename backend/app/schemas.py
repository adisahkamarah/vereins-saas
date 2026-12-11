"""Request and response models (the public API contract, exported as OpenAPI)."""

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

LegalForm = Literal[
    "ev",
    "verein_nicht_eingetragen",
    "stiftung",
    "einzelunternehmen",
    "gbr",
    "ohg",
    "kg",
    "gmbh",
    "ug",
    "gmbh_co_kg",
    "eg",
    "ag",
    "partg",
    "kdoer",
    "sonstige",
]

Module = Literal["members", "hr", "sepa", "compensation", "documents", "payroll_sandbox", "ai"]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RegisterIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=12, max_length=256)

    @field_validator("email")
    @classmethod
    def lower(cls, v: str) -> str:
        return v.lower()


class LoginIn(BaseModel):
    email: EmailStr
    password: str
    # A 6-digit authenticator code or one of the user's backup codes.
    totp_code: str | None = Field(default=None, max_length=32)


class UserOut(ORM):
    id: UUID
    email: str
    name: str
    mfa_enabled: bool
    # Only filled by GET /auth/me (unused backup codes, when 2FA is on).
    backup_codes_remaining: int | None = None


class MfaSetupOut(BaseModel):
    secret: str
    otpauth_uri: str


class MfaCodeIn(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


class MfaEnabledOut(UserOut):
    # Shown exactly once; only digests are stored.
    backup_codes: list[str]


class MfaConfirmIn(BaseModel):
    """Re-authentication for changes to the second factor: password plus a current code."""

    password: str = Field(max_length=200)
    code: str = Field(min_length=6, max_length=32)


class BackupCodesOut(BaseModel):
    backup_codes: list[str]


class OrgCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    legal_form: LegalForm
    is_nonprofit: bool = False
    # Setup questions (decision D9): they switch the members and HR modules on. Left out,
    # "has_members" takes the legal form's suggestion (the behaviour before Phase 3) and
    # "employs_people" is no: HR is never switched on by legal form alone.
    has_members: bool | None = None
    employs_people: bool | None = None
    # Explicit module list; when given it wins over the answers.
    enabled_modules: list[Module] | None = None


class OrgUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    legal_form: LegalForm | None = None
    is_nonprofit: bool | None = None
    creditor_id: str | None = Field(default=None, max_length=35)
    fiscal_year_start_month: int | None = Field(default=None, ge=1, le=12)
    has_members: bool | None = None
    employs_people: bool | None = None
    enabled_modules: list[Module] | None = None


class OrgOut(ORM):
    id: UUID
    name: str
    legal_form: str
    is_nonprofit: bool
    creditor_id: str | None
    fiscal_year_start_month: int
    enabled_modules: list[str]
    # The setup answers as given; None for organisations created before they were asked.
    has_members: bool | None = None
    employs_people: bool | None = None


class RuleValueOut(BaseModel):
    """A legal or configurable value. status "unverified" must be shown as "ungeprüft"."""

    domain: str
    key: str
    value: Any
    valid_from: date
    valid_to: date | None
    source_url: str
    note: str | None
    status: Literal["unverified", "verified"]
    verified_by: str | None
    verified_at: datetime | None


class LegalFormOut(BaseModel):
    """Labels and suggested setup answers for a legal form. Suggestions only."""

    key: str
    role_names: dict[str, str]
    department_label: str
    suggest_has_members: bool
    suggest_employs_people: bool


class MyOrgOut(BaseModel):
    org: OrgOut
    role_key: str
    role_name: str


MemberScope = Literal["all", "own_departments"]


class RoleOut(BaseModel):
    id: UUID
    key: str
    name: str
    is_system: bool
    permissions: list[str]
    member_scope: MemberScope = "all"
    hr_scope: MemberScope = "all"


class RoleCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    permissions: list[str] = Field(default_factory=list)
    member_scope: MemberScope = "all"
    hr_scope: MemberScope = "all"


class RoleUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    permissions: list[str] | None = None
    member_scope: MemberScope | None = None
    hr_scope: MemberScope | None = None


class OrgSessionOut(BaseModel):
    """What the signed-in user may do in the current organisation (drives the UI only;
    every endpoint still checks permissions on the server)."""

    org: OrgOut
    role_key: str
    role_name: str
    permissions: list[str]
    # Held through the role but inactive until the user switches 2FA on.
    mfa_pending_permissions: list[str] = []
    member_scope: str = "all"
    hr_scope: str = "all"
    # Departments whose members this user may access; None = all members.
    scope_department_ids: list[UUID] | None = None


class DashboardOut(BaseModel):
    active_users: int
    departments: int
    roles: int
    recent_activity: list["AuditEventOut"] | None


class InvitationIn(BaseModel):
    email: EmailStr
    role_key: str

    @field_validator("email")
    @classmethod
    def lower(cls, v: str) -> str:
        return v.lower()


class InvitationOut(BaseModel):
    id: UUID
    email: str
    role_key: str
    created_at: datetime
    expires_at: datetime


class TokenIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)


class InvitationPreviewOut(BaseModel):
    org_name: str
    email: str
    role_name: str
    expires_at: datetime


class InvitationAcceptedOut(BaseModel):
    org_id: UUID


class PasswordResetRequestIn(BaseModel):
    email: EmailStr


class PasswordResetConfirmIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str = Field(min_length=12, max_length=256)


class OrgUserUpdateIn(BaseModel):
    role_key: str | None = None
    status: Literal["active", "suspended"] | None = None


class OrgUserOut(BaseModel):
    """A login account's access to an organisation (not a club member)."""

    membership_id: UUID
    user_id: UUID
    email: str
    name: str
    role_key: str
    status: str
    department_ids: list[UUID] = Field(default_factory=list)


class UserDepartmentsIn(BaseModel):
    department_ids: list[UUID] = Field(max_length=200)


class DepartmentIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    parent_id: UUID | None = None


class DepartmentUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    archived: bool | None = None


class DepartmentOut(ORM):
    id: UUID
    name: str
    parent_id: UUID | None
    archived_at: datetime | None


class AuditEventOut(ORM):
    id: int
    actor_user_id: UUID | None
    entity: str
    entity_id: str | None
    action: str
    diff: dict
    at: datetime


DashboardOut.model_rebuild()
