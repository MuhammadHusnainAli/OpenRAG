"""Prepares the database server, then brings the schema up to date.

    python -m migrations.run

Runs before anything else starts, on every deploy. Safe to run again, and safe when two
deploys overlap: the second waits for the first. Needs the owner's login; the services
never get it.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy import create_engine, make_url

_LOCK = 7_201_944       # any number, as long as every deploy uses the same one
APP_ROLE = "openrag_app"
# other services that share the server: each gets a database only it can open
_NEIGHBOURS = {"kong": "KONG_DB_PASSWORD", "langfuse": "LANGFUSE_DB_PASSWORD"}


def _connect(url, database: str | None = None, attempts: int = 30) -> psycopg.Connection:
    for attempt in range(attempts):
        try:
            return psycopg.connect(
                host=url.host, port=url.port or 5432, user=url.username, password=url.password,
                dbname=database or url.database, autocommit=True, connect_timeout=5,
            )
        except psycopg.OperationalError as exc:
            if attempt == attempts - 1:
                sys.exit(f"The database can't be reached: {exc}")
            time.sleep(2)
    raise AssertionError


def _role(db: psycopg.Connection, name: str, password: str) -> None:
    if not db.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,)).fetchone():
        db.execute(sql.SQL("CREATE ROLE {}").format(sql.Identifier(name)))
    db.execute(
        sql.SQL(
            "ALTER ROLE {} WITH LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD {}"
        ).format(sql.Identifier(name), sql.Literal(password))
    )


def _close(db: psycopg.Connection, database: str) -> None:
    """By default every login may open every database."""
    db.execute(
        sql.SQL("REVOKE CONNECT ON DATABASE {} FROM PUBLIC").format(sql.Identifier(database))
    )


def _prepare_server(db: psycopg.Connection, database: str) -> None:
    _role(db, APP_ROLE, os.environ["APP_DB_PASSWORD"])
    _close(db, database)
    db.execute(
        sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
            sql.Identifier(database), sql.Identifier(APP_ROLE)
        )
    )
    for name, variable in _NEIGHBOURS.items():
        if not (password := os.environ.get(variable)):
            continue
        _role(db, name, password)
        if not db.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
            db.execute(sql.SQL("CREATE DATABASE {0} OWNER {0}").format(sql.Identifier(name)))
            print(f"created database {name}")
        _close(db, name)


def _grant(db: psycopg.Connection) -> None:
    """Also covers tables that later migrations create. Row-level security still applies."""
    role = sql.Identifier(APP_ROLE)
    for statement in (
        "GRANT USAGE ON SCHEMA public TO {}",
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {}",
        "GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO {}",
        "REVOKE ALL ON alembic_version FROM {}",
    ):
        db.execute(sql.SQL(statement).format(role))


def config() -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parent))
    return cfg


def main() -> None:
    url = make_url(os.environ["OWNER_DATABASE_URL"]).set(drivername="postgresql+psycopg")
    # Held until the connection closes. Locks count per database and logins are shared by the
    # whole server, so everyone takes it in the database that every server has.
    with _connect(url, "postgres") as lock, _connect(url) as db:
        lock.execute("SELECT pg_advisory_lock(%s)", (_LOCK,))
        _prepare_server(db, url.database)
        engine = create_engine(
            url,
            # give up instead of blocking the running app behind a lock we can't get
            connect_args={"options": "-c lock_timeout=30s -c client_min_messages=warning"},
        )
        with engine.connect() as connection:
            cfg = config()
            cfg.attributes["connection"] = connection
            command.upgrade(cfg, "head")
        engine.dispose()
        _grant(db)
        [version] = db.execute("SELECT version_num FROM alembic_version").fetchone()
    print(f"database is at migration {version}")


if __name__ == "__main__":
    main()
