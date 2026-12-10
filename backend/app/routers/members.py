"""Members module: membership categories and members (person + membership).

Every endpoint requires the "members" module to be switched on (checked before the
permission). Members are never hard-deleted: they are ended and then archived.

Separation (ADR-010): these endpoints only ever show persons through a membership, and
only membership data. Other relationships of a person get their own modules.
"""

from datetime import UTC, date, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError

from app import audit
from app.deps import DB, OrgContext, require
from app.models import Membership, MembershipCategory, Person
from app.permissions import Perm
from app.schemas_members import (
    AUDIT_VALUE_FIELDS,
    PERSON_FIELDS,
    CategoryIn,
    CategoryOut,
    CategoryUpdateIn,
    MemberIn,
    MemberListItem,
    MemberOut,
    MemberPage,
    MemberUpdateIn,
    StatusChangeIn,
    check_postcode,
)

MODULE = "members"
router = APIRouter(prefix="/org", tags=["members"])

READ = require(Perm.MEMBERS_READ, module=MODULE)
MANAGE = require(Perm.MEMBERS_MANAGE, module=MODULE)

# Allowed status changes. "beendet" is final; a re-entry is a new membership.
TRANSITIONS: dict[str, set[str]] = {
    "antrag": {"aktiv", "beendet"},
    "aktiv": {"ruhend", "beendet"},
    "ruhend": {"aktiv", "beendet"},
    "beendet": set(),
}


def _err(code: int, detail: str) -> HTTPException:
    return HTTPException(code, detail=detail)


# --- Categories ------------------------------------------------------------------------


@router.get("/membership-categories", response_model=list[CategoryOut])
def list_categories(
    db: DB, include_archived: bool = False, ctx: OrgContext = READ
) -> list[MembershipCategory]:
    q = select(MembershipCategory).order_by(func.lower(MembershipCategory.name))
    if not include_archived:
        q = q.where(MembershipCategory.archived_at.is_(None))
    return list(db.scalars(q))


def _name_taken(db: DB, name: str, exclude: UUID | None = None) -> bool:
    q = select(MembershipCategory.id).where(
        func.lower(MembershipCategory.name) == name.lower(),
        MembershipCategory.archived_at.is_(None),
    )
    if exclude:
        q = q.where(MembershipCategory.id != exclude)
    return db.scalar(q) is not None


@router.post(
    "/membership-categories", response_model=CategoryOut, status_code=status.HTTP_201_CREATED
)
def create_category(body: CategoryIn, db: DB, ctx: OrgContext = MANAGE) -> MembershipCategory:
    if _name_taken(db, body.name):
        raise _err(status.HTTP_409_CONFLICT, "category_exists")
    cat = MembershipCategory(org_id=ctx.org_id, name=body.name, description=body.description)
    db.add(cat)
    db.flush()
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        entity="membership_category",
        entity_id=cat.id,
        action="create",
        diff=body.model_dump(),
    )
    return cat


@router.patch("/membership-categories/{category_id}", response_model=CategoryOut)
def update_category(
    category_id: UUID, body: CategoryUpdateIn, db: DB, ctx: OrgContext = MANAGE
) -> MembershipCategory:
    cat = db.get(MembershipCategory, category_id)
    if cat is None:
        raise _err(status.HTTP_404_NOT_FOUND, "not_found")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("name") is None and "name" in changes:
        raise _err(status.HTTP_422_UNPROCESSABLE_CONTENT, "validation_error")
    before = {"name": cat.name, "description": cat.description, "archived": bool(cat.archived_at)}
    unarchive = changes.get("archived") is False and cat.archived_at is not None
    new_name = changes.get("name", cat.name)
    if ("name" in changes or unarchive) and _name_taken(db, new_name, exclude=cat.id):
        raise _err(status.HTTP_409_CONFLICT, "category_exists")
    if "name" in changes:
        cat.name = changes["name"]
    if "description" in changes:
        cat.description = changes["description"]
    if "archived" in changes:
        cat.archived_at = datetime.now(UTC) if changes["archived"] else None
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        entity="membership_category",
        entity_id=cat.id,
        action="update",
        diff={"before": before, "after": changes},
    )
    return cat


# --- Members ---------------------------------------------------------------------------


def _member_out(db: DB, m: Membership) -> MemberOut:
    p = db.get(Person, m.person_id)
    cat = db.get(MembershipCategory, m.category_id) if m.category_id else None
    return MemberOut(
        id=m.id,
        person_id=p.id,
        member_number=m.member_number,
        category_id=m.category_id,
        category_name=cat.name if cat else None,
        status=m.status,
        entry_date=m.entry_date,
        exit_date=m.exit_date,
        exit_reason=m.exit_reason,
        notes=m.notes,
        created_at=m.created_at,
        updated_at=max(m.updated_at, p.updated_at),
        archived_at=m.archived_at,
        **{f: getattr(p, f) for f in PERSON_FIELDS},
    )


def _get_membership(db: DB, member_id: UUID) -> Membership:
    m = db.get(Membership, member_id)  # row-level security: other orgs' rows are invisible
    if m is None:
        raise _err(status.HTTP_404_NOT_FOUND, "not_found")
    return m


def _active_category(db: DB, category_id: UUID) -> None:
    cat = db.get(MembershipCategory, category_id)
    if cat is None or cat.archived_at is not None:
        raise _err(status.HTTP_422_UNPROCESSABLE_CONTENT, "unknown_category")


def _lock_member_numbers(db: DB) -> None:
    # Serialises number assignment per organisation for the rest of this transaction.
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext('member_number:' || app_current_org()::text))")
    )


def next_member_number(db: DB) -> str:
    """Next free number: highest purely numeric number + 1 (decision D10)."""
    _lock_member_numbers(db)
    highest = db.scalar(
        text(
            "SELECT max(member_number::numeric) FROM memberships "
            "WHERE member_number ~ '^[0-9]{1,18}$'"
        )
    )
    return str(int(highest or 0) + 1)


def _number_taken(db: DB, number: str, exclude: UUID | None = None) -> bool:
    q = select(Membership.id).where(Membership.member_number == number)
    if exclude:
        q = q.where(Membership.id != exclude)
    return db.scalar(q) is not None


def _flush_or_conflict(db: DB) -> None:
    try:
        db.flush()
    except IntegrityError as e:
        msg = str(e.orig)
        detail = "member_number_taken" if "memberships_number_idx" in msg else "conflict"
        raise _err(status.HTTP_409_CONFLICT, detail) from None


def _audit(ctx: OrgContext, db: DB, m: Membership, action: str, diff: dict) -> None:
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        entity="member",
        entity_id=m.id,
        action=action,
        diff=diff,
    )


def _audit_diff(changed: dict[str, tuple]) -> dict:
    """Field names for everything; old and new values only for non-personal fields (D9)."""
    return {
        "changed": sorted(changed),
        "values": {
            k: {"before": b, "after": a} for k, (b, a) in changed.items() if k in AUDIT_VALUE_FIELDS
        },
    }


SortKey = Literal["name", "member_number", "entry_date", "status"]


@router.get("/members", response_model=MemberPage)
def list_members(
    db: DB,
    q: Annotated[str | None, Query(max_length=100)] = None,
    member_status: Annotated[
        list[Literal["antrag", "aktiv", "ruhend", "beendet"]] | None, Query(alias="status")
    ] = None,
    category_id: UUID | None = None,
    include_archived: bool = False,
    sort: SortKey = "name",
    order: Literal["asc", "desc"] = "asc",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    ctx: OrgContext = READ,
) -> MemberPage:
    base = (
        select(Membership, Person, MembershipCategory.name)
        .join(Person, Person.id == Membership.person_id)
        .outerjoin(MembershipCategory, MembershipCategory.id == Membership.category_id)
    )
    if not include_archived:
        base = base.where(Membership.archived_at.is_(None))
    if member_status:
        base = base.where(Membership.status.in_(member_status))
    if category_id:
        base = base.where(Membership.category_id == category_id)
    if q and q.strip():
        term = q.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        like = f"%{term}%"
        full_name = func.lower(Person.first_name + " " + Person.last_name)
        base = base.where(
            or_(
                full_name.like(like, escape="\\"),
                func.lower(Person.last_name + " " + Person.first_name).like(like, escape="\\"),
                func.coalesce(Person.email, "").like(like, escape="\\"),
                func.lower(func.coalesce(Person.city, "")).like(like, escape="\\"),
                func.lower(func.coalesce(Membership.member_number, "")).like(like, escape="\\"),
            )
        )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0

    direction = (lambda c: c.desc()) if order == "desc" else (lambda c: c.asc())
    name_cols = [func.lower(Person.last_name), func.lower(Person.first_name)]
    if sort == "member_number":
        cols = [
            direction(func.length(Membership.member_number)),
            direction(Membership.member_number),
        ]
    elif sort == "entry_date":
        cols = [direction(Membership.entry_date).nulls_last()]
    elif sort == "status":
        cols = [direction(Membership.status)]
    else:
        cols = [direction(c) for c in name_cols]
    rows = db.execute(
        base.order_by(*cols, *name_cols, Membership.id)
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    return MemberPage(
        items=[
            MemberListItem(
                id=m.id,
                member_number=m.member_number,
                first_name=p.first_name,
                last_name=p.last_name,
                email=p.email,
                city=p.city,
                status=m.status,
                category_name=cat_name,
                entry_date=m.entry_date,
                archived=m.archived_at is not None,
            )
            for m, p, cat_name in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/members/{member_id}", response_model=MemberOut)
def get_member(member_id: UUID, db: DB, ctx: OrgContext = READ) -> MemberOut:
    return _member_out(db, _get_membership(db, member_id))


@router.post("/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
def create_member(body: MemberIn, db: DB, ctx: OrgContext = MANAGE) -> MemberOut:
    if body.category_id:
        _active_category(db, body.category_id)
    if body.member_number:
        _lock_member_numbers(db)
        if _number_taken(db, body.member_number):
            raise _err(status.HTTP_409_CONFLICT, "member_number_taken")
        number = body.member_number
    else:
        number = next_member_number(db)
    entry = body.entry_date or (date.today() if body.status == "aktiv" else None)
    person = Person(
        org_id=ctx.org_id,
        created_by=ctx.user.id,
        **{f: getattr(body, f) for f in PERSON_FIELDS},
    )
    db.add(person)
    db.flush()
    m = Membership(
        org_id=ctx.org_id,
        person_id=person.id,
        member_number=number,
        category_id=body.category_id,
        status=body.status,
        entry_date=entry,
        notes=body.notes,
        created_by=ctx.user.id,
    )
    db.add(m)
    _flush_or_conflict(db)
    _audit(
        ctx,
        db,
        m,
        "create",
        {
            "fields": sorted(f for f in PERSON_FIELDS if getattr(body, f) is not None),
            "status": m.status,
            "entry_date": entry,
            "category_id": m.category_id,
        },
    )
    return _member_out(db, m)


@router.patch("/members/{member_id}", response_model=MemberOut)
def update_member(
    member_id: UUID, body: MemberUpdateIn, db: DB, ctx: OrgContext = MANAGE
) -> MemberOut:
    m = _get_membership(db, member_id)
    if m.archived_at is not None:
        raise _err(status.HTTP_409_CONFLICT, "member_archived")
    p = db.get(Person, m.person_id)
    changes = body.model_dump(exclude_unset=True)
    try:
        check_postcode(changes.get("country", p.country), changes.get("postal_code", p.postal_code))
    except ValueError:
        raise _err(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_postal_code") from None
    if changes.get("category_id") and changes["category_id"] != m.category_id:
        _active_category(db, changes["category_id"])
    if "member_number" in changes:
        if changes["member_number"] is None:
            raise _err(status.HTTP_422_UNPROCESSABLE_CONTENT, "member_number_required")
        _lock_member_numbers(db)
        if _number_taken(db, changes["member_number"], exclude=m.id):
            raise _err(status.HTTP_409_CONFLICT, "member_number_taken")
    entry = changes.get("entry_date", m.entry_date)
    if entry and m.exit_date and m.exit_date < entry:
        raise _err(status.HTTP_422_UNPROCESSABLE_CONTENT, "exit_before_entry")

    changed: dict[str, tuple] = {}
    for k, v in changes.items():
        target = p if k in PERSON_FIELDS else m
        old = getattr(target, k)
        if old != v:
            changed[k] = (old, v)
            setattr(target, k, v)
    if changed:
        now = datetime.now(UTC)
        m.updated_at = now
        p.updated_at = now
        _flush_or_conflict(db)
        _audit(ctx, db, m, "update", _audit_diff(changed))
    return _member_out(db, m)


@router.post("/members/{member_id}/status", response_model=MemberOut)
def change_status(
    member_id: UUID, body: StatusChangeIn, db: DB, ctx: OrgContext = MANAGE
) -> MemberOut:
    m = _get_membership(db, member_id)
    if m.archived_at is not None:
        raise _err(status.HTTP_409_CONFLICT, "member_archived")
    if body.status not in TRANSITIONS[m.status]:
        raise _err(status.HTTP_409_CONFLICT, "invalid_status_change")
    changed: dict[str, tuple] = {"status": (m.status, body.status)}
    if body.status == "beendet":
        if m.entry_date and body.effective_date < m.entry_date:
            raise _err(status.HTTP_422_UNPROCESSABLE_CONTENT, "exit_before_entry")
        changed["exit_date"] = (m.exit_date, body.effective_date)
        m.exit_date = body.effective_date
        if body.reason:
            changed["exit_reason"] = (m.exit_reason, body.reason)
            m.exit_reason = body.reason
    elif m.status == "antrag" and body.status == "aktiv":
        entry = body.effective_date or m.entry_date or date.today()
        if entry != m.entry_date:
            changed["entry_date"] = (m.entry_date, entry)
            m.entry_date = entry
    m.status = body.status
    m.updated_at = datetime.now(UTC)
    _flush_or_conflict(db)
    _audit(ctx, db, m, "status", _audit_diff(changed))
    return _member_out(db, m)


@router.post("/members/{member_id}/archive", response_model=MemberOut)
def archive_member(member_id: UUID, db: DB, ctx: OrgContext = MANAGE) -> MemberOut:
    m = _get_membership(db, member_id)
    if m.status != "beendet":
        raise _err(status.HTTP_409_CONFLICT, "only_ended_members_can_be_archived")
    if m.archived_at is None:
        m.archived_at = datetime.now(UTC)
        _flush_or_conflict(db)
        _audit(ctx, db, m, "archive", {})
    return _member_out(db, m)


@router.post("/members/{member_id}/unarchive", response_model=MemberOut)
def unarchive_member(member_id: UUID, db: DB, ctx: OrgContext = MANAGE) -> MemberOut:
    m = _get_membership(db, member_id)
    if m.archived_at is not None:
        m.archived_at = None
        _flush_or_conflict(db)
        _audit(ctx, db, m, "unarchive", {})
    return _member_out(db, m)
