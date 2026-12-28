"""The agent's tools: search, list and read documents. All read-only.

Security-critical: the server binds the ``Scope`` and the document list by closure —
they are NOT part of any tool's argument schema, so no instruction hidden in a
document can make the agent read another tenant's data. Document ids supplied by
the model are only looked up inside that bound list.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal
from uuid import uuid4

from langchain_core.tools import StructuredTool
from langgraph.config import get_stream_writer
from pydantic import BaseModel, Field

from app.agents.sources import SourceRegistry
from app.core.logging import get_logger
from app.rag.search import Scope, read_chunks, search, with_neighbours

log = get_logger("tools")
_READ_CHUNKS = 8


@dataclass(frozen=True)
class DocumentInfo:
    id: str
    name: str
    status: str
    passages: int


class SearchArgs(BaseModel):
    query: str = Field(
        ..., max_length=1000, description="A focused, self-contained question or key phrase."
    )
    search_type: Literal["hybrid", "sparse"] = Field(
        "hybrid",
        description="'hybrid' (default) matches meaning and words. Use 'sparse' only for exact "
        "identifiers, codes or names.",
    )
    top_k: int = Field(6, ge=1, le=12, description="Number of passages to return.")


class ListArgs(BaseModel):
    pass


class ReadArgs(BaseModel):
    document: str = Field(..., description="Document number from list_documents, e.g. 'D1'.")
    start: int = Field(1, ge=1, description="First passage to read (1 = beginning).")


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def _passage(number: int, hit: dict) -> str:
    where = f' page="{hit["page"]}"' if hit["page"] else ""
    section = f' section="{hit["section"]}"' if hit["section"] else ""
    body = hit["text"]
    if hit.get("before"):
        body = f"(preceding text) {hit['before']}\n\n{body}"
    if hit.get("after"):
        body = f"{body}\n\n(following text) {hit['after']}"
    return f'<passage id="{number}" file="{hit["source"]}"{where}{section}>\n{body}\n</passage>'


def make_document_tools(
    *,
    scope: Scope,
    sources: SourceRegistry,
    load_documents: Callable[[], Awaitable[list[DocumentInfo]]],
) -> list[StructuredTool]:
    def traced(tool: str, label: Callable[..., str], run: Callable[..., Awaitable]):
        """Reports progress to the client and turns failures into something the model can
        react to (retry, rephrase, or tell the user) instead of ending the turn."""

        async def _call(**kwargs) -> str:
            write = get_stream_writer()
            step = {"type": "step", "id": uuid4().hex[:8], "tool": tool, "label": label(**kwargs)}
            write({**step, "status": "running"})
            try:
                text, detail = await run(**kwargs)
            except Exception as exc:  # noqa: BLE001
                log.error("tool.failed", tool=tool, error=str(exc)[:500])
                write({**step, "status": "failed", "detail": "Unavailable"})
                return "The tool is temporarily unavailable. Tell the user if you can't continue."
            write({**step, "status": "done", "detail": detail})
            return text

        return _call

    async def _search(query: str, search_type: str = "hybrid", top_k: int = 6):
        hits = await search(scope, query, search_type=search_type, top_k=top_k)
        if not hits:
            return "No matching passages. Try other wording or list the documents.", "0 passages"
        files = len({h["document_id"] for h in hits})
        hits = await with_neighbours(hits)
        text = "\n\n".join(_passage(sources.number(h), h) for h in hits)
        return text, f"{_count(len(hits), 'passage')} from {_count(files, 'file')}"

    async def _list():
        docs = await load_documents()
        if not docs:
            return "There are no documents.", "0 documents"
        lines = [
            f"D{i}: {d.name} ({d.passages} passages)"
            if d.status == "ready"
            else f"D{i}: {d.name} (not readable yet: {d.status})"
            for i, d in enumerate(docs, start=1)
        ]
        return "\n".join(lines), _count(len(docs), "document")

    async def _read(document: str, start: int = 1):
        docs = await load_documents()
        digits = document.strip().lstrip("Dd")
        index = int(digits) - 1 if digits.isdigit() else -1
        if not 0 <= index < len(docs):
            return "Unknown document. Call list_documents for valid numbers.", "Not found"
        doc = docs[index]
        hits = await read_chunks(scope, doc.id, start - 1, _READ_CHUNKS)
        if not hits:
            return f"No passages from {start} on; it has {doc.passages}.", "End of document"
        last = start - 1 + len(hits)
        text = "\n\n".join(_passage(sources.number(h), h) for h in hits)
        if last < doc.passages:
            text += f"\n\n(Passages {start}-{last} of {doc.passages}; continue at {last + 1}.)"
        return text, f"{doc.name}, passages {start}–{last}"

    def tool(name, description, schema, label, run):
        return StructuredTool.from_function(
            coroutine=traced(name, label, run),
            name=name,
            description=description,
            args_schema=schema,
        )

    return [
        tool(
            "search_documents",
            "Find passages relevant to a question. Use one focused query per aspect; call it "
            "several times for multi-part questions or comparisons.",
            SearchArgs,
            lambda query, **_: query,
            _search,
        ),
        tool(
            "list_documents",
            "List the available documents. Use for questions about the collection itself, or "
            "before read_document.",
            ListArgs,
            lambda **_: "Available documents",
            _list,
        ),
        tool(
            "read_document",
            "Read a document in order, a few passages at a time. Use for summaries and "
            "'walk me through' requests, where searching would miss parts.",
            ReadArgs,
            lambda document, start=1, **_: f"{document} from passage {start}",
            _read,
        ),
    ]
