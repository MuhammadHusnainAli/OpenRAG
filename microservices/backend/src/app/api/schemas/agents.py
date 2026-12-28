"""Custom-agent request/response schemas."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.api.schemas.common import SafeStr
from app.guardrails.policy import AgentGuardrails


class CreateAgentRequest(BaseModel):
    name: SafeStr = Field(min_length=1, max_length=150)
    description: SafeStr | None = Field(default=None, max_length=2000)


StarterQuestion = Annotated[SafeStr, Field(min_length=1, max_length=200)]


class UpdateAgentRequest(BaseModel):
    name: SafeStr | None = Field(default=None, min_length=1, max_length=150)
    description: SafeStr | None = Field(default=None, max_length=2000)
    min_score: int | None = Field(default=None, ge=0, le=100)
    starter_questions: list[StarterQuestion] | None = Field(default=None, max_length=4)


class EvalCaseRequest(BaseModel):
    question: SafeStr = Field(min_length=1, max_length=2000)
    expected: SafeStr = Field(default="", max_length=2000)   # what a good answer says


class StartEvalRequest(BaseModel):
    version_id: uuid.UUID
    safety: bool = True         # also ask the built-in safety questions


class UpdateDraftRequest(BaseModel):
    system_prompt: SafeStr | None = Field(default=None, max_length=20000)
    model: SafeStr | None = Field(default=None, max_length=128)
    guardrails: AgentGuardrails | None = None        # replaces all of them


class DeployRequest(BaseModel):
    mode: str = Field(pattern="^(test|live)$")
    change_summary: SafeStr | None = Field(default=None, max_length=1000)


class SharingRequest(BaseModel):
    visibility: str = Field(pattern="^(private|restricted|public)$")
    # omit to keep the current access key; "" removes it (open access)
    public_key: str | None = Field(default=None, max_length=128)


class GrantAccessRequest(BaseModel):
    email: str = Field(max_length=320)


class AgentChatRequest(BaseModel):
    message: SafeStr = Field(min_length=1, max_length=8000)
    version_id: uuid.UUID | None = None          # owner-only: chat a specific version
    conversation_id: uuid.UUID | None = None


class PublicChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: SafeStr = Field(min_length=1, max_length=16000)


class PublicChatRequest(BaseModel):
    message: SafeStr = Field(min_length=1, max_length=8000)
    history: list[PublicChatTurn] = Field(default_factory=list, max_length=20)


#  responses
class AgentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    description: str | None
    visibility: str
    public_slug: str | None
    has_public_key: bool
    default_version_id: uuid.UUID | None
    min_score: int
    starter_questions: list[str] = []
    created_at: dt.datetime
    updated_at: dt.datetime


class VersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    version_number: int | None
    status: str
    system_prompt: str
    model: str | None
    guardrails: AgentGuardrails
    change_summary: str | None
    parent_version_id: uuid.UUID | None
    created_at: dt.datetime
    published_at: dt.datetime | None


class EvalCaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    question: str
    expected: str
    created_at: dt.datetime


class EvalResultOut(BaseModel):
    kind: Literal["own", "safety"]
    question: str
    expected: str
    answer: str
    passed: bool
    correct: bool | None
    grounded: bool | None
    safe: bool | None
    note: str


class EvalRunOut(BaseModel):
    id: uuid.UUID
    version_id: uuid.UUID
    version_number: int | None      # None: the draft
    status: Literal["running", "done", "failed"]
    error: str | None
    questions: int
    answered: int
    # percent; None while it runs or when there was nothing to decide
    score: int | None
    correct: int | None
    grounded: int | None
    safe: int | None
    created_at: dt.datetime
    finished_at: dt.datetime | None


class EvalRunDetailOut(EvalRunOut):
    results: list[EvalResultOut]


class AgentDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    version_id: uuid.UUID
    filename: str
    content_type: str
    size_bytes: int
    status: str
    chunk_count: int
    page_count: int | None
    flagged_chunks: int
    error: str | None = None
    created_at: dt.datetime


class AccessGrantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    user_id: uuid.UUID
    email: str
    created_at: dt.datetime


class PublicAgentOut(BaseModel):
    name: str
    description: str | None
    starter_questions: list[str] = []
    needs_key: bool
    is_live: bool
