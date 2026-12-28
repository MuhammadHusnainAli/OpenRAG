"""The company library. Every member can add to it, search it and chat with it.

Uploading only stores the file and its row. The dispatcher (``services/ingestion.py``)
hands waiting rows to the bulk workers, so there is nothing here that a full or stopped
queue could lose.
"""

from __future__ import annotations

import base64
import datetime as dt
import uuid

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.catalog import DocumentFilter, Totals, totals
from app.data.models import DocStatus, Document, User
from app.data.repositories import documents as doc_repo
from app.data.repositories import library as library_repo
from app.rag.qdrant import delete_by_document
from app.services import folder_service
from app.services.errors import NotFound, ServiceError, UploadError
from app.utils.files import (
    UploadRejected,
    safe_unlink,
    store_local_file,
    validate_and_store_library,
)


async def add_stored(
    db: AsyncSession, user_id: uuid.UUID, meta: dict, origin: str = "upload"
) -> tuple[Document, bool]:
    """(document, is new). The stored file is removed again if it is a duplicate."""
    try:
        doc = await library_repo.add(db, user_id, meta, origin)
    except BaseException:
        safe_unlink(meta["storage_path"])
        raise
    if doc is not None:
        return doc, True
    safe_unlink(meta["storage_path"])
    existing = await library_repo.get_by_sha(db, meta["sha256"])
    if existing is None:    # deleted in between
        raise UploadError("The file changed while it was uploaded. Try again.")
    return existing, False


async def upload(
    db: AsyncSession, user: User, file: UploadFile, folder_id: uuid.UUID | None = None
) -> tuple[Document, bool]:
    """A file the library already has stays where it is."""
    if folder_id is not None:
        await folder_service.get(db, folder_id)
    try:
        meta = await validate_and_store_library(file, user.tenant_id)
    except UploadRejected as exc:
        raise UploadError(str(exc)) from exc
    return await add_stored(db, user.id, {**meta, "folder_id": folder_id})


async def move(
    db: AsyncSession, user: User, document_id: uuid.UUID, folder_id: uuid.UUID | None
) -> Document:
    doc = await _changeable(db, user, document_id)
    if folder_id is not None:
        await folder_service.get(db, folder_id)
    doc.folder_id = folder_id
    await db.flush()
    return doc


async def import_local(db: AsyncSession, user: User, path: str) -> bool:
    """True if the file was new. Raises ``UploadRejected`` for one we can't take."""
    _, created = await add_stored(db, user.id, await store_local_file(path, user.tenant_id))
    return created


async def get(db: AsyncSession, document_id: uuid.UUID) -> Document:
    if (doc := await library_repo.get(db, document_id)) is None:
        raise NotFound("Document not found.")
    return doc


def _encode(doc: Document) -> str:
    return base64.urlsafe_b64encode(f"{doc.created_at.isoformat()}|{doc.id}".encode()).decode()


def _decode(cursor: str) -> tuple[dt.datetime, uuid.UUID]:
    try:
        created_at, _, doc_id = base64.urlsafe_b64decode(cursor).decode().partition("|")
        return dt.datetime.fromisoformat(created_at), uuid.UUID(doc_id)
    except ValueError as exc:
        raise ServiceError("Invalid cursor.") from exc


async def page(
    db: AsyncSession, user: User, flt: DocumentFilter, cursor: str | None, limit: int
) -> tuple[list[Document], str | None]:
    after = _decode(cursor) if cursor else None
    docs = await library_repo.page(db, flt, user.id, after, limit + 1)
    more = len(docs) > limit
    return docs[:limit], _encode(docs[limit - 1]) if more else None


async def summary(db: AsyncSession) -> list[Totals]:
    """Per status, which is also the progress of an import."""
    return await totals(
        db, library_repo.query(), Document, DocumentFilter(), None, group_by="status"
    )


async def _changeable(db: AsyncSession, user: User, document_id: uuid.UUID) -> Document:
    doc = await get(db, document_id)
    if doc.user_id != user.id and user.role != "admin":
        raise ServiceError(
            "Only an admin or the person who added it can do this.", status_code=403,
            code="forbidden",
        )
    return doc


async def reindex(db: AsyncSession, user: User, document_id: uuid.UUID) -> Document:
    doc = await _changeable(db, user, document_id)
    doc_repo.set_status(doc, DocStatus.pending, queued_at=None, stalls=0)
    await db.flush()
    return doc


async def delete(db: AsyncSession, user: User, document_id: uuid.UUID) -> None:
    await remove(db, await _changeable(db, user, document_id))


async def remove(db: AsyncSession, doc: Document) -> None:
    await db.delete(doc)
    await db.flush()
    await delete_by_document(doc.tenant_id, doc.id)
    safe_unlink(doc.storage_path)
