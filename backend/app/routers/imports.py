"""Member import: upload, mapping, validation, duplicates, preview and commit.

Until the commit, nothing here writes to persons or memberships: the file lives in
import_jobs and import_rows. The commit then creates all chosen rows in one transaction
(decision D4), after checking rules and duplicates again (decision D3: duplicates are
skipped). Raw rows stay available for the error report until the 30-day purge (D8).

Access: the "members" module must be on, the role needs members.import (decision D6), and
the role must see all members. A department-scoped role could otherwise create members
outside its own departments.
"""

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import delete, func, insert, select, text, update

from app import audit, csv_import
from app.deps import DB, OrgContext, require
from app.models import (
    Department,
    ImportJob,
    ImportRow,
    Membership,
    MembershipCategory,
    MembershipDepartment,
    Person,
)
from app.permissions import Perm
from app.routers.members import lock_member_numbers
from app.schemas_imports import (
    DuplicateOut,
    ImportJobListItem,
    ImportJobOut,
    ImportRowOut,
    ImportRowPage,
    ImportSummary,
    MappingIn,
    RowActionIn,
    RowProblem,
)
from app.schemas_members import PERSON_FIELDS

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


def _open_job(db: DB, job_id: UUID, *, lock: bool = False) -> ImportJob:
    job = _get_job(db, job_id)
    if lock:
        # Serialise mapping, selection, commit and cancel of the same import.
        job = db.get(ImportJob, job.id, with_for_update=True, populate_existing=True)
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


def _existing(db: DB) -> csv_import.Existing:
    """All memberships of the organisation (any status, archived too), keyed for matching."""
    ex = csv_import.Existing()
    rows = db.execute(
        select(
            Membership.id,
            Membership.member_number,
            Person.first_name,
            Person.last_name,
            Person.email,
            Person.birth_date,
        )
        .join(Person, Person.id == Membership.person_id)
        .order_by(Membership.created_at)
    )
    for mid, number, first, last, email, birth in rows:
        mid = str(mid)
        name = csv_import.name_key(first, last)
        if number:
            ex.numbers[number] = mid
        if email:
            ex.emails.setdefault(email, mid)
        if birth:
            ex.name_birth.setdefault((*name, birth.isoformat()), mid)
        ex.names.add(name)
    return ex


@dataclass
class Evaluated:
    row_no: int
    result: csv_import.RowResult
    duplicate: csv_import.Duplicate | None


def _evaluate(db: DB, job: ImportJob, columns: list, options: csv_import.Options) -> list:
    """Validate every row and find duplicates, against the data as it is right now."""
    lookups = _lookups(db)
    raw_rows = db.execute(
        select(ImportRow.row_no, ImportRow.raw)
        .where(ImportRow.import_id == job.id)
        .order_by(ImportRow.row_no)
    ).all()
    results = [
        (row_no, csv_import.validate_row(raw, columns, lookups, options))
        for row_no, raw in raw_rows
    ]
    dups, warns = csv_import.find_duplicates(
        [(no, r.normalized) for no, r in results], _existing(db)
    )
    out = []
    for no, r in results:
        for code in warns.get(no, []):
            r.warnings.append({"field": None, "column": None, "code": code})
        out.append(Evaluated(no, r, dups.get(no)))
    return out


def _options(job: ImportJob) -> csv_import.Options:
    return csv_import.Options(**(job.options or {}))


def _summary(db: DB, job: ImportJob) -> dict:
    counts = db.execute(
        select(
            func.count(),
            func.count().filter(func.jsonb_array_length(ImportRow.errors) == 0),
            func.count().filter(func.jsonb_array_length(ImportRow.warnings) > 0),
            func.count().filter(ImportRow.duplicate_reason.is_not(None)),
            func.count().filter(ImportRow.action == "create"),
        ).where(ImportRow.import_id == job.id)
    ).one()
    total, valid, warnings, duplicates, to_create = counts
    return ImportSummary(
        total=total,
        valid=valid,
        invalid=total - valid,
        with_warnings=warnings,
        duplicates=duplicates,
        to_create=to_create,
    ).model_dump()


def _store(db: DB, job: ImportJob, evaluated: list[Evaluated], actions: dict[int, str]) -> None:
    updates = [
        {
            "import_id": job.id,
            "row_no": e.row_no,
            "normalized": e.result.normalized,
            "errors": e.result.errors,
            "warnings": e.result.warnings,
            "duplicate_of": e.duplicate.member_id if e.duplicate else None,
            "duplicate_reason": e.duplicate.reason if e.duplicate else None,
            "duplicate_row": e.duplicate.row_no if e.duplicate else None,
            "action": actions[e.row_no],
        }
        for e in evaluated
    ]
    if updates:
        db.execute(update(ImportRow), updates)  # bulk update by primary key


def _default_action(e: Evaluated) -> str:
    return "create" if not e.result.errors and e.duplicate is None else "skip"


@router.put("/{job_id}/mapping", response_model=ImportJobOut)
def set_mapping(job_id: UUID, body: MappingIn, db: DB, ctx: OrgContext = IMPORT) -> ImportJobOut:
    """Store the column mapping, check every row and mark duplicates. Writes no members."""
    job = _open_job(db, job_id, lock=True)
    try:
        csv_import.check_mapping(body.columns, len(job.header))
    except ValueError as e:
        raise _err(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
    job.mapping = {"columns": body.columns}
    job.options = {"default_status": body.default_status, "default_country": body.default_country}
    evaluated = _evaluate(db, job, body.columns, _options(job))
    _store(db, job, evaluated, {e.row_no: _default_action(e) for e in evaluated})
    job.summary = _summary(db, job)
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


@router.post("/{job_id}/rows/action", response_model=ImportJobOut)
def set_row_action(
    job_id: UUID, body: RowActionIn, db: DB, ctx: OrgContext = IMPORT
) -> ImportJobOut:
    """Leave rows out of the import, or take them back in.

    Rows with errors and certain duplicates (same member number) can never be imported.
    Likely duplicates can be taken in on purpose, e.g. family members sharing an e-mail.
    """
    job = _open_job(db, job_id, lock=True)
    if job.status != "validated":
        raise _err(status.HTTP_409_CONFLICT, "mapping_required")
    wanted = set(body.row_nos)
    rows = db.scalars(
        select(ImportRow).where(ImportRow.import_id == job.id, ImportRow.row_no.in_(wanted))
    ).all()
    if len(rows) != len(wanted):
        raise _err(status.HTTP_422_UNPROCESSABLE_CONTENT, "unknown_row")
    if body.action == "create":
        for r in rows:
            if r.errors:
                raise _err(status.HTTP_422_UNPROCESSABLE_CONTENT, "row_has_errors")
            if r.duplicate_reason in csv_import.CERTAIN_REASONS:
                raise _err(status.HTTP_422_UNPROCESSABLE_CONTENT, "row_is_certain_duplicate")
    for r in rows:
        r.action = body.action
    db.flush()
    job.summary = _summary(db, job)
    job.updated_at = datetime.now(UTC)
    _audit(db, ctx, job, "select_rows", {"action": body.action, "rows": len(rows)})
    return _job_out(db, job)


def _final_action(e: Evaluated, stored: ImportRow) -> str:
    """Decide at commit time, on fresh data. Anything new that looks like a duplicate is
    skipped; a likely duplicate is only imported if the user chose exactly that row as it
    was shown in the preview."""
    if e.result.errors or stored.action != "create":
        return "skip"
    if e.duplicate is None:
        return "create"
    if e.duplicate.certain:
        return "skip"
    previewed = (stored.duplicate_reason, stored.duplicate_of, stored.duplicate_row)
    now = (
        e.duplicate.reason,
        UUID(e.duplicate.member_id) if e.duplicate.member_id else None,
        e.duplicate.row_no,
    )
    return "create" if previewed == now else "skip"


def _assign_numbers(db: DB, creating: list[Evaluated]) -> dict[int, str]:
    """Member numbers for rows without one: continue after the highest numeric number in
    the organisation and in this file (decision D10). Caller holds the number lock."""
    highest = db.scalar(
        text(
            "SELECT max(member_number::numeric) FROM memberships "
            "WHERE member_number ~ '^[0-9]{1,18}$'"
        )
    )
    nxt = int(highest or 0)
    for e in creating:
        number = e.result.normalized.get("member_number")
        if number and re.fullmatch(r"[0-9]{1,18}", number):
            nxt = max(nxt, int(number))
    out = {}
    for e in creating:
        if not e.result.normalized.get("member_number"):
            nxt += 1
            out[e.row_no] = str(nxt)
    return out


@router.post("/{job_id}/commit", response_model=ImportJobOut)
def commit(job_id: UUID, db: DB, ctx: OrgContext = IMPORT) -> ImportJobOut:
    """Carry out the import in this one transaction: all chosen rows become members, or,
    if anything fails, none do (decision D4). Rules and duplicates are checked again."""
    job = _open_job(db, job_id, lock=True)
    if job.status != "validated":
        raise _err(status.HTTP_409_CONFLICT, "mapping_required")
    # Same lock as manual member creation: nobody adds a member while we check and write.
    lock_member_numbers(db)
    evaluated = _evaluate(db, job, job.mapping["columns"], _options(job))
    stored = {
        r.row_no: r for r in db.scalars(select(ImportRow).where(ImportRow.import_id == job.id))
    }
    actions = {e.row_no: _final_action(e, stored[e.row_no]) for e in evaluated}
    creating = [e for e in evaluated if actions[e.row_no] == "create"]
    numbers = _assign_numbers(db, creating)

    member_ids: dict[int, UUID] = {}
    if creating:
        person_ids = db.scalars(
            insert(Person).returning(Person.id, sort_by_parameter_order=True),
            [
                {
                    "org_id": ctx.org_id,
                    "created_by": ctx.user.id,
                    "source_import_id": job.id,
                    **{
                        f: _typed(f, e.result.normalized.get(f))
                        for f in PERSON_FIELDS
                        if f != "country"
                    },
                    "country": e.result.normalized["country"],
                }
                for e in creating
            ],
        ).all()
        mids = db.scalars(
            insert(Membership).returning(Membership.id, sort_by_parameter_order=True),
            [
                {
                    "org_id": ctx.org_id,
                    "person_id": pid,
                    "member_number": e.result.normalized.get("member_number") or numbers[e.row_no],
                    "category_id": e.result.normalized.get("category_id"),
                    "status": e.result.normalized["status"],
                    "entry_date": _typed("entry_date", e.result.normalized.get("entry_date")),
                    "exit_date": _typed("exit_date", e.result.normalized.get("exit_date")),
                    "notes": e.result.normalized.get("notes"),
                    "created_by": ctx.user.id,
                }
                for e, pid in zip(creating, person_ids, strict=True)
            ],
        ).all()
        member_ids = {e.row_no: mid for e, mid in zip(creating, mids, strict=True)}
        links = [
            {"org_id": ctx.org_id, "membership_id": member_ids[e.row_no], "department_id": d}
            for e in creating
            for d in e.result.normalized.get("department_ids", [])
        ]
        if links:
            db.execute(insert(MembershipDepartment), links)
        audit.record_many(
            db,
            org_id=ctx.org_id,
            actor_user_id=ctx.user.id,
            entity="member",
            action="create",
            events=[
                (
                    member_ids[e.row_no],
                    {
                        "fields": sorted(
                            f for f in PERSON_FIELDS if e.result.normalized.get(f) is not None
                        ),
                        "status": e.result.normalized["status"],
                        "entry_date": e.result.normalized.get("entry_date"),
                        "category_id": e.result.normalized.get("category_id"),
                        "department_ids": sorted(e.result.normalized.get("department_ids", [])),
                        "import_id": str(job.id),
                    },
                )
                for e in creating
            ],
        )

    _store(db, job, evaluated, actions)
    if member_ids:
        db.execute(
            update(ImportRow),
            [
                {"import_id": job.id, "row_no": no, "result_membership_id": mid}
                for no, mid in member_ids.items()
            ],
        )
    summary = _summary(db, job)
    skipped = [e for e in evaluated if actions[e.row_no] == "skip"]
    summary.update(
        created=len(creating),
        rejected=sum(1 for e in skipped if e.result.errors),
        skipped_duplicates=sum(1 for e in skipped if not e.result.errors and e.duplicate),
        skipped_by_choice=sum(1 for e in skipped if not e.result.errors and not e.duplicate),
    )
    now = datetime.now(UTC)
    job.summary = summary
    job.status = "committed"
    job.committed_by = ctx.user.id
    job.committed_at = now
    job.updated_at = now
    _audit(db, ctx, job, "commit", {"summary": summary})
    return _job_out(db, job)


def _typed(f: str, v):
    if v is not None and f in ("birth_date", "entry_date", "exit_date"):
        return date.fromisoformat(v)
    return v


def _problems(items: list[dict]) -> list[RowProblem]:
    return [RowProblem(**p, message=csv_import.MESSAGES.get(p["code"], p["code"])) for p in items]


RowFilter = Literal["all", "valid", "invalid", "warnings", "duplicates", "create", "skip"]


@router.get("/{job_id}/rows", response_model=ImportRowPage)
def list_rows(
    job_id: UUID,
    db: DB,
    only: RowFilter = "all",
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
    elif only == "duplicates":
        q = q.where(ImportRow.duplicate_reason.is_not(None))
    elif only in ("create", "skip"):
        q = q.where(ImportRow.action == only)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(
        q.order_by(ImportRow.row_no).limit(page_size).offset((page - 1) * page_size)
    ).all()
    dup_ids = {r.duplicate_of for r in rows if r.duplicate_of}
    numbers = dict(
        db.execute(
            select(Membership.id, Membership.member_number).where(Membership.id.in_(dup_ids))
        ).all()
        if dup_ids
        else []
    )
    return ImportRowPage(
        items=[
            ImportRowOut(
                row_no=r.row_no,
                raw=list(r.raw),
                normalized=r.normalized,
                errors=_problems(r.errors),
                warnings=_problems(r.warnings),
                duplicate=DuplicateOut(
                    reason=r.duplicate_reason,
                    certain=r.duplicate_reason in csv_import.CERTAIN_REASONS,
                    message=_duplicate_text(r, numbers.get(r.duplicate_of)),
                    member_id=r.duplicate_of,
                    member_number=numbers.get(r.duplicate_of),
                    row_no=r.duplicate_row,
                )
                if r.duplicate_reason
                else None,
                action=r.action,
                member_id=r.result_membership_id,
            )
            for r in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


def _duplicate_text(r: ImportRow, member_number: str | None) -> str:
    text_ = "Duplikat: " + csv_import.DUPLICATE_TEXT[r.duplicate_reason]
    if r.duplicate_row:
        text_ += f" (Zeile {r.duplicate_row})"
    elif member_number:
        text_ += f" (Mitgliedsnummer {member_number})"
    return text_


@router.get("/{job_id}/error-report")
def error_report(job_id: UUID, db: DB, ctx: OrgContext = IMPORT) -> Response:
    """Every row that is (or was) not imported, with the reasons, as CSV for Excel.

    Cell contents are neutralised so that nothing in the file can run as a formula."""
    job = _get_job(db, job_id)
    if job.purged_at is not None:
        raise _err(status.HTTP_410_GONE, "import_purged")
    if job.status == "uploaded":
        raise _err(status.HTTP_409_CONFLICT, "mapping_required")
    rows = db.scalars(
        select(ImportRow)
        .where(ImportRow.import_id == job.id, ImportRow.action == "skip")
        .order_by(ImportRow.row_no)
    ).all()
    dup_ids = {r.duplicate_of for r in rows if r.duplicate_of}
    numbers = dict(
        db.execute(
            select(Membership.id, Membership.member_number).where(Membership.id.in_(dup_ids))
        ).all()
        if dup_ids
        else []
    )
    lines = []
    for r in rows:
        if r.errors:
            result = "Fehler"
            notes = [
                f"{job.header[p['column']]}: {csv_import.MESSAGES.get(p['code'], p['code'])}"
                if p["column"] is not None
                else csv_import.MESSAGES.get(p["code"], p["code"])
                for p in r.errors
            ]
        elif r.duplicate_reason:
            result = "Duplikat"
            notes = [_duplicate_text(r, numbers.get(r.duplicate_of))]
        else:
            result = "Ausgelassen"
            notes = ["Beim Import abgewählt"]
        raw = (list(r.raw) + [""] * len(job.header))[: len(job.header)]
        lines.append([str(r.row_no), result, " | ".join(notes), *raw])
    body = csv_import.report_csv(["Zeile", "Ergebnis", "Grund", *job.header], lines)
    stem = re.sub(r"[^A-Za-z0-9._-]", "_", job.file_name.rsplit(".", 1)[0])[:80] or "import"
    return Response(
        content=body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="fehlerbericht-{stem}.csv"'},
    )


@router.post("/{job_id}/cancel", response_model=ImportJobOut)
def cancel(job_id: UUID, db: DB, ctx: OrgContext = IMPORT) -> ImportJobOut:
    """Abandon an import. Its file content is deleted at once (data minimisation)."""
    job = _open_job(db, job_id, lock=True)
    db.execute(delete(ImportRow).where(ImportRow.import_id == job.id))
    job.status = "cancelled"
    now = datetime.now(UTC)
    job.purged_at = now
    job.updated_at = now
    _audit(db, ctx, job, "cancel", {})
    return _job_out(db, job)
