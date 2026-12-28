"""Alembic's entry point. The schema is written in SQL, not derived from the models:
row-level security, functions and partial indexes have no equivalent there.
``tests/e2e/test_migrations.py`` checks that the two agree."""

import os

from alembic import context
from sqlalchemy import create_engine


def _run(connection) -> None:
    # each migration commits on its own: an interrupted deploy continues where it stopped
    context.configure(connection=connection, transaction_per_migration=True)
    with context.begin_transaction():
        context.run_migrations()


if (existing := context.config.attributes.get("connection")) is not None:
    _run(existing)
else:
    with create_engine(os.environ["OWNER_DATABASE_URL"]).connect() as connection:
        _run(connection)
