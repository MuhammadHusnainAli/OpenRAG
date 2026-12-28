"""Folders in the company library, and suggested questions on an agent."""

from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.execute("""
    ALTER TABLE agents ADD COLUMN starter_questions JSONB NOT NULL DEFAULT '[]'::jsonb;

    CREATE TABLE library_folders (
        id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id  UUID NOT NULL DEFAULT app_tenant() REFERENCES tenants(id) ON DELETE CASCADE,
        parent_id  UUID REFERENCES library_folders(id) ON DELETE RESTRICT,   -- NULL: top level
        name       VARCHAR(120) NOT NULL,
        created_by UUID REFERENCES users(id) ON DELETE SET NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    );
    CREATE UNIQUE INDEX ux_library_folders_name ON library_folders
        (tenant_id, COALESCE(parent_id, '00000000-0000-0000-0000-000000000000'::uuid), lower(name));
    CREATE INDEX ix_library_folders_parent ON library_folders (parent_id);

    ALTER TABLE library_folders ENABLE ROW LEVEL SECURITY;
    CREATE POLICY tenant_isolation ON library_folders
        USING (tenant_id = (SELECT app_tenant()))
        WITH CHECK (tenant_id = (SELECT app_tenant()));

    ALTER TABLE documents
        ADD COLUMN folder_id UUID REFERENCES library_folders(id) ON DELETE RESTRICT;
    CREATE INDEX ix_documents_folder ON documents (folder_id) WHERE folder_id IS NOT NULL;
    """)


def downgrade() -> None:
    raise NotImplementedError("Restore a backup instead: ./start.sh restore FOLDER")
