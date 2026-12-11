"""Request and response models of the member import."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.classification import DataClass, classify
from app.csv_import import FIELDS

I, P = DataClass.INTERNAL, DataClass.PERSONAL

ImportStatus = Literal["uploaded", "validated", "committed", "cancelled"]
Field_ = Literal[FIELDS]  # type: ignore[valid-type]


@classify(columns=I, default_status=I, default_country=I)
class MappingIn(BaseModel):
    # One entry per CSV column: the member field it fills, or null to ignore the column.
    columns: list[Field_ | None] = Field(max_length=60)
    default_status: Literal["aktiv", "antrag"] = "aktiv"
    default_country: str = Field(default="DE", pattern=r"^[A-Z]{2}$")


@classify(
    total=I,
    valid=I,
    invalid=I,
    with_warnings=I,
    duplicates=I,
    to_create=I,
    created=I,
    skipped_duplicates=I,
    skipped_by_choice=I,
    rejected=I,
)
class ImportSummary(BaseModel):
    total: int
    valid: int
    invalid: int
    with_warnings: int
    duplicates: int = 0
    to_create: int = 0
    # After the import was carried out:
    created: int | None = None
    skipped_duplicates: int | None = None
    skipped_by_choice: int | None = None
    rejected: int | None = None


@classify(row_nos=I, action=I)
class RowActionIn(BaseModel):
    row_nos: list[int] = Field(min_length=1, max_length=5000)
    action: Literal["create", "skip"]


# The CSV header and sample rows are uploaded person data: personal (they may hold any column).
@classify(
    id=I,
    kind=I,
    status=I,
    file_name=I,
    file_size=I,
    encoding=I,
    delimiter=I,
    header=P,
    row_count=I,
    suggested_mapping=I,
    mapping=I,
    options=I,
    summary=I,
    sample=P,
    created_at=I,
    purge_after=I,
    purged=I,
)
class ImportJobOut(BaseModel):
    id: UUID
    kind: str
    status: ImportStatus
    file_name: str
    file_size: int
    encoding: str
    delimiter: str
    header: list[str]
    row_count: int
    suggested_mapping: list[str | None]
    mapping: list[str | None] | None
    options: dict | None
    summary: ImportSummary | None
    sample: list[list[str]]
    created_at: datetime
    purge_after: datetime
    purged: bool


@classify(id=I, status=I, file_name=I, row_count=I, summary=I, created_at=I)
class ImportJobListItem(BaseModel):
    id: UUID
    status: ImportStatus
    file_name: str
    row_count: int
    summary: ImportSummary | None
    created_at: datetime


@classify(field=I, column=I, code=I, message=I)
class RowProblem(BaseModel):
    field: str | None
    column: int | None
    code: str
    message: str


@classify(reason=I, certain=I, message=P, member_id=I, member_number=I, row_no=I)
class DuplicateOut(BaseModel):
    reason: str
    certain: bool
    message: str
    member_id: UUID | None
    member_number: str | None
    row_no: int | None


@classify(
    row_no=I,
    raw=P,
    normalized=P,
    errors=I,
    warnings=I,
    duplicate=I,
    action=I,
    member_id=I,
)
class ImportRowOut(BaseModel):
    row_no: int
    raw: list[str]
    normalized: dict | None
    errors: list[RowProblem]
    warnings: list[RowProblem]
    duplicate: DuplicateOut | None
    action: Literal["create", "skip"] | None
    member_id: UUID | None


@classify(items=I, total=I, page=I, page_size=I)
class ImportRowPage(BaseModel):
    items: list[ImportRowOut]
    total: int
    page: int
    page_size: int
