"""Serving uploaded originals."""

from __future__ import annotations

import os

from fastapi.responses import FileResponse

from app.data.models import AgentDocument, Document
from app.services.errors import NotFound


def file_response(doc: Document | AgentDocument) -> FileResponse:
    if not os.path.isfile(doc.storage_path):
        raise NotFound("The original file is no longer available.")
    # only PDFs open in the browser: user-supplied HTML must never run on our origin
    inline = doc.content_type == "application/pdf"
    return FileResponse(
        doc.storage_path,
        media_type="application/pdf" if inline else "application/octet-stream",
        filename=doc.filename,
        content_disposition_type="inline" if inline else "attachment",
        headers={"Cache-Control": "private, max-age=3600"},
    )
