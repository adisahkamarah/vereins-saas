"""Request and response models of the member import."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.csv_import import FIELDS

ImportStatus = Literal["uploaded", "validated", "committed", "cancelled"]
Field_ = Literal[FIELDS]  # type: ignore[valid-type]


class MappingIn(BaseModel):
    # One entry per CSV column: the member field it fills, or null to ignore the column.
    columns: list[Field_ | None] = Field(max_length=60)
    default_status: Literal["aktiv", "antrag"] = "aktiv"
    default_country: str = Field(default="DE", pattern=r"^[A-Z]{2}$")


class ImportSummary(BaseModel):
    total: int
    valid: int
    invalid: int
    with_warnings: int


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


class ImportJobListItem(BaseModel):
    id: UUID
    status: ImportStatus
    file_name: str
    row_count: int
    summary: ImportSummary | None
    created_at: datetime


class RowProblem(BaseModel):
    field: str | None
    column: int | None
    code: str
    message: str


class ImportRowOut(BaseModel):
    row_no: int
    raw: list[str]
    normalized: dict | None
    errors: list[RowProblem]
    warnings: list[RowProblem]


class ImportRowPage(BaseModel):
    items: list[ImportRowOut]
    total: int
    page: int
    page_size: int
