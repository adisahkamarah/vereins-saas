"""Departments (Abteilungen) and teams as a tree."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app import audit
from app.deps import DB, OrgContext, require
from app.models import Department
from app.permissions import Perm
from app.schemas import DepartmentIn, DepartmentOut, DepartmentUpdateIn

router = APIRouter(prefix="/org/departments", tags=["departments"])


@router.get("", response_model=list[DepartmentOut])
def list_departments(
    db: DB, include_archived: bool = False, ctx: OrgContext = require(Perm.DEPARTMENTS_READ)
) -> list[Department]:
    q = select(Department).order_by(Department.name)
    if not include_archived:
        q = q.where(Department.archived_at.is_(None))
    return list(db.scalars(q).all())


@router.post("", response_model=DepartmentOut, status_code=status.HTTP_201_CREATED)
def create_department(
    body: DepartmentIn, db: DB, ctx: OrgContext = require(Perm.DEPARTMENTS_MANAGE)
) -> Department:
    if body.parent_id and db.get(Department, body.parent_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="unknown_parent")
    d = Department(org_id=ctx.org_id, name=body.name, parent_id=body.parent_id)
    db.add(d)
    db.flush()
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        entity="department",
        entity_id=d.id,
        action="create",
        diff=body.model_dump(mode="json"),
    )
    return d


@router.patch("/{department_id}", response_model=DepartmentOut)
def update_department(
    department_id: UUID,
    body: DepartmentUpdateIn,
    db: DB,
    ctx: OrgContext = require(Perm.DEPARTMENTS_MANAGE),
) -> Department:
    d = db.get(Department, department_id)
    if d is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="not_found")
    before = {"name": d.name, "archived": d.archived_at is not None}
    if body.name is not None:
        d.name = body.name
    if body.archived is not None:
        d.archived_at = datetime.now(UTC) if body.archived else None
    db.flush()
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        entity="department",
        entity_id=d.id,
        action="update",
        diff={"before": before, "after": body.model_dump(exclude_unset=True)},
    )
    return d
