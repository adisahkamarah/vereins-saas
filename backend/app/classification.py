"""Data classification: every field of every member and HR API model carries one class.

The class is enforced, not descriptive:
- `classify` attaches a class to every field of a model and fails at import if one is
  missing or unknown. The class shows in the OpenAPI schema as `x-data-class`.
- POLICY says which permission each class needs. `present` / `present_many` are the one
  place that applies it: they withhold (set to null) every field the user may not see and
  write the audit entry for reads of audited classes, so no endpoint can forget either.
- `check_registry` is run by the test suite (CI): protected fields must be optional (so they
  can be withheld) and must name an encrypted storage column known to key rotation.

Classes personal and contact need no permission beyond the endpoint's own (for example
members.read); they exist so exports, GDPR access requests and the AI layer can tell them
apart later.
"""

import copy
from collections.abc import Iterable
from enum import StrEnum
from types import NoneType, UnionType
from typing import Any, Union, get_args, get_origin

from fastapi import HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import audit
from app.deps import OrgContext
from app.permissions import Perm


class DataClass(StrEnum):
    INTERNAL = "internal"  # ids, status, dates of records, counts
    PERSONAL = "personal"  # names, birth date, notes about a person
    CONTACT = "contact"  # e-mail, phone, address
    PAY = "pay"  # salary, hourly rate, allowances
    PAYROLL_ID = "payroll_id"  # tax ID, social-insurance number, IBAN, church tax
    SPECIAL = "special"  # special categories (GDPR Art. 9), e.g. health


# Class -> permission needed to see a field of that class (None: the endpoint's own).
POLICY: dict[DataClass, Perm | None] = {
    DataClass.INTERNAL: None,
    DataClass.PERSONAL: None,
    DataClass.CONTACT: None,
    DataClass.PAY: Perm.HR_PAY_READ,
    DataClass.PAYROLL_ID: Perm.HR_PAYROLL_DATA,
    DataClass.SPECIAL: Perm.HR_HEALTH,
}
# Reads of these are audited (field names and record ids, never values), stored encrypted.
PROTECTED: frozenset[DataClass] = frozenset(c for c, p in POLICY.items() if p is not None)

SCHEMA_KEY = "x-data-class"
SOURCE_KEY = "x-stored-in"

# Every classified model, for the CI check.
REGISTRY: dict[type[BaseModel], dict[str, DataClass]] = {}


def classify(sources: dict[str, str] | None = None, /, **classes: DataClass) -> Any:
    """Class decorator: `@classify(id=INTERNAL, first_name=PERSONAL, ...)`.

    Every field must be named, none more. Protected fields also need their storage column:
    `@classify({"amount": "employment_pay.amount_enc"}, amount=PAY, ...)`.
    """
    sources = sources or {}

    def apply(cls: type[BaseModel]) -> type[BaseModel]:
        fields = set(cls.model_fields)
        missing, unknown = fields - set(classes), set(classes) - fields
        if missing or unknown:
            raise TypeError(
                f"{cls.__name__}: unclassified fields {sorted(missing)}, "
                f"unknown fields {sorted(unknown)}"
            )
        if set(sources) - fields:
            raise TypeError(f"{cls.__name__}: sources for unknown fields")
        for name, data_class in classes.items():
            # A copy, so a parent model sharing the field keeps its own class.
            info = copy.copy(cls.model_fields[name])
            extra = dict(info.json_schema_extra or {})  # type: ignore[arg-type]
            extra[SCHEMA_KEY] = DataClass(data_class).value
            if name in sources:
                extra[SOURCE_KEY] = sources[name]
            info.json_schema_extra = extra
            cls.__pydantic_fields__[name] = info
        cls.model_rebuild(force=True)
        REGISTRY[cls] = {k: DataClass(v) for k, v in classes.items()}
        return cls

    return apply


def classes_of(model: type[BaseModel]) -> dict[str, DataClass]:
    try:
        return REGISTRY[model]
    except KeyError:
        raise TypeError(f"{model.__name__} is not classified") from None


def allowed(ctx: OrgContext, data_class: DataClass) -> bool:
    perm = POLICY[data_class]
    return perm is None or perm.value in ctx.permissions  # effective: 2FA-pending is missing


def require_class(ctx: OrgContext, data_class: DataClass) -> None:
    """For endpoints whose main data is a protected class: refuse instead of withholding."""
    if not allowed(ctx, data_class):
        perm = POLICY[data_class]
        detail = (
            f"mfa_required_for:{perm.value}"
            if perm is not None and ctx.needs_mfa_for(perm)
            else f"missing_permission:{perm.value if perm else data_class.value}"
        )
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=detail)


def present_many(
    db: Session,
    ctx: OrgContext,
    model: type[BaseModel],
    items: Iterable[BaseModel | dict[str, Any]],
    *,
    entity: str,
) -> list[BaseModel]:
    """Withhold what the user may not see; audit reads of protected fields.

    Items are model instances or dicts. Withheld fields are set to null. One audit entry
    names the protected fields shown and the record ids (field `id`), never the values.
    """
    classes = classes_of(model)
    hidden = {f for f, c in classes.items() if not allowed(ctx, c)}
    shown_protected = sorted(f for f, c in classes.items() if c in PROTECTED and f not in hidden)
    out: list[BaseModel] = []
    ids: list[str] = []
    for item in items:
        data = item.model_dump() if isinstance(item, BaseModel) else dict(item)
        for f in hidden:
            data[f] = None
        obj = model.model_validate(data)
        out.append(obj)
        if shown_protected and any(getattr(obj, f) is not None for f in shown_protected):
            ids.append(str(getattr(obj, "id", "")))
    if ids:
        audit.record(
            db,
            org_id=ctx.org_id,
            actor_user_id=ctx.user.id,
            entity=entity,
            entity_id=ids[0] if len(ids) == 1 else None,
            action="view",
            diff={"fields": shown_protected, "ids": ids},
        )
    return out


def present(
    db: Session, ctx: OrgContext, model: type[BaseModel], item: BaseModel | dict, *, entity: str
) -> BaseModel:
    return present_many(db, ctx, model, [item], entity=entity)[0]


def _optional(annotation: Any) -> bool:
    return get_origin(annotation) in (Union, UnionType) and NoneType in get_args(annotation)


def check_registry(
    models: Iterable[type[BaseModel]], encrypted_columns: frozenset[str]
) -> list[str]:
    """Problems that must fail CI: protected fields that could not be withheld or that are
    not stored in an encrypted, rotatable column."""
    problems = []
    for model in models:
        for name, data_class in classes_of(model).items():
            if data_class not in PROTECTED:
                continue
            field = model.model_fields[name]
            where = f"{model.__name__}.{name} ({data_class.value})"
            if not _optional(field.annotation) or field.is_required():
                problems.append(f"{where}: must be optional with a default, to be withheld")
            source = (field.json_schema_extra or {}).get(SOURCE_KEY)  # type: ignore[union-attr]
            if source not in encrypted_columns:
                problems.append(f"{where}: stored in {source!r}, not an encrypted column")
    return problems
