"""Guardrails per agent version, and two more switches per company."""

from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.execute("""
    ALTER TABLE tenants
        ADD COLUMN grounded_only BOOLEAN NOT NULL DEFAULT FALSE,
        ADD COLUMN screen_harm   BOOLEAN NOT NULL DEFAULT FALSE;
    -- app/guardrails/policy.py: AgentGuardrails. {} = the company's settings
    ALTER TABLE agent_versions ADD COLUMN guardrails JSONB NOT NULL DEFAULT '{}';
    """)


def downgrade() -> None:
    raise NotImplementedError("Restore a backup instead: ./start.sh restore FOLDER")
