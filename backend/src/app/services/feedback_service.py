"""The feedback loop.

A reader rates an answer. An admin sees the ones that were not helpful and writes the
right answer, which becomes a small document in the library, marked as verified, and is
found like any other from then on. Answers rated helpful are what ``app.cli evaluate``
measures retrieval against.
"""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.data.models import Document, MessageFeedback, User
from app.data.repositories import feedback as feedback_repo
from app.data.repositories import library as library_repo
from app.services import library_service
from app.services.errors import Conflict, NotFound
from app.utils.files import store_text


async def rate(
    db: AsyncSession, user: User, message_id: uuid.UUID, rating: int, comment: str | None
) -> MessageFeedback:
    if await feedback_repo.own_answer(db, message_id, user.id) is None:
        raise NotFound("Answer not found.")
    comment = (comment or "").strip() or None
    return await feedback_repo.save(db, message_id, user.id, rating, comment)


async def clear(db: AsyncSession, user: User, message_id: uuid.UUID) -> None:
    if await feedback_repo.own_answer(db, message_id, user.id) is None:
        raise NotFound("Answer not found.")
    await feedback_repo.clear(db, message_id)


async def correct(
    db: AsyncSession, admin: User, feedback_id: uuid.UUID, answer: str
) -> Document:
    row = await feedback_repo.get_with_question(db, feedback_id)
    if row is None or not row.question:
        raise NotFound("Feedback not found.")
    if row.agent_id is not None:
        raise Conflict(
            "A custom agent gave this answer, and those only read their own knowledge. "
            "Add the right information to the agent instead."
        )
    feedback: MessageFeedback = row.MessageFeedback
    if feedback.correction_id is not None:
        old = await library_repo.get(db, feedback.correction_id)
        if old is not None:
            await library_service.remove(db, old)
    question = " ".join(row.question.split())
    meta = store_text(
        f"# {question}\n\n{answer.strip()}\n", f"Correction - {question[:80]}", admin.tenant_id
    )
    doc, _ = await library_service.add_stored(db, admin.id, meta, origin="correction")
    feedback.correction_id = doc.id
    await db.flush()
    return doc
