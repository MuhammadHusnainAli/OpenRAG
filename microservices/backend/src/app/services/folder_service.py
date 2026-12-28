"""Folders in the company library. Any member can make one; the person who made it
and the company's admins can rename, move or remove it. Only an empty folder can be
removed, so nothing in the library ever disappears with a folder."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.models import Document, LibraryFolder, User
from app.services.errors import NotFound, ServiceError

_TAKEN = "A folder with this name is already there."


def _taken() -> ServiceError:
    return ServiceError(_TAKEN, status_code=409, code="folder_exists")


async def list_all(db: AsyncSession) -> list[dict]:
    stmt = select(LibraryFolder).order_by(func.lower(LibraryFolder.name))
    folders = (await db.scalars(stmt)).all()
    counts = dict(
        (await db.execute(
            select(Document.folder_id, func.count())
            .where(Document.conversation_id.is_(None), Document.folder_id.is_not(None),
                   Document.origin == "upload")
            .group_by(Document.folder_id)
        )).all()
    )
    return [
        {"id": f.id, "parent_id": f.parent_id, "name": f.name, "created_by": f.created_by,
         "created_at": f.created_at, "documents": counts.get(f.id, 0)}
        for f in folders
    ]


async def get(db: AsyncSession, folder_id: uuid.UUID) -> LibraryFolder:
    if (folder := await db.get(LibraryFolder, folder_id)) is None:
        raise NotFound("Folder not found.")
    return folder


async def _check_parent(db: AsyncSession, parent_id: uuid.UUID | None) -> None:
    if parent_id is not None:
        await get(db, parent_id)


async def create(
    db: AsyncSession, user: User, name: str, parent_id: uuid.UUID | None
) -> LibraryFolder:
    await _check_parent(db, parent_id)
    folder = LibraryFolder(id=uuid.uuid4(), name=name.strip(), parent_id=parent_id,
                           created_by=user.id)
    try:
        async with db.begin_nested():
            db.add(folder)
    except IntegrityError as exc:
        raise _taken() from exc
    await db.refresh(folder)
    return folder


def _may_change(user: User, folder: LibraryFolder) -> None:
    if folder.created_by != user.id and user.role != "admin":
        raise ServiceError(
            "Only an admin or the person who made this folder can do this.",
            status_code=403, code="forbidden",
        )


async def update(
    db: AsyncSession, user: User, folder_id: uuid.UUID, *, name: str | None,
    move: bool, parent_id: uuid.UUID | None,
) -> LibraryFolder:
    folder = await get(db, folder_id)
    _may_change(user, folder)
    if move:
        # walk up from the new place: it must not be the folder itself or inside it
        cursor = parent_id
        while cursor is not None:
            if cursor == folder.id:
                raise ServiceError("A folder can't go inside itself.", code="folder_cycle")
            cursor = (await get(db, cursor)).parent_id
        folder.parent_id = parent_id
    if name is not None:
        folder.name = name.strip()
    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError as exc:
        raise _taken() from exc
    return folder


async def delete(db: AsyncSession, user: User, folder_id: uuid.UUID) -> None:
    folder = await get(db, folder_id)
    _may_change(user, folder)
    inside = await db.scalar(select(func.count()).where(Document.folder_id == folder.id))
    sub = await db.scalar(select(func.count()).where(LibraryFolder.parent_id == folder.id))
    if inside or sub:
        raise ServiceError(
            "Move or delete what is inside first.", status_code=409, code="folder_not_empty"
        )
    await db.delete(folder)
    await db.flush()
