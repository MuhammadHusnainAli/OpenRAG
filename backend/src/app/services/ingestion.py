"""Background document ingestion (Celery task on the RabbitMQ broker).

parse -> chunk -> embed -> upsert to Qdrant -> mark ready/failed. Status lives in
the ``documents`` / ``agent_documents`` tables (no result backend needed).

Tasks are redelivered if a worker dies (acks_late), so ingestion is idempotent:
point ids are derived from the document id and old points are cleared first.
Unreadable files fail immediately; anything else is assumed transient (provider
or network) and retried with backoff.

Celery runs tasks synchronously, but our I/O is async. Each worker child keeps
ONE persistent event loop (``run_async``) so the cached async engine / Qdrant
client / embedders stay bound to a single, stable loop across tasks.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from celery.exceptions import SoftTimeLimitExceeded

from app.core.celery_app import celery_app
from app.core.db import session_scope
from app.core.logging import get_logger
from app.data.models import AgentDocument, DocStatus, Document
from app.data.repositories import agents as agent_repo
from app.data.repositories import documents as doc_repo
from app.rag.chunking import Chunk, chunk_blocks
from app.rag.index import index_agent_chunks, index_chunks
from app.rag.parsing import ParseError, parse_document
from app.rag.qdrant import delete_by_agent_document, delete_by_document

log = get_logger("ingestion")

MAX_RETRIES = 3
_RETRY_BASE_S = 20

_loop: asyncio.AbstractEventLoop | None = None


class TransientIngestError(Exception):
    """Worth another attempt."""


def run_async(coro):
    global _loop
    if _loop is None or _loop.is_closed():
        _loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_loop)
    return _loop.run_until_complete(coro)


@dataclass(frozen=True)
class _Kind:
    """What differs between conversation documents and agent knowledge."""

    name: str
    get: Callable[..., Awaitable]
    set_status: Callable[..., Awaitable[None]]
    index: Callable[..., Awaitable[int]]
    clear: Callable[..., Awaitable[None]]


def _index_chat_doc(doc: Document, chunks: list[Chunk]) -> Awaitable[int]:
    return index_chunks(
        user_id=str(doc.user_id),
        session_id=str(doc.conversation_id),
        document_id=str(doc.id),
        source=doc.filename,
        chunks=chunks,
    )


def _index_agent_doc(doc: AgentDocument, chunks: list[Chunk]) -> Awaitable[int]:
    return index_agent_chunks(
        agent_id=str(doc.agent_id),
        version_id=str(doc.version_id),
        document_id=str(doc.id),
        owner_id=str(doc.owner_id),
        source=doc.filename,
        chunks=chunks,
    )


_CHAT = _Kind(
    "chat",
    doc_repo.get_by_id,
    doc_repo.set_status,
    _index_chat_doc,
    lambda d: delete_by_document(str(d.user_id), str(d.id)),
)
_AGENT = _Kind(
    "agent",
    agent_repo.get_document,
    agent_repo.set_doc_status,
    _index_agent_doc,
    lambda d: delete_by_agent_document(str(d.version_id), str(d.id)),
)


async def _set_status(
    kind: _Kind,
    document_id: str,
    status: DocStatus,
    *,
    chunk_count: int | None = None,
    error: str | None = None,
):
    """Returns the updated row, or None if the document no longer exists."""
    async with session_scope() as db:
        doc = await kind.get(db, document_id)
        if doc is not None:
            await kind.set_status(db, doc, status, chunk_count=chunk_count, error=error)
        await db.commit()
        return doc


async def _process(kind: _Kind, document_id: str, *, can_retry: bool) -> None:
    doc = await _set_status(kind, document_id, DocStatus.processing)
    if doc is None:
        log.warning("ingest.missing_document", kind=kind.name, document_id=document_id)
        return
    try:
        blocks = await asyncio.to_thread(parse_document, doc.storage_path)
        chunks = await asyncio.to_thread(chunk_blocks, blocks)
        await kind.clear(doc)
        count = await kind.index(doc, chunks)
    except ParseError as exc:
        log.warning("ingest.unreadable", document_id=document_id, error=str(exc))
        await _set_status(kind, document_id, DocStatus.failed, error=str(exc)[:500])
        return
    except SoftTimeLimitExceeded:
        raise
    except Exception as exc:  # noqa: BLE001 — record it, don't crash the worker
        log.error(
            "ingest.error", document_id=document_id, will_retry=can_retry, error=str(exc)[:1000]
        )
        if can_retry:
            await _set_status(kind, document_id, DocStatus.pending)
            raise TransientIngestError(str(exc)) from exc
        # the detail may contain provider/internal info: log it, show a generic message
        await _set_status(
            kind, document_id, DocStatus.failed, error="Processing failed. Try re-indexing."
        )
        return

    if await _set_status(kind, document_id, DocStatus.ready, chunk_count=count) is None:
        await kind.clear(doc)  # deleted while we were indexing: don't orphan its vectors
        return
    log.info("ingest.ready", kind=kind.name, document_id=document_id, chunks=count)


async def _ingest(document_id: str, *, can_retry: bool = False) -> None:
    await _process(_CHAT, document_id, can_retry=can_retry)


async def _ingest_agent(document_id: str, *, can_retry: bool = False) -> None:
    await _process(_AGENT, document_id, can_retry=can_retry)


def _run_task(task, kind: _Kind, document_id: str) -> None:
    attempt = task.request.retries
    try:
        run_async(_process(kind, document_id, can_retry=attempt < MAX_RETRIES))
    except TransientIngestError as exc:
        raise task.retry(exc=exc, countdown=_RETRY_BASE_S * 2**attempt) from exc
    except SoftTimeLimitExceeded:
        log.error("ingest.timeout", document_id=document_id)
        run_async(
            _set_status(
                kind, document_id, DocStatus.failed, error="Processing took too long."
            )
        )


@celery_app.task(
    name="app.services.ingestion.ingest_document", bind=True, max_retries=MAX_RETRIES
)
def ingest_document(self, document_id: str) -> None:
    _run_task(self, _CHAT, document_id)


@celery_app.task(
    name="app.services.ingestion.ingest_agent_document", bind=True, max_retries=MAX_RETRIES
)
def ingest_agent_document(self, document_id: str) -> None:
    _run_task(self, _AGENT, document_id)
