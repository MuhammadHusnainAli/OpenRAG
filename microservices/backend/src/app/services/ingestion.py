"""Background document ingestion (Celery tasks on the RabbitMQ broker).

parse -> chunk -> embed -> upsert to Qdrant -> mark ready/failed. Status lives in
the ``documents`` / ``agent_documents`` tables (no result backend needed).

Tasks are redelivered if a worker dies (acks_late), so ingestion is idempotent:
point ids are derived from the document id and old points are cleared first.
Unreadable files fail immediately; anything else is assumed transient (provider
or network) and retried with backoff.

Library documents wait in Postgres and are handed out a few at a time by
``dispatch_library`` to workers of their own. A million-file import therefore neither
fills RabbitMQ nor delays the file someone just dropped into a chat.

Celery runs tasks synchronously, but our I/O is async. Each worker child keeps
ONE persistent event loop (``run_async``) so the cached async engine / Qdrant
client / embedders stay bound to a single, stable loop across tasks.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import func, select

from app.config import get_settings
from app.core.celery_app import celery_app, enqueue
from app.core.db import system_session, tenant_session
from app.core.logging import get_logger
from app.data.models import AgentDocument, DocStatus, Document
from app.data.repositories import agents as agent_repo
from app.data.repositories import documents as doc_repo
from app.guardrails import events
from app.guardrails.injection import find_embedded_instruction
from app.rag.chunking import Chunk, chunk_blocks
from app.rag.index import index_agent_document, index_document
from app.rag.parsing import ParseError, count_pages, parse_document
from app.rag.qdrant import delete_by_document

log = get_logger("ingestion")
_settings = get_settings()

INGEST_TASK = "app.services.ingestion.ingest_document"
INGEST_LIBRARY_TASK = "app.services.ingestion.ingest_library_document"
INGEST_AGENT_TASK = "app.services.ingestion.ingest_agent_document"

MAX_RETRIES = 3
# a bulk import outlasts provider rate limits and short outages
LIBRARY_MAX_RETRIES = 8
_RETRY_BASE_S = 20
_RETRY_CAP_S = 600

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
    """What differs between chat/library documents and agent knowledge."""

    name: str
    get: Callable[..., Awaitable]
    index: Callable[..., Awaitable[int]]


_DOCUMENT = _Kind("document", doc_repo.get_by_id, index_document)
_AGENT = _Kind("agent", agent_repo.get_document, index_agent_document)


async def _set_status(
    kind: _Kind,
    tenant_id: str,
    document_id: str,
    status: DocStatus,
    *,
    error: str | None = None,
    **values,
) -> Document | AgentDocument | None:
    """Returns the updated row, or None if the document no longer exists."""
    async with tenant_session(tenant_id) as db:
        doc = await kind.get(db, document_id)
        if doc is not None:
            if isinstance(doc, Document) and status == DocStatus.processing:
                values["queued_at"] = func.now()  # alive: don't hand it to someone else
            doc_repo.set_status(doc, status, error=error, **values)
        await db.commit()
        return doc


def _read(path: str) -> tuple[list[Chunk], int | None]:
    return chunk_blocks(parse_document(path)), count_pages(path)


async def _process(kind: _Kind, document_id: str, tenant_id: str, *, can_retry: bool) -> None:
    doc = await _set_status(kind, tenant_id, document_id, DocStatus.processing)
    if doc is None:
        log.warning("ingest.missing_document", kind=kind.name, document_id=document_id)
        return
    try:
        chunks, pages = await asyncio.to_thread(_read, doc.storage_path)
        orders = [found for c in chunks if (found := find_embedded_instruction(c.text))]
        await delete_by_document(doc.tenant_id, doc.id)
        count = await kind.index(doc, chunks)
    except ParseError as exc:
        log.warning("ingest.unreadable", document_id=document_id, error=str(exc))
        await _set_status(
            kind, tenant_id, document_id, DocStatus.failed, error=str(exc)[:500]
        )
        return
    except SoftTimeLimitExceeded:
        raise
    except Exception as exc:  # noqa: BLE001 — record it, don't crash the worker
        log.error(
            "ingest.error", document_id=document_id, will_retry=can_retry, error=str(exc)[:1000]
        )
        if can_retry:
            await _set_status(kind, tenant_id, document_id, DocStatus.pending)
            raise TransientIngestError(str(exc)) from exc
        # the detail may contain provider/internal info: log it, show a generic message
        await _set_status(
            kind, tenant_id, document_id, DocStatus.failed,
            error="Processing failed. Try re-indexing.",
        )
        return

    ready = await _set_status(
        kind, tenant_id, document_id, DocStatus.ready,
        chunk_count=count, page_count=pages, flagged_chunks=len(orders),
    )
    if ready is None:
        # deleted while we were indexing: don't orphan its vectors
        await delete_by_document(doc.tenant_id, doc.id)
        return
    if orders:
        await events.record(
            doc.tenant_id, "document_instructions", f"{doc.filename}: “{orders[0]}”"
        )
    log.info("ingest.ready", kind=kind.name, document_id=document_id, chunks=count)


def _run_task(task, kind: _Kind, document_id: str, tenant_id: str) -> None:
    attempt = task.request.retries
    try:
        run_async(
            _process(kind, document_id, tenant_id, can_retry=attempt < task.max_retries)
        )
    except TransientIngestError as exc:
        delay = min(_RETRY_BASE_S * 2**attempt, _RETRY_CAP_S)
        raise task.retry(exc=exc, countdown=delay) from exc
    except SoftTimeLimitExceeded:
        log.error("ingest.timeout", document_id=document_id)
        run_async(
            _set_status(
                kind, tenant_id, document_id, DocStatus.failed, error="Processing took too long."
            )
        )


@celery_app.task(name=INGEST_TASK, bind=True, max_retries=MAX_RETRIES)
def ingest_document(self, document_id: str, tenant_id: str) -> None:
    _run_task(self, _DOCUMENT, document_id, tenant_id)


@celery_app.task(name=INGEST_LIBRARY_TASK, bind=True, max_retries=LIBRARY_MAX_RETRIES)
def ingest_library_document(self, document_id: str, tenant_id: str) -> None:
    _run_task(self, _DOCUMENT, document_id, tenant_id)


@celery_app.task(name=INGEST_AGENT_TASK, bind=True, max_retries=MAX_RETRIES)
def ingest_agent_document(self, document_id: str, tenant_id: str) -> None:
    _run_task(self, _AGENT, document_id, tenant_id)


async def _dispatch() -> int:
    async with system_session() as db:
        claimed = (
            await db.execute(
                select(func.claim_library_documents(_settings.bulk_max_in_flight)
                       .table_valued("doc_id", "company_id"))
            )
        ).all()
        await db.commit()
    for i, (document_id, tenant_id) in enumerate(claimed):
        if not await enqueue(INGEST_LIBRARY_TASK, str(document_id), str(tenant_id)):
            # queue is down: put back this one and the rest, the next round retries
            for doc_id, company_id in claimed[i:]:
                async with tenant_session(company_id) as db:
                    if (doc := await doc_repo.get_by_id(db, doc_id)) is not None:
                        doc.queued_at = None
                    await db.commit()
            return i
    return len(claimed)


@celery_app.task(name="app.services.ingestion.dispatch_library")
def dispatch_library() -> None:
    """Every few seconds, by Celery beat: keeps the bulk workers supplied."""
    if sent := run_async(_dispatch()):
        log.info("library.dispatched", documents=sent)
