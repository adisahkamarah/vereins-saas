"""Request and response models of the members module."""

import re
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.classification import DataClass, classify

I, P, C = DataClass.INTERNAL, DataClass.PERSONAL, DataClass.CONTACT

Status = Literal["antrag", "aktiv", "ruhend", "beendet"]

MEMBER_NUMBER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,29}$")
PHONE_RE = re.compile(r"^[0-9 +()/.-]{3,40}$")
DE_POSTCODE_RE = re.compile(r"^\d{5}$")
EARLIEST_BIRTH_DATE = date(1900, 1, 1)

# Person fields: the audit log records only their names, never their values (decision D9).
PERSON_FIELDS = (
    "salutation",
    "first_name",
    "last_name",
    "birth_date",
    "email",
    "phone",
    "street",
    "postal_code",
    "city",
    "country",
)
# Membership fields whose values are kept in the audit log; all others by name only.
AUDIT_VALUE_FIELDS = frozenset(
    {"status", "entry_date", "exit_date", "category_id", "department_ids"}
)


# Class of every person field (decision: classification registry, increment 3.2).
PERSON_CLASSES = {
    "salutation": P,
    "first_name": P,
    "last_name": P,
    "birth_date": P,
    "email": C,
    "phone": C,
    "street": C,
    "postal_code": C,
    "city": C,
    "country": C,
}
MEMBERSHIP_INPUT_CLASSES = {
    "member_number": I,
    "category_id": I,
    "entry_date": I,
    "notes": P,  # free text about a person
}


def _clean(v):
    if isinstance(v, str):
        v = " ".join(v.split())
        return v or None
    return v


class _PersonFields(BaseModel):
    salutation: str | None = Field(default=None, max_length=30)
    birth_date: date | None = None
    email: EmailStr | None = None
    phone: str | None = None
    street: str | None = Field(default=None, max_length=200)
    postal_code: str | None = Field(default=None, max_length=20)
    city: str | None = Field(default=None, max_length=100)

    @field_validator("salutation", "phone", "street", "postal_code", "city", "email", mode="before")
    @classmethod
    def clean(cls, v):
        return _clean(v)

    @field_validator("email")
    @classmethod
    def lower(cls, v):
        return v.lower() if v else v

    @field_validator("phone")
    @classmethod
    def phone_format(cls, v):
        if v is not None and not PHONE_RE.match(v):
            raise ValueError("invalid_phone")
        return v

    @field_validator("birth_date")
    @classmethod
    def birth_date_range(cls, v):
        if v is not None and not (EARLIEST_BIRTH_DATE <= v <= date.today()):
            raise ValueError("invalid_birth_date")
        return v


def check_postcode(country: str | None, postal_code: str | None) -> None:
    if postal_code and (country or "DE") == "DE" and not DE_POSTCODE_RE.match(postal_code):
        raise ValueError("invalid_postal_code")


def check_member_number(v: str | None) -> str | None:
    if v is not None and not MEMBER_NUMBER_RE.match(v):
        raise ValueError("invalid_member_number")
    return v


@classify(**PERSON_CLASSES, **MEMBERSHIP_INPUT_CLASSES, department_ids=I, status=I)
class MemberIn(_PersonFields):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    country: str = Field(default="DE", pattern=r"^[A-Z]{2}$")
    # Empty = next free number (decision D10).
    member_number: str | None = None
    category_id: UUID | None = None
    status: Literal["antrag", "aktiv"] = "aktiv"
    entry_date: date | None = None
    notes: str | None = Field(default=None, max_length=5000)
    department_ids: list[UUID] = Field(default_factory=list, max_length=50)

    @field_validator("first_name", "last_name", "member_number", mode="before")
    @classmethod
    def clean_required(cls, v):
        return _clean(v)

    @field_validator("member_number")
    @classmethod
    def number_format(cls, v):
        return check_member_number(v)

    @model_validator(mode="after")
    def postcode(self):
        check_postcode(self.country, self.postal_code)
        return self


@classify(**PERSON_CLASSES, **MEMBERSHIP_INPUT_CLASSES, department_ids=I)
class MemberUpdateIn(_PersonFields):
    """Partial update. Status changes go through the status endpoint, not here."""

    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    member_number: str | None = None
    category_id: UUID | None = None
    entry_date: date | None = None
    notes: str | None = Field(default=None, max_length=5000)
    # Full list of departments (replaces the current ones you are allowed to see).
    department_ids: list[UUID] | None = Field(default=None, max_length=50)

    @field_validator("first_name", "last_name", "member_number", mode="before")
    @classmethod
    def clean_required(cls, v):
        return _clean(v)

    @field_validator("member_number")
    @classmethod
    def number_format(cls, v):
        return check_member_number(v)

    @model_validator(mode="after")
    def not_null_names(self):
        for f in ("first_name", "last_name", "country"):
            if f in self.model_fields_set and getattr(self, f) is None:
                raise ValueError(f"{f}_required")
        return self


@classify(status=I, effective_date=I, reason=P)
class StatusChangeIn(BaseModel):
    status: Literal["aktiv", "ruhend", "beendet"]
    # Exit date when ending (required), entry date when approving an application.
    effective_date: date | None = None
    reason: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def exit_needs_date(self):
        if self.status == "beendet" and self.effective_date is None:
            raise ValueError("exit_date_required")
        return self


@classify(id=I, name=I)
class DepartmentRef(BaseModel):
    id: UUID
    name: str


@classify(
    **PERSON_CLASSES,
    **MEMBERSHIP_INPUT_CLASSES,
    id=I,
    person_id=I,
    category_name=I,
    status=I,
    exit_date=I,
    exit_reason=P,
    departments=I,
    created_at=I,
    updated_at=I,
    archived_at=I,
)
class MemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    person_id: UUID
    member_number: str | None
    category_id: UUID | None
    category_name: str | None
    status: Status
    entry_date: date | None
    exit_date: date | None
    exit_reason: str | None
    notes: str | None
    salutation: str | None
    first_name: str
    last_name: str
    birth_date: date | None
    email: str | None
    phone: str | None
    street: str | None
    postal_code: str | None
    city: str | None
    country: str
    departments: list[DepartmentRef] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


@classify(
    id=I,
    member_number=I,
    first_name=P,
    last_name=P,
    email=C,
    city=C,
    status=I,
    category_name=I,
    entry_date=I,
    archived=I,
    department_names=I,
)
class MemberListItem(BaseModel):
    id: UUID
    member_number: str | None
    first_name: str
    last_name: str
    email: str | None
    city: str | None
    status: Status
    category_name: str | None
    entry_date: date | None
    archived: bool
    department_names: list[str] = Field(default_factory=list)


@classify(items=I, total=I, page=I, page_size=I)
class MemberPage(BaseModel):
    items: list[MemberListItem]
    total: int
    page: int
    page_size: int


@classify(name=I, description=I)
class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)

    @field_validator("name", "description", mode="before")
    @classmethod
    def clean(cls, v):
        return _clean(v)


@classify(name=I, description=I, archived=I)
class CategoryUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    archived: bool | None = None

    @field_validator("name", "description", mode="before")
    @classmethod
    def clean(cls, v):
        return _clean(v)


@classify(id=I, name=I, description=I, archived_at=I)
class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    archived_at: datetime | None
