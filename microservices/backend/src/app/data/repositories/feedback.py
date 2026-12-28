"""Ratings on answers."""

from __future__ import annotations

import uuid

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.data.models import Conversation, Message, MessageFeedback, User


async def own_answer(
    db: AsyncSession, message_id: uuid.UUID, user_id: uuid.UUID
) -> Message | None:
    stmt = (
        select(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(
            Message.id == message_id, Message.role == "assistant", Conversation.user_id == user_id
        )
    )
    return (await db.scalars(stmt)).one_or_none()


async def save(
    db: AsyncSession, message_id: uuid.UUID, user_id: uuid.UUID, rating: int, comment: str | None
) -> MessageFeedback:
    values = {"rating": rating, "comment": comment}
    stmt = (
        insert(MessageFeedback)
        .values(id=uuid.uuid4(), message_id=message_id, user_id=user_id, **values)
        .on_conflict_do_update(index_elements=["message_id"], set_=values)
        .returning(MessageFeedback)
        .execution_options(populate_existing=True)
    )
    return (await db.scalars(stmt)).one()


async def clear(db: AsyncSession, message_id: uuid.UUID) -> None:
    await db.execute(delete(MessageFeedback).where(MessageFeedback.message_id == message_id))


def _with_question():
    """Feedback, the answer it is about, and the question before that answer."""
    asked = aliased(Message)
    question = (
        select(asked.content)
        .where(
            asked.conversation_id == Message.conversation_id,
            asked.role == "user",
            asked.created_at <= Message.created_at,
        )
        .order_by(asked.created_at.desc())
        .limit(1)
        .correlate(Message)
        .scalar_subquery()
    )
    return (
        select(
            MessageFeedback, Message, Conversation.agent_id, User.email,
            question.label("question"),
        )
        .join(Message, Message.id == MessageFeedback.message_id)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .join(User, User.id == MessageFeedback.user_id)
    )


async def list_recent(
    db: AsyncSession, *, rating: int | None, open_only: bool, limit: int, offset: int
):
    stmt = _with_question()
    if rating is not None:
        stmt = stmt.where(MessageFeedback.rating == rating)
    if open_only:
        stmt = stmt.where(MessageFeedback.correction_id.is_(None))
    stmt = stmt.order_by(MessageFeedback.created_at.desc()).limit(limit).offset(offset)
    return (await db.execute(stmt)).all()


async def get_with_question(db: AsyncSession, feedback_id: uuid.UUID):
    stmt = _with_question().where(MessageFeedback.id == feedback_id)
    return (await db.execute(stmt)).one_or_none()


async def helpful_first_answers(db: AsyncSession, limit: int):
    """Good answers to the first question of a chat: later ones often only make sense
    after what was said before."""
    earlier = aliased(Message)
    is_first = ~(
        select(earlier.id)
        .where(
            earlier.conversation_id == Message.conversation_id,
            earlier.role == "assistant",
            earlier.created_at < Message.created_at,
        )
        .correlate(Message)
        .exists()
    )
    stmt = _with_question().where(
        MessageFeedback.rating == 1, Conversation.agent_id.is_(None), is_first
    )
    return (
        await db.execute(stmt.order_by(MessageFeedback.created_at.desc()).limit(limit))
    ).all()
