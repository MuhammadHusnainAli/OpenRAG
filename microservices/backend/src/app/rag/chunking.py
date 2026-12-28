"""Section-aware chunking.

Chunks never straddle a major section, tables are split between rows with their
header repeated, and each chunk knows its heading path and page range. The heading
path is embedded together with the text (``Chunk.embedding_text``) so a passage such
as "It is 30 days." is still findable by "refund period".
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache

import tiktoken
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.config import get_settings
from app.rag.parsing import Block


@dataclass(frozen=True)
class Chunk:
    text: str
    section: str = ""           # "Benefits > Leave > Parental leave"
    page_start: int | None = None
    page_end: int | None = None

    def embedding_text(self, source: str) -> str:
        head = f"{source} > {self.section}" if self.section else source
        return f"{head}\n\n{self.text}"


@lru_cache
def _encoding() -> tiktoken.Encoding:
    return tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str) -> int:
    return len(_encoding().encode(text, disallowed_special=()))


@lru_cache
def _splitter() -> RecursiveCharacterTextSplitter:
    settings = get_settings()
    return RecursiveCharacterTextSplitter(
        length_function=count_tokens,
        chunk_size=settings.chunk_size_tokens,
        chunk_overlap=settings.chunk_overlap_tokens,
        separators=["\n\n", "\n", ". ", "? ", "! ", "; ", " ", ""],
        keep_separator="end",
    )


def _split_table(text: str, limit: int) -> Iterator[str]:
    lines = text.split("\n")
    header, rows = lines[:2], lines[2:]
    base = count_tokens("\n".join(header))
    if base > limit // 2:  # absurdly wide header: fall back to plain splitting
        yield from _splitter().split_text(text)
        return
    current, size = [], base
    for row in rows:
        cost = count_tokens(row) + 1
        if base + cost > limit:  # one giant row
            if current:
                yield "\n".join([*header, *current])
                current, size = [], base
            yield from _splitter().split_text(row)
            continue
        if current and size + cost > limit:
            yield "\n".join([*header, *current])
            current, size = [], base
        current.append(row)
        size += cost
    if current or not rows:
        yield "\n".join([*header, *current])


def _pieces(block: Block, limit: int) -> Iterator[str]:
    if count_tokens(block.text) <= limit:
        yield block.text
    elif block.kind == "table":
        yield from _split_table(block.text, limit)
    else:
        yield from _splitter().split_text(block.text)


def _common_path(a: list[str], b: list[str]) -> list[str]:
    out = []
    for x, y in zip(a, b, strict=False):
        if x != y:
            break
        out.append(x)
    return out


class _Builder:
    def __init__(self) -> None:
        settings = get_settings()
        self.limit = settings.chunk_size_tokens
        self.overlap = settings.chunk_overlap_tokens
        self.small = self.limit // 4    # shorter sections are merged with their neighbours
        self.chunks: list[Chunk] = []
        self.stack: list[tuple[int, str]] = []          # open headings: (level, title)
        self.parts: list[tuple[str, int | None, int]] = []  # (text, page, tokens)
        self.section: list[str] = []    # heading path of the chunk being built
        self.has_body = False
        self.continued = False          # an earlier chunk already covers this section

    @property
    def size(self) -> int:
        return sum(tokens + 2 for _, _, tokens in self.parts)  # +2: the blank line between

    def _add(self, text: str, page: int | None) -> None:
        self.parts.append((text, page, count_tokens(text)))

    def flush(self, *, carry: bool = False) -> None:
        if self.has_body:
            pages = [page for _, page, _ in self.parts if page is not None]
            text = "\n\n".join(t for t, _, _ in self.parts).strip()
            self.chunks.append(
                Chunk(
                    text,
                    " > ".join(self.section),
                    min(pages, default=None),
                    max(pages, default=None),
                )
            )
        # continue the section with its last short paragraph, so a sentence that
        # refers back to it stays intelligible
        last = self.parts[-1:] if carry else []
        self.parts = [p for p in last if p[2] <= self.overlap]
        self.has_body = False

    def heading(self, block: Block) -> None:
        title = " ".join(block.text.split())[:120]
        self.stack = [(lv, t) for lv, t in self.stack if lv < block.level]
        self.stack.append((block.level, title))
        path = [t for _, t in self.stack]

        mergeable = self.has_body and not self.continued and self.size < self.small
        shared = _common_path(self.section, path)
        if mergeable and shared:
            # both titles go into the text; the chunk is filed under what they share
            if len(shared) < len(self.section):
                own = " > ".join(self.section[len(shared):])
                self.parts.insert(0, (own, None, count_tokens(own)))
                self.section = shared
            self._add(" > ".join(path[len(shared):]), block.page)
            return
        self.flush()
        self.section = path
        self.continued = False

    def body(self, block: Block) -> None:
        for piece in _pieces(block, self.limit):
            if self.has_body and self.size + count_tokens(piece) > self.limit:
                self.flush(carry=block.kind == "text")
                if self.size + count_tokens(piece) > self.limit:
                    self.parts = []
                self.section = [t for _, t in self.stack]
                self.continued = True
            self._add(piece, block.page)
            self.has_body = True


def chunk_blocks(blocks: list[Block]) -> list[Chunk]:
    builder = _Builder()
    for block in blocks:
        if block.kind == "heading":
            builder.heading(block)
        else:
            builder.body(block)
    builder.flush()
    return [c for c in builder.chunks if c.text]
