"""Shared response schemas (user, session, document, chat)."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field


def _storable(value: str) -> str:
    if "\x00" in value:  # Postgres text can't hold NUL; reject here instead of a 500
        raise ValueError("must not contain NUL characters")
    return value


SafeStr = Annotated[str, AfterValidator(_storable)]


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str
    display_name: str | None
    avatar_url: str | None = None
    email_verified: bool
    role: Literal["admin", "member"]
    company: str
    is_superuser: bool          # operates the server
    created_at: dt.datetime


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    agent_id: uuid.UUID | None = None           # set when it is a chat with an agent
    created_at: dt.datetime
    updated_at: dt.datetime


class CreateSessionRequest(BaseModel):
    title: SafeStr | None = Field(default=None, max_length=200)


class RenameSessionRequest(BaseModel):
    title: SafeStr = Field(min_length=1, max_length=200)


class FeedbackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    rating: Literal[-1, 1]
    comment: str | None


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    role: str
    content: str
    citations: list | None = None
    steps: list | None = None
    complete: bool = True
    grounding: dict | None = None       # {status, note}
    feedback: FeedbackOut | None = None
    created_at: dt.datetime


class SessionDetailOut(SessionOut):
    messages: list[MessageOut]


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    filename: str
    content_type: str
    size_bytes: int
    status: str
    chunk_count: int
    page_count: int | None
    flagged_chunks: int                 # passages that try to give the AI orders
    error: str | None = None
    created_at: dt.datetime


class ChatRequest(BaseModel):
    message: SafeStr = Field(min_length=1, max_length=8000)
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)


class SearchRequest(BaseModel):
    query: SafeStr = Field(min_length=1, max_length=2000)
    search_type: Literal["hybrid", "dense", "sparse"] = "hybrid"
    top_k: int = Field(default=8, ge=1, le=20)
    file_type: str | None = Field(default=None, max_length=10)
    uploaded_from: dt.date | None = None
    uploaded_to: dt.date | None = None
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)


class SearchHit(BaseModel):
    document_id: uuid.UUID
    chunk_index: int
    source: str
    section: str | None
    page: int | None
    score: float
    text: str


class WindowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    name: Literal["5h", "24h", "7d"]
    used: int
    limit: int                          # 0 = no limit
    frees_at: dt.datetime | None        # set while the limit is reached


class UsageOut(BaseModel):
    windows: list[WindowOut]
