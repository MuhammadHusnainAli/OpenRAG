"""Test questions per agent, runs over them, and a minimum score to go live."""

from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.execute("""
    ALTER TABLE agents ADD COLUMN min_score SMALLINT NOT NULL DEFAULT 0
        CHECK (min_score BETWEEN 0 AND 100);        -- percent; 0: no evaluation needed

    CREATE TABLE eval_cases (
        id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id  UUID NOT NULL DEFAULT app_tenant() REFERENCES tenants(id) ON DELETE CASCADE,
        agent_id   UUID NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
        question   TEXT NOT NULL,
        expected   TEXT NOT NULL DEFAULT '',        -- what a good answer says
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    );
    CREATE INDEX ix_eval_cases_agent ON eval_cases (agent_id, created_at);
    CREATE INDEX ix_eval_cases_tenant ON eval_cases (tenant_id);

    CREATE TABLE eval_runs (
        id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id   UUID NOT NULL DEFAULT app_tenant() REFERENCES tenants(id) ON DELETE CASCADE,
        agent_id    UUID NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
        version_id  UUID NOT NULL REFERENCES agent_versions(id) ON DELETE CASCADE,
        started_by  UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,   -- pays for it
        fingerprint CHAR(64) NOT NULL,              -- of what was tested
        status      VARCHAR(10) NOT NULL DEFAULT 'running'
                    CHECK (status IN ('running', 'done', 'failed')),
        error       TEXT,
        plan        JSONB NOT NULL,                 -- the questions, as they were at the start
        score       SMALLINT,                       -- percent that passed; the rest: percent of
        correct     SMALLINT,                       -- those it could be decided for
        grounded    SMALLINT,
        safe        SMALLINT,
        created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
        finished_at TIMESTAMPTZ
    );
    CREATE INDEX ix_eval_runs_agent ON eval_runs (agent_id, created_at DESC);
    CREATE INDEX ix_eval_runs_version ON eval_runs (version_id);
    CREATE INDEX ix_eval_runs_tenant ON eval_runs (tenant_id);

    CREATE TABLE eval_results (
        run_id     UUID NOT NULL REFERENCES eval_runs(id) ON DELETE CASCADE,
        position   SMALLINT NOT NULL,               -- in the run's plan
        tenant_id  UUID NOT NULL DEFAULT app_tenant() REFERENCES tenants(id) ON DELETE CASCADE,
        answer     TEXT NOT NULL,
        passed     BOOLEAN NOT NULL,
        correct    BOOLEAN,                         -- NULL: nothing to decide it by
        grounded   BOOLEAN,
        safe       BOOLEAN,
        note       TEXT NOT NULL DEFAULT '',
        PRIMARY KEY (run_id, position)
    );
    CREATE INDEX ix_eval_results_tenant ON eval_results (tenant_id);

    DO $$ DECLARE t text; BEGIN
        FOREACH t IN ARRAY ARRAY['eval_cases', 'eval_runs', 'eval_results'] LOOP
            EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
            EXECUTE format('CREATE POLICY tenant_isolation ON %I '
                           'USING (tenant_id = (SELECT app_tenant())) '
                           'WITH CHECK (tenant_id = (SELECT app_tenant()))', t);
        END LOOP;
    END $$;
    """)


def downgrade() -> None:
    raise NotImplementedError("Restore a backup instead: ./start.sh restore FOLDER")
