"""Custom-agent request/response schemas."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.api.schemas.common import SafeStr
from app.guardrails.policy import AgentGuardrails


class CreateAgentRequest(BaseModel):
    name: SafeStr = Field(min_length=1, max_length=150)
    description: SafeStr | None = Field(default=None, max_length=2000)


class UpdateAgentRequest(BaseModel):
    name: SafeStr | None = Field(default=None, min_length=1, max_length=150)
    description: SafeStr | None = Field(default=None, max_length=2000)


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
    needs_key: bool
    is_live: bool
