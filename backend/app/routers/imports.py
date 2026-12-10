"""Member import, part 1: upload, mapping, validation and preview (Phase 2.4).

Nothing here writes to persons or memberships: the file lives in import_jobs and
import_rows until a later commit step (increment 2.5) turns checked rows into members.

Access: the "members" module must be on, the role needs members.import (decision D6), and
the role must see all members. A department-scoped role could otherwise create members
outside its own departments.
"""

import hashlib
import re
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import delete, func, select, update

from app import audit, csv_import
from app.deps import DB, OrgContext, require
from app.models import Department, ImportJob, ImportRow, MembershipCategory
from app.permissions import Perm
from app.schemas_imports import (
    ImportJobListItem,
    ImportJobOut,
    ImportRowOut,
    ImportRowPage,
    ImportSummary,
    MappingIn,
    RowProblem,
)

MODULE = "members"
router = APIRouter(prefix="/org/imports", tags=["imports"])

_PERM = require(Perm.MEMBERS_IMPORT, module=MODULE)


def _full_scope(ctx: OrgContext = _PERM) -> OrgContext:
    if ctx.member_scope != "all":
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="import_requires_all_members_scope")
    return ctx


IMPORT = Depends(_full_scope)
SAMPLE_ROWS = 5


def _err(code: int, detail: str) -> HTTPException:
    return HTTPException(code, detail=detail)


async def read_upload(request: Request) -> bytes:
    """Read the raw request body, stopping as soon as it exceeds the size limit."""
    limit = csv_import.MAX_FILE_BYTES
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise _err(status.HTTP_413_CONTENT_TOO_LARGE, "file_too_large")
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise _err(status.HTTP_413_CONTENT_TOO_LARGE, "file_too_large")
        chunks.append(chunk)
    return b"".join(chunks)


def _clean_file_name(name: str) -> str:
    name = re.split(r"[\\/]", name)[-1]
    name = "".join(ch for ch in name if ch.isprintable()).strip()
    if not name or len(name) > 255 or not name.lower().endswith(".csv"):
        raise _err(status.HTTP_422_UNPROCESSABLE_CONTENT, "csv_file_required")
    return name


def _get_job(db: DB, job_id: UUID) -> ImportJob:
    job = db.get(ImportJob, job_id)  # row-level security: other orgs' jobs are invisible
    if job is None or job.kind != "members":
        raise _err(status.HTTP_404_NOT_FOUND, "not_found")
    return job


def _open_job(db: DB, job_id: UUID) -> ImportJob:
    job = _get_job(db, job_id)
    if job.status not in ("uploaded", "validated") or job.purged_at is not None:
        raise _err(status.HTTP_409_CONFLICT, "import_closed")
    return job


def _job_out(db: DB, job: ImportJob) -> ImportJobOut:
    sample = db.scalars(
        select(ImportRow.raw)
        .where(ImportRow.import_id == job.id)
        .order_by(ImportRow.row_no)
        .limit(SAMPLE_ROWS)
    ).all()
    return ImportJobOut(
        id=job.id,
        kind=job.kind,
        status=job.status,
        file_name=job.file_name,
        file_size=job.file_size,
        encoding=job.encoding,
        delimiter=job.delimiter,
        header=job.header,
        row_count=job.row_count,
        suggested_mapping=csv_import.suggest_mapping(job.header),
        mapping=(job.mapping or {}).get("columns"),
        options=job.options,
        summary=job.summary,
        sample=[list(r) for r in sample],
        created_at=job.created_at,
        purge_after=job.purge_after,
        purged=job.purged_at is not None,
    )


def _audit(db: DB, ctx: OrgContext, job: ImportJob, action: str, diff: dict) -> None:
    audit.record(
        db,
        org_id=ctx.org_id,
        actor_user_id=ctx.user.id,
        entity="import",
        entity_id=job.id,
        action=action,
        diff=diff,
    )


@router.post("", response_model=ImportJobOut, status_code=status.HTTP_201_CREATED)
def upload(
    db: DB,
    file_name: Annotated[str, Query(min_length=1, max_length=300)],
    ctx: OrgContext = IMPORT,
    data: bytes = Depends(read_upload),
) -> ImportJobOut:
    name = _clean_file_name(file_name)
    try:
        parsed = csv_import.parse(data)
    except csv_import.ImportFileError as e:
        code = (
            status.HTTP_413_CONTENT_TOO_LARGE
            if str(e) in ("file_too_large", "too_many_rows")
            else status.HTTP_422_UNPROCESSABLE_CONTENT
        )
        raise _err(code, str(e)) from None
    job = ImportJob(
        org_id=ctx.org_id,
        kind="members",
        status="uploaded",
        file_name=name,
        file_sha256=hashlib.sha256(data).hexdigest(),
        file_size=len(data),
        encoding=parsed.encoding,
        delimiter=parsed.delimiter,
        header=parsed.header,
        row_count=len(parsed.rows),
        created_by=ctx.user.id,
    )
    db.add(job)
    db.flush()
    db.execute(
        ImportRow.__table__.insert(),
        [
            {"org_id": ctx.org_id, "import_id": job.id, "row_no": line, "raw": cells}
            for line, cells in parsed.rows
        ],
    )
    _audit(
        db,
        ctx,
        job,
        "upload",
        {
            "rows": job.row_count,
            "columns": len(job.header),
            "encoding": job.encoding,
            "size": job.file_size,
        },
    )
    db.refresh(job)
    return _job_out(db, job)


@router.get("", response_model=list[ImportJobListItem])
def list_imports(db: DB, ctx: OrgContext = IMPORT) -> list[ImportJobListItem]:
    jobs = db.scalars(
        select(ImportJob)
        .where(ImportJob.kind == "members")
        .order_by(ImportJob.created_at.desc())
        .limit(100)
    )
    return [
        ImportJobListItem(
            id=j.id,
            status=j.status,
            file_name=j.file_name,
            row_count=j.row_count,
            summary=j.summary,
            created_at=j.created_at,
        )
        for j in jobs
    ]


@router.get("/{job_id}", response_model=ImportJobOut)
def get_import(job_id: UUID, db: DB, ctx: OrgContext = IMPORT) -> ImportJobOut:
    return _job_out(db, _get_job(db, job_id))


def _lookups(db: DB) -> csv_import.Lookups:
    lk = csv_import.Lookups()
    for cid, name in db.execute(
        select(MembershipCategory.id, MembershipCategory.name).where(
            MembershipCategory.archived_at.is_(None)
        )
    ):
        lk.categories[name.lower()] = str(cid)
    for did, name in db.execute(
        select(Department.id, Department.name).where(Department.archived_at.is_(None))
    ):
        lk.departments.setdefault(" ".join(name.split()).lower(), []).append(str(did))
    return lk


@router.put("/{job_id}/mapping", response_model=ImportJobOut)
def set_mapping(job_id: UUID, body: MappingIn, db: DB, ctx: OrgContext = IMPORT) -> ImportJobOut:
    """Store the column mapping and check every row. Writes no member data."""
    job = _open_job(db, job_id)
    db.execute(select(ImportJob.id).where(ImportJob.id == job.id).with_for_update())
    try:
        csv_import.check_mapping(body.columns, len(job.header))
    except ValueError as e:
        raise _err(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
    lookups = _lookups(db)
    options = csv_import.Options(
        default_status=body.default_status, default_country=body.default_country
    )
    rows = db.execute(
        select(ImportRow.row_no, ImportRow.raw).where(ImportRow.import_id == job.id)
    ).all()
    updates = []
    valid = with_warnings = 0
    for row_no, raw in rows:
        r = csv_import.validate_row(raw, body.columns, lookups, options)
        valid += not r.errors
        with_warnings += bool(r.warnings)
        updates.append(
            {
                "import_id": job.id,
                "row_no": row_no,
                "normalized": r.normalized,
                "errors": r.errors,
                "warnings": r.warnings,
            }
        )
    if updates:
        db.execute(update(ImportRow), updates)  # bulk update by primary key
    summary = ImportSummary(
        total=len(rows), valid=valid, invalid=len(rows) - valid, with_warnings=with_warnings
    )
    job.mapping = {"columns": body.columns}
    job.options = {"default_status": body.default_status, "default_country": body.default_country}
    job.summary = summary.model_dump()
    job.status = "validated"
    job.updated_at = datetime.now(UTC)
    _audit(
        db,
        ctx,
        job,
        "validate",
        {"mapping": body.columns, "options": job.options, "summary": job.summary},
    )
    return _job_out(db, job)


def _problems(items: list[dict]) -> list[RowProblem]:
    return [RowProblem(**p, message=csv_import.MESSAGES.get(p["code"], p["code"])) for p in items]


@router.get("/{job_id}/rows", response_model=ImportRowPage)
def list_rows(
    job_id: UUID,
    db: DB,
    only: Literal["all", "valid", "invalid", "warnings"] = "all",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
    ctx: OrgContext = IMPORT,
) -> ImportRowPage:
    job = _get_job(db, job_id)
    q = select(ImportRow).where(ImportRow.import_id == job.id)
    if only != "all" and job.status == "uploaded":
        raise _err(status.HTTP_409_CONFLICT, "mapping_required")
    if only == "valid":
        q = q.where(func.jsonb_array_length(ImportRow.errors) == 0)
    elif only == "invalid":
        q = q.where(func.jsonb_array_length(ImportRow.errors) > 0)
    elif only == "warnings":
        q = q.where(func.jsonb_array_length(ImportRow.warnings) > 0)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(
        q.order_by(ImportRow.row_no).limit(page_size).offset((page - 1) * page_size)
    ).all()
    return ImportRowPage(
        items=[
            ImportRowOut(
                row_no=r.row_no,
                raw=list(r.raw),
                normalized=r.normalized,
                errors=_problems(r.errors),
                warnings=_problems(r.warnings),
            )
            for r in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/{job_id}/cancel", response_model=ImportJobOut)
def cancel(job_id: UUID, db: DB, ctx: OrgContext = IMPORT) -> ImportJobOut:
    """Abandon an import. Its file content is deleted at once (data minimisation)."""
    job = _open_job(db, job_id)
    db.execute(delete(ImportRow).where(ImportRow.import_id == job.id))
    job.status = "cancelled"
    now = datetime.now(UTC)
    job.purged_at = now
    job.updated_at = now
    _audit(db, ctx, job, "cancel", {})
    return _job_out(db, job)
