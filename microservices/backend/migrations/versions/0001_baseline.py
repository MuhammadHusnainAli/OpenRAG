"""Everything up to the introduction of migrations."""

from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    sql = (Path(__file__).parents[1] / "sql" / "0001_baseline.sql").read_text(encoding="utf-8")
    # the driver's own call: SQLAlchemy would read ':name' as a parameter
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError("This is the first version.")
