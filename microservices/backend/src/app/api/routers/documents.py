"""Document upload / list / delete / re-index / search within a session."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.files import file_response
from app.api.schemas.common import DocumentOut, SearchHit, SearchRequest
from app.core.db import DB
from app.core.deps import current_user
from app.services import document_service, search_service, session_service

router = APIRouter(prefix="/api/sessions", tags=["documents"])


@router.post(
    "/{session_id}/documents", response_model=DocumentOut, status_code=status.HTTP_201_CREATED
)
async def upload_document(
    session_id: str,
    file: UploadFile = File(...),
    user=Depends(current_user),
    db: AsyncSession = DB,
):
    conv = await session_service.get_owned_or_404(db, session_id, user)
    return await document_service.upload(db, conv, user, file)


@router.get("/{session_id}/documents", response_model=list[DocumentOut])
async def list_documents(
    session_id: str, user=Depends(current_user), db: AsyncSession = DB
):
    conv = await session_service.get_owned_or_404(db, session_id, user)
    return await document_service.list_for_session(db, conv)


@router.delete(
    "/{session_id}/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_document(
    session_id: str,
    document_id: str,
    user=Depends(current_user),
    db: AsyncSession = DB,
):
    conv = await session_service.get_owned_or_404(db, session_id, user)
    await document_service.delete(db, conv, document_id, user)


@router.post(
    "/{session_id}/documents/{document_id}/reindex",
    response_model=DocumentOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def reindex_document(
    session_id: str,
    document_id: str,
    user=Depends(current_user),
    db: AsyncSession = DB,
):
    conv = await session_service.get_owned_or_404(db, session_id, user)
    return await document_service.reindex(db, conv, document_id, user)


@router.get("/{session_id}/documents/{document_id}/file", response_class=FileResponse)
async def download_document(
    session_id: str, document_id: str, user=Depends(current_user), db: AsyncSession = DB
):
    """The original upload, so a citation can be checked against its source."""
    conv = await session_service.get_owned_or_404(db, session_id, user)
    return file_response(await document_service.get_cited(db, conv, document_id, user))


@router.post("/{session_id}/search", response_model=list[SearchHit])
async def search(
    session_id: str,
    body: SearchRequest,
    user=Depends(current_user),
    db: AsyncSession = DB,
):
    """Retrieve matching passages directly, without an LLM answer."""
    conv = await session_service.get_owned_or_404(db, session_id, user)
    return await search_service.in_conversation(db, conv, body)
