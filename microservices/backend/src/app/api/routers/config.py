"""What a client needs to know about this server to render itself correctly."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.config import get_llm_config, get_settings
from app.core.deps import current_user
from app.rag.parsing import ALLOWED_TYPES
from app.services import oauth_service

router = APIRouter(prefix="/api/config", tags=["config"])


class ConfigOut(BaseModel):
    oauth_providers: list[str]
    email_verification: bool
    upload_extensions: list[str]
    max_upload_mb: int
    max_files: int


class ModelsOut(BaseModel):
    default: str
    allowed: list[str]          # empty => any model with the prefix below
    provider: str


@router.get("", response_model=ConfigOut)
async def get_config():
    settings = get_settings()
    return ConfigOut(
        oauth_providers=[
            p for p in ("google", "microsoft", "github") if oauth_service.is_enabled(p)
        ],
        email_verification=settings.require_email_verification,
        upload_extensions=sorted(ALLOWED_TYPES),
        max_upload_mb=settings.max_upload_mb,
        max_files=settings.max_files_per_session,
    )


@router.get("/models", response_model=ModelsOut)
async def get_models(_user=Depends(current_user)):
    default = get_llm_config().llm.model
    return ModelsOut(
        default=default,
        allowed=sorted(get_settings().allowed_agent_models),
        provider=default.split("/", 1)[0] if "/" in default else "openai",
    )
