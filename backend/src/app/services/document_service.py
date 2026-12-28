"""Document orchestration: validated upload + enqueue ingestion, listing, and
delete (Qdrant points + blob + row)."""

from __future__ import annotations

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.celery_app import enqueue
from app.data.models import Conversation, DocStatus, Document, User
from app.data.repositories import documents as doc_repo
from app.rag.qdrant import delete_by_document
from app.services.errors import Conflict, NotFound, UploadError
from app.services.ingestion import INGEST_TASK
from app.utils.files import UploadRejected, safe_unlink, validate_and_store

_settings = get_settings()

QUEUE_UNAVAILABLE = "The processing queue is unavailable. Try re-indexing later."


async def upload(
    db: AsyncSession, conv: Conversation, user: User, file: UploadFile
) -> Document:
    # 1) file-count cap (50 per chat)
    if await doc_repo.count_in_session(db, conv.id) >= _settings.max_files_per_session:
        raise Conflict(
            f"Document limit reached ({_settings.max_files_per_session} per chat)."
        )

    # 2) stream to disk with the per-file size cap (50 MB) enforced as bytes arrive
    try:
        meta = await validate_and_store(file, user.id, conv.id)
    except UploadRejected as exc:
        raise UploadError(str(exc)) from exc

    # 3) total-size cap for the chat (1 GB) — one aggregate query + the new file
    existing_total = await doc_repo.total_size(db, conv.id)
    if existing_total + meta["size_bytes"] > _settings.max_session_total_bytes:
        safe_unlink(meta["storage_path"])
        raise Conflict(
            f"Chat storage limit reached ({_settings.max_session_total_mb} MB total)."
        )

    # 4) dedupe identical files within the chat
    if await doc_repo.exists_sha(db, conv.id, meta["sha256"]):
        safe_unlink(meta["storage_path"])
        raise Conflict("This file has already been uploaded to this session.")

    doc = await doc_repo.create(
        db, conversation_id=conv.id, user_id=user.id, **meta
    )
    # commit so the worker can see the row before it picks up the job
    await db.commit()

    await _enqueue(db, doc)
    return doc


async def _enqueue(db: AsyncSession, doc: Document) -> None:
    if not await enqueue(INGEST_TASK, str(doc.id), str(doc.tenant_id)):
        doc_repo.set_status(doc, DocStatus.failed, error=QUEUE_UNAVAILABLE)
        await db.commit()


async def get(
    db: AsyncSession, conv: Conversation, document_id: str, user: User
) -> Document:
    doc = await doc_repo.get_owned(db, document_id, user.id)
    if doc is None or doc.conversation_id != conv.id:
        raise NotFound("Document not found.")
    return doc


async def get_cited(
    db: AsyncSession, conv: Conversation, document_id: str, user: User
) -> Document:
    """A file an answer in this chat may cite: one of its own, or from the library."""
    doc = await doc_repo.get_by_id(db, document_id)
    if doc is not None and doc.conversation_id is None:
        return doc
    return await get(db, conv, document_id, user)


async def reindex(
    db: AsyncSession, conv: Conversation, document_id: str, user: User
) -> Document:
    """Re-run ingestion: after a failure, a stuck job, or a chunking change."""
    doc = await get(db, conv, document_id, user)
    doc_repo.set_status(doc, DocStatus.pending)
    await db.commit()
    await _enqueue(db, doc)
    return doc


async def list_for_session(db: AsyncSession, conv: Conversation) -> list[Document]:
    return await doc_repo.list_for_session(db, conv.id)


async def delete(db: AsyncSession, conv: Conversation, document_id: str, user: User) -> None:
    doc = await get(db, conv, document_id, user)

    storage_path = doc.storage_path
    await db.delete(doc)
    await db.flush()
    await delete_by_document(doc.tenant_id, doc.id)
    safe_unlink(storage_path)
