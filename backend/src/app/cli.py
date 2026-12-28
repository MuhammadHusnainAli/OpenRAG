"""Commands for whoever runs the server.

    docker compose run --rm -v /path/to/files:/import:ro backend \\
        python -m app.cli import /import --as someone@company.com
    docker compose exec backend python -m app.cli make-operator someone@company.com
    docker compose exec backend python -m app.cli evaluate --as someone@company.com
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections.abc import Iterator

from app.core.db import engine, system_session, tenant_session
from app.data.models import User
from app.data.repositories import feedback as feedback_repo
from app.data.repositories import users as user_repo
from app.rag.parsing import ALLOWED_TYPES
from app.rag.search import library_scope, search
from app.services import library_service
from app.utils.files import UploadRejected

_PARALLEL = 8
_TOP_K = 8


async def _user(email: str) -> User:
    async with system_session() as db:
        user = await user_repo.get_by_email(db, email.lower())
    if user is None:
        sys.exit(f"No account with the address {email}.")
    return user


def _files(folder: str) -> Iterator[str]:
    for root, dirs, names in os.walk(folder):
        dirs.sort()
        for name in sorted(names):
            if os.path.splitext(name)[1].lower() in ALLOWED_TYPES:
                yield os.path.join(root, name)


async def import_folder(folder: str, email: str) -> None:
    """Adds every supported file below a folder to the library of the user's company.
    Can be stopped and started again: files the library already has are skipped."""
    if not os.path.isdir(folder):
        sys.exit(f"{folder} is not a folder.")
    user = await _user(email)
    counts = {"added": 0, "already there": 0, "rejected": 0}
    paths = _files(folder)      # shared by the tasks below: each takes the next file

    async def work() -> None:
        for path in paths:
            try:
                async with tenant_session(user.tenant_id) as db:
                    created = await library_service.import_local(db, user, path)
                    await db.commit()
                counts["added" if created else "already there"] += 1
            except (UploadRejected, OSError) as exc:
                counts["rejected"] += 1
                print(f"rejected: {path}: {exc}", file=sys.stderr)
            if sum(counts.values()) % 1000 == 0:
                print(", ".join(f"{n:,} {what}" for what, n in counts.items()), flush=True)

    await asyncio.gather(*(work() for _ in range(_PARALLEL)))
    print(", ".join(f"{n:,} {what}" for what, n in counts.items()))
    print("Added files are processed in the background; the Library page shows progress.")


async def make_operator(email: str) -> None:
    """Lets a user see the counts of every company on this server."""
    async with system_session() as db:
        user = await user_repo.get_by_email(db, email.lower())
        if user is None:
            sys.exit(f"No account with the address {email}.")
        user.is_superuser = True
        await db.commit()
    print(f"{email} now operates this server.")


async def evaluate(email: str, limit: int) -> None:
    """Replays questions whose answers were rated helpful and checks whether search
    still finds the library documents those answers cited."""
    user = await _user(email)
    async with tenant_session(user.tenant_id) as db:
        rows = await feedback_repo.helpful_first_answers(db, limit)
    scope = library_scope(tenant_id=str(user.tenant_id))
    ranks: list[int | None] = []
    for row in rows:
        expected = {c["document_id"] for c in row.Message.citations or []}
        if not expected or not row.question:
            continue
        hits = await search(scope, row.question, top_k=_TOP_K)
        rank = next((i for i, h in enumerate(hits, 1) if h["document_id"] in expected), None)
        ranks.append(rank)
        if rank is None:
            print(f"missed: {row.question[:100]}")
    if not ranks:
        sys.exit("No helpful answers with sources yet. Rate some answers first.")
    found = [r for r in ranks if r]
    print(f"questions:     {len(ranks)}")
    print(f"found in top {_TOP_K}: {len(found) / len(ranks):.0%}")
    print(f"mean reciprocal rank: {sum(1 / r for r in found) / len(ranks):.2f}")


async def _main(args: argparse.Namespace) -> None:
    try:
        if args.command == "import":
            await import_folder(args.folder, args.email)
        elif args.command == "make-operator":
            await make_operator(args.email)
        else:
            await evaluate(args.email, args.limit)
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("import", help="add a folder of files to a company's library")
    p.add_argument("folder")
    p.add_argument("--as", dest="email", required=True, help="who the files belong to")
    p = commands.add_parser("make-operator", help="let a user see all companies' counts")
    p.add_argument("email")
    p = commands.add_parser("evaluate", help="measure search against helpful answers")
    p.add_argument("--as", dest="email", required=True, help="any member of the company")
    p.add_argument("--limit", type=int, default=200)
    asyncio.run(_main(parser.parse_args()))


if __name__ == "__main__":
    main()
