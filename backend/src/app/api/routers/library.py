"""The company library, and ratings on answers."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.files import file_response
from app.api.schemas.common import FeedbackOut, SearchHit, SearchRequest
from app.api.schemas.library import (
    FeedbackRequest,
    FilterQuery,
    LibraryDocumentOut,
    LibraryPageOut,
    LibraryUploadOut,
    RetriedOut,
    TotalsOut,
)
from app.core.db import DB
from app.core.deps import company_admin, current_user
from app.data.repositories import library as library_repo
from app.services import feedback_service, library_service, search_service

router = APIRouter(prefix="/api/library", tags=["library"])
feedback_router = APIRouter(prefix="/api/messages", tags=["feedback"])


@router.get("", response_model=LibraryPageOut)
async def list_documents(
    flt: FilterQuery,
    cursor: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=200),
    user=Depends(current_user),
    db: AsyncSession = DB,
):
    items, next_cursor = await library_service.page(db, user, flt, cursor, limit)
    return {"items": items, "next_cursor": next_cursor}


@router.post("", response_model=LibraryUploadOut, status_code=status.HTTP_201_CREATED)
async def upload(
    response: Response,
    file: UploadFile = File(...),
    user=Depends(current_user),
    db: AsyncSession = DB,
):
    """201 for a new file, 200 when the library already has it."""
    doc, created = await library_service.upload(db, user, file)
    if not created:
        response.status_code = status.HTTP_200_OK
    out = LibraryDocumentOut.model_validate(doc)
    return LibraryUploadOut(**out.model_dump(), duplicate=not created)


@router.get("/summary", response_model=list[TotalsOut])
async def summary(_user=Depends(current_user), db: AsyncSession = DB):
    """Totals per status; also the progress of an import."""
    return await library_service.summary(db)


@router.post("/search", response_model=list[SearchHit])
async def search(body: SearchRequest, user=Depends(current_user), db: AsyncSession = DB):
    return await search_service.in_library(db, user.tenant_id, body)


@router.post("/retry-failed", response_model=RetriedOut, status_code=status.HTTP_202_ACCEPTED)
async def retry_failed(_admin=Depends(company_admin), db: AsyncSession = DB):
    return {"documents": await library_repo.requeue_failed(db)}


@router.get("/{document_id}/file", response_class=FileResponse)
async def download(document_id: uuid.UUID, _user=Depends(current_user), db: AsyncSession = DB):
    return file_response(await library_service.get(db, document_id))


@router.post(
    "/{document_id}/reindex",
    response_model=LibraryDocumentOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def reindex(document_id: uuid.UUID, user=Depends(current_user), db: AsyncSession = DB):
    return await library_service.reindex(db, user, document_id)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete(document_id: uuid.UUID, user=Depends(current_user), db: AsyncSession = DB):
    await library_service.delete(db, user, document_id)


@feedback_router.put("/{message_id}/feedback", response_model=FeedbackOut)
async def rate(
    message_id: uuid.UUID, body: FeedbackRequest, user=Depends(current_user), db: AsyncSession = DB
):
    """The company's admins can read the question and the answer from then on."""
    return await feedback_service.rate(db, user, message_id, body.rating, body.comment)


@feedback_router.delete("/{message_id}/feedback", status_code=status.HTTP_204_NO_CONTENT)
async def clear_rating(message_id: uuid.UUID, user=Depends(current_user), db: AsyncSession = DB):
    await feedback_service.clear(db, user, message_id)
