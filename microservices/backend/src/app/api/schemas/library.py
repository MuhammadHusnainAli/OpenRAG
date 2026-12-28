"""Library, feedback and admin schemas."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Annotated, Literal

from fastapi import Depends, Query
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.api.schemas.common import DocumentOut, SafeStr
from app.data.catalog import DocumentFilter
from app.data.models import DocStatus

Role = Literal["admin", "member"]


def document_filter(
    name: SafeStr | None = Query(default=None, max_length=200),
    file_type: str | None = Query(default=None, max_length=10),
    uploaded_from: dt.date | None = None,
    uploaded_to: dt.date | None = None,
    mine: bool = False,
    status: DocStatus | None = None,
    folder: str | None = Query(
        default=None, pattern=r"^(root|[0-9a-fA-F-]{36})$",
        description='"root" for the top level, a folder id, or leave out for everywhere',
    ),
) -> DocumentFilter:
    return DocumentFilter(
        name, file_type, uploaded_from, uploaded_to, mine, status, folder=folder
    )


FilterQuery = Annotated[DocumentFilter, Depends(document_filter)]


class LibraryDocumentOut(DocumentOut):
    user_id: uuid.UUID
    origin: Literal["upload", "correction"]
    folder_id: uuid.UUID | None = None


class MoveDocumentRequest(BaseModel):
    folder_id: uuid.UUID | None         # None: the top level


FolderName = Annotated[SafeStr, Field(min_length=1, max_length=120, pattern=r"^[^/\\]+$")]


class CreateFolderRequest(BaseModel):
    name: FolderName
    parent_id: uuid.UUID | None = None


class UpdateFolderRequest(BaseModel):
    name: FolderName | None = None
    move: bool = False                  # True: put it inside parent_id (None: the top level)
    parent_id: uuid.UUID | None = None


class FolderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    parent_id: uuid.UUID | None
    name: str
    created_by: uuid.UUID | None
    documents: int = 0                  # directly inside, not in subfolders
    created_at: dt.datetime


class LibraryUploadOut(LibraryDocumentOut):
    duplicate: bool         # the library already had this file; nothing was added


class LibraryPageOut(BaseModel):
    items: list[LibraryDocumentOut]
    next_cursor: str | None


class TotalsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    group: str | None
    documents: int
    pages: int
    without_pages: int
    passages: int
    size_bytes: int


class RetriedOut(BaseModel):
    documents: int


class FeedbackRequest(BaseModel):
    rating: Literal[-1, 1]
    comment: SafeStr | None = Field(default=None, max_length=2000)


#  admin
class OverviewOut(BaseModel):
    company: str
    library: TotalsOut
    chats: TotalsOut
    agents: TotalsOut
    by_type: list[TotalsOut]
    by_month: list[TotalsOut]
    by_status: list[TotalsOut]
    members: int
    questions_30d: int
    helpful_30d: int
    not_helpful_30d: int
    guardrails_30d: int


class MemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str
    display_name: str | None
    role: Role
    is_active: bool
    last_login_at: dt.datetime | None
    created_at: dt.datetime


class UpdateMemberRequest(BaseModel):
    role: Role | None = None
    is_active: bool | None = None


class InviteRequest(BaseModel):
    email: EmailStr
    role: Role = "member"


class InviteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str
    role: Role
    expires_at: dt.datetime


class InviteCreatedOut(InviteOut):
    link: str               # only ever returned here


class SettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    name: str
    block_prompt_attacks: bool
    mask_personal_data: bool
    check_answers: bool
    grounded_only: bool
    screen_harm: bool


class UpdateSettingsRequest(BaseModel):
    name: SafeStr | None = Field(default=None, min_length=1, max_length=150)
    block_prompt_attacks: bool | None = None
    mask_personal_data: bool | None = None
    check_answers: bool | None = None
    grounded_only: bool | None = None
    screen_harm: bool | None = None


class FeedbackItemOut(BaseModel):
    id: uuid.UUID
    rating: Literal[-1, 1]
    comment: str | None
    user: str
    question: str | None
    answer: str
    from_agent: bool        # a custom agent answered; it doesn't read the library
    correction_id: uuid.UUID | None
    created_at: dt.datetime


class CorrectionRequest(BaseModel):
    answer: SafeStr = Field(min_length=1, max_length=20000)


class GuardrailEventOut(BaseModel):
    id: uuid.UUID
    kind: str
    detail: str
    user: str | None
    created_at: dt.datetime


class CompanyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    created_at: dt.datetime
    members: int
    documents: int
    pages: int
    chunks: int
    bytes: int
    waiting: int
    failed: int
    # tokens per person; None = the server's setting, 0 = no limit
    limit_5h: int | None
    limit_24h: int | None
    limit_7d: int | None


TokenLimit = Annotated[int, Field(ge=0, le=10**15)]


class CompanyLimitsRequest(BaseModel):
    """What is left out stays; null goes back to the server's setting."""

    limit_5h: TokenLimit | None = None
    limit_24h: TokenLimit | None = None
    limit_7d: TokenLimit | None = None


class AgentQualityOut(BaseModel):
    id: uuid.UUID
    name: str
    owner: str
    visibility: str
    live_version: int | None
    min_score: int
    # the latest finished evaluation, in percent
    tested_version: int | None
    score: int | None
    correct: int | None
    grounded: int | None
    safe: int | None
    finished_at: dt.datetime | None


class PortalOut(BaseModel):
    app_url: str
    default_limits: dict[str, int]


class MemberUsageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str
    used_5h: int
    used_24h: int
    used_7d: int


class UsageReportOut(BaseModel):
    limits: dict[str, int]              # in force for this company; 0 = no limit
    members: list[MemberUsageOut]
