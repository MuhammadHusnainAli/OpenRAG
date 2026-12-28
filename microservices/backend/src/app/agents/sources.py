"""Numbers the passages an agent sees during one turn, so its answer can cite them
as [1], [2] … and the client can resolve each marker to file, page and text."""

from __future__ import annotations

import re

_MARKER = re.compile(r"\[(\d{1,3}(?:\s*,\s*\d{1,3})*)\]")
_SNIPPET_CHARS = 1600


class SourceRegistry:
    def __init__(self) -> None:
        self._by_passage: dict[tuple[str, int], dict] = {}

    def number(self, hit: dict) -> int:
        """The same passage keeps its number when it is retrieved again."""
        key = (hit["document_id"], hit["chunk_index"])
        if key not in self._by_passage:
            self._by_passage[key] = {
                "n": len(self._by_passage) + 1,
                "document_id": hit["document_id"],
                "chunk_index": hit["chunk_index"],
                "source": hit["source"],
                "section": hit["section"],
                "page": hit["page"],
                "score": hit["score"],
                "text": hit["text"][:_SNIPPET_CHARS],
            }
        return self._by_passage[key]["n"]

    @property
    def count(self) -> int:
        return len(self._by_passage)

    @property
    def all(self) -> list[dict]:
        return list(self._by_passage.values())

    def cited_in(self, answer: str) -> list[dict]:
        """Only what the answer actually refers to: evidence, not a retrieval dump."""
        cited = {int(n) for m in _MARKER.finditer(answer) for n in m[1].split(",")}
        return [s for s in self._by_passage.values() if s["n"] in cited]


def strip_markers(text: str) -> str:
    """Numbers restart every turn: remove old ones from history so the model can't
    mistake them for passages of the current turn."""
    return re.sub(r"[ \t]*" + _MARKER.pattern, "", text)
