"""A database reaches the current schema from nothing, and from before there were migrations."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.data.models import Base
from migrations.run import config
from tests._support import as_owner, owner_engine

pytestmark = pytest.mark.e2e
_OLD = Path(__file__).parent / "schema_before_migrations.sql"


def _run(database: str) -> str:
    url = owner_engine.url.set(database=database).render_as_string(hide_password=False)
    done = subprocess.run(
        [sys.executable, "-m", "migrations.run"],
        env={**os.environ, "OWNER_DATABASE_URL": url, "APP_DB_PASSWORD": "app-password"},
        capture_output=True, text=True, timeout=60,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    return done.stdout


@pytest.fixture
async def old_database():
    """As the first release left it, with a little of everything in it."""
    name = "before_migrations"
    admin = owner_engine.execution_options(isolation_level="AUTOCOMMIT")
    async with admin.connect() as db:
        await db.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        await db.execute(text(f"CREATE DATABASE {name}"))
    engine = create_async_engine(owner_engine.url.set(database=name))
    async with engine.connect() as db:
        raw = (await db.get_raw_connection()).driver_connection
        await raw.execute(_OLD.read_text(encoding="utf-8"))
        await raw.execute(
            """
            INSERT INTO users (id, email, display_name) VALUES
                ('00000000-0000-0000-0000-00000000000a', 'a@example.com', 'Ann'),
                ('00000000-0000-0000-0000-00000000000b', 'b@example.com', NULL);
            INSERT INTO conversations (id, user_id) VALUES
                ('00000000-0000-0000-0000-0000000000c1', '00000000-0000-0000-0000-00000000000a');
            INSERT INTO messages (conversation_id, role, content) VALUES
                ('00000000-0000-0000-0000-0000000000c1', 'user', 'hi');
            INSERT INTO documents (conversation_id, user_id, filename, content_type, size_bytes,
                                   sha256, status, storage_path) VALUES
                ('00000000-0000-0000-0000-0000000000c1', '00000000-0000-0000-0000-00000000000a',
                 'Report.PDF', 'application/pdf', 5, 'x', 'ready', '/x');
            INSERT INTO agents (owner_id, name) VALUES
                ('00000000-0000-0000-0000-00000000000a', 'Agent');
            """
        )
    yield name, engine
    await engine.dispose()
    async with admin.connect() as db:
        await db.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))


async def test_an_old_database_is_upgraded_and_keeps_its_data(old_database):
    name, engine = old_database
    head = ScriptDirectory.from_config(config()).get_current_head()
    for _ in range(2):      # every deploy runs it again
        assert f"at migration {head}" in _run(name)
        async with engine.connect() as db:
            users = (await db.execute(text(
                "SELECT email, role, t.name FROM users u JOIN tenants t ON t.id = u.tenant_id "
                "ORDER BY email"))).all()
            assert [tuple(u) for u in users] == [
                ("a@example.com", "admin", "Ann"), ("b@example.com", "admin", "b@example.com")
            ]
            for table, owner in (("documents", "user_id"), ("agents", "owner_id")):
                same = await db.scalar(text(
                    f"SELECT bool_and(x.tenant_id = u.tenant_id) FROM {table} x "
                    f"JOIN users u ON u.id = x.{owner}"))
                assert same is True
            assert await db.scalar(text("SELECT file_type FROM documents")) == "pdf"


async def test_overlapping_deploys_wait_for_each_other(old_database):
    name, _engine = old_database
    head = ScriptDirectory.from_config(config()).get_current_head()
    results = await asyncio.gather(
        *(asyncio.to_thread(_run, db) for db in (name, name, owner_engine.url.database, name))
    )
    assert all(f"at migration {head}" in out for out in results)


async def test_both_ways_lead_to_the_same_schema(old_database):
    name, engine = old_database
    _run(name)
    query = ("SELECT table_name, column_name, data_type, is_nullable FROM "
             "information_schema.columns WHERE table_schema = 'public' ORDER BY 1, 2")
    async with engine.connect() as db:
        upgraded = {tuple(r) for r in (await db.execute(text(query))).all()}
    assert upgraded == {tuple(r) for r in await as_owner(query)}


async def test_the_models_match_the_database():
    rows = await as_owner(
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE table_schema = 'public'"
    )
    actual = {tuple(r) for r in rows}
    wanted = {(t.name, c.name) for t in Base.metadata.sorted_tables for c in t.columns}
    assert wanted - actual == set()


async def test_the_app_cannot_change_the_schema_version():
    [(allowed,)] = await as_owner(
        "SELECT has_table_privilege('openrag_app', 'alembic_version', 'UPDATE')"
    )
    assert allowed is False
