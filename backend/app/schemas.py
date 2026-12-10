"""Request and response models (the public API contract, exported as OpenAPI)."""

from datetime import datetime
from typing import Literal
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
    "sonstige",
]

Module = Literal["members", "sepa", "compensation", "documents", "payroll_sandbox", "ai"]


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
    totp_code: str | None = None


class UserOut(ORM):
    id: UUID
    email: str
    name: str
    mfa_enabled: bool


class MfaSetupOut(BaseModel):
    secret: str
    otpauth_uri: str


class MfaCodeIn(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


class OrgCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    legal_form: LegalForm
    is_nonprofit: bool = False
    enabled_modules: list[Module] = Field(default_factory=lambda: ["members"])


class OrgUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    legal_form: LegalForm | None = None
    is_nonprofit: bool | None = None
    creditor_id: str | None = Field(default=None, max_length=35)
    fiscal_year_start_month: int | None = Field(default=None, ge=1, le=12)
    enabled_modules: list[Module] | None = None


class OrgOut(ORM):
    id: UUID
    name: str
    legal_form: str
    is_nonprofit: bool
    creditor_id: str | None
    fiscal_year_start_month: int
    enabled_modules: list[str]


class MyOrgOut(BaseModel):
    org: OrgOut
    role_key: str
    role_name: str


class RoleOut(BaseModel):
    id: UUID
    key: str
    name: str
    is_system: bool
    permissions: list[str]


class RoleCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    permissions: list[str] = Field(default_factory=list)


class RoleUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    permissions: list[str] | None = None


class OrgSessionOut(BaseModel):
    """What the signed-in user may do in the current organisation (drives the UI only;
    every endpoint still checks permissions on the server)."""

    org: OrgOut
    role_key: str
    role_name: str
    permissions: list[str]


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


class MemberUpdateIn(BaseModel):
    role_key: str | None = None
    status: Literal["active", "suspended"] | None = None


class MemberOut(BaseModel):
    membership_id: UUID
    user_id: UUID
    email: str
    name: str
    role_key: str
    status: str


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
