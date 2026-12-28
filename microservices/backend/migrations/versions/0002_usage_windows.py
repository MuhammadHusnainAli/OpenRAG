"""Token use in five-minute buckets, for rolling limits; limits per company."""

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.execute("""
    CREATE TABLE token_usage (
        user_id   UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        bucket    TIMESTAMPTZ NOT NULL,             -- start of the five minutes
        tenant_id UUID NOT NULL DEFAULT app_tenant() REFERENCES tenants(id) ON DELETE CASCADE,
        tokens    BIGINT NOT NULL,
        PRIMARY KEY (user_id, bucket)
    );
    CREATE INDEX ix_token_usage_tenant_bucket ON token_usage (tenant_id, bucket);
    ALTER TABLE token_usage ENABLE ROW LEVEL SECURITY;
    CREATE POLICY tenant_isolation ON token_usage
        USING (tenant_id = (SELECT app_tenant())) WITH CHECK (tenant_id = (SELECT app_tenant()));

    -- the old table stays for one release: the previous version still writes to it
    INSERT INTO token_usage (user_id, bucket, tenant_id, tokens)
        SELECT d.user_id, d.usage_date::timestamptz, u.tenant_id, d.tokens_used
        FROM token_usage_daily d JOIN users u ON u.id = d.user_id WHERE d.tokens_used > 0;

    -- per person in this company; NULL: the server's setting, 0: no limit
    ALTER TABLE tenants
        ADD COLUMN limit_5h  BIGINT CHECK (limit_5h  >= 0),
        ADD COLUMN limit_24h BIGINT CHECK (limit_24h >= 0),
        ADD COLUMN limit_7d  BIGINT CHECK (limit_7d  >= 0);

    CREATE OR REPLACE FUNCTION prune_expired() RETURNS void AS $$
    BEGIN
        DELETE FROM revoked_access_tokens     WHERE expires_at < now();
        DELETE FROM refresh_tokens            WHERE expires_at < now();
        DELETE FROM email_verification_tokens WHERE expires_at < now();
        DELETE FROM password_reset_tokens     WHERE expires_at < now();
        DELETE FROM tenant_invites            WHERE expires_at < now();
        DELETE FROM rate_limit_counters       WHERE window_start < now() - INTERVAL '1 day';
        DELETE FROM token_usage_daily         WHERE usage_date < (now() - INTERVAL '7 days')::date;
    END;
    $$ LANGUAGE plpgsql;

    -- token_usage belongs to companies, and the clean-up job acts for none
    CREATE FUNCTION prune_token_usage() RETURNS void
    LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS
    $$ DELETE FROM token_usage WHERE bucket < now() - INTERVAL '31 days' $$;
    REVOKE EXECUTE ON FUNCTION prune_token_usage() FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION prune_token_usage() TO openrag_app;
    """)


def downgrade() -> None:
    raise NotImplementedError("Restore a backup instead: ./start.sh restore FOLDER")
