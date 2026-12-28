-- Applied by psql on every start (see `db-init` in docker-compose.yml), as the database
-- owner. Fully idempotent. The app itself connects as `openrag_app`, which is subject
-- to the row-level security policies at the end of this file.
\getenv app_password APP_DB_PASSWORD


CREATE EXTENSION IF NOT EXISTS "pgcrypto";   -- gen_random_uuid()
CREATE EXTENSION IF NOT EXISTS "citext";     -- case-insensitive email column

CREATE EXTENSION IF NOT EXISTS "pg_trgm";    -- file name search
CREATE EXTENSION IF NOT EXISTS "btree_gin";  -- ... combined with the tenant

-- Who the current transaction acts for (set by app/core/db.py). Unset => NULL, and
-- every policy then matches nothing.
CREATE OR REPLACE FUNCTION app_tenant() RETURNS uuid LANGUAGE sql STABLE AS
$$ SELECT NULLIF(current_setting('app.tenant_id', true), '')::uuid $$;
-- Sign-in happens before a tenant is known. Opens account tables only, never content.
CREATE OR REPLACE FUNCTION app_is_system() RETURNS boolean LANGUAGE sql STABLE AS
$$ SELECT COALESCE(current_setting('app.scope', true), '') = 'system' $$;

--  Enums 
DO $$ BEGIN
    CREATE TYPE auth_provider AS ENUM ('password', 'google', 'microsoft', 'github');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE doc_status AS ENUM ('pending', 'processing', 'ready', 'failed');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE agent_visibility AS ENUM ('private', 'restricted', 'public');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE agent_version_status AS ENUM ('draft', 'test', 'live', 'archived');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

--  Tenants: a company whose members share a document library 
CREATE TABLE IF NOT EXISTS tenants (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name                 VARCHAR(150) NOT NULL,
    block_prompt_attacks BOOLEAN NOT NULL DEFAULT TRUE,
    mask_personal_data   BOOLEAN NOT NULL DEFAULT FALSE,
    check_answers        BOOLEAN NOT NULL DEFAULT TRUE,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);

--  Core: users 
CREATE TABLE IF NOT EXISTS users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email           CITEXT NOT NULL UNIQUE,
    email_verified  BOOLEAN NOT NULL DEFAULT FALSE,
    password_hash   VARCHAR(255),                       -- NULL for OAuth-only accounts
    display_name    VARCHAR(120),
    avatar_url      VARCHAR(500),                        -- from OAuth provider profile
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    is_superuser    BOOLEAN NOT NULL DEFAULT FALSE,
    last_login_at   TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_users_email ON users (email);

--  OAuth account links 
CREATE TABLE IF NOT EXISTS oauth_accounts (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    provider            auth_provider NOT NULL,
    provider_account_id VARCHAR(255) NOT NULL,          -- 'sub'/'oid'/id from the IdP
    email               CITEXT,                          -- provider-reported email
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_oauth_provider_account UNIQUE (provider, provider_account_id)
);
CREATE INDEX IF NOT EXISTS ix_oauth_user_id ON oauth_accounts (user_id);

--  Conversations (chat sessions) 
CREATE TABLE IF NOT EXISTS conversations (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title       VARCHAR(200) NOT NULL DEFAULT 'New chat',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_conversations_user_id ON conversations (user_id);

--  Documents (one row per uploaded file, vectors live in Qdrant) 
CREATE TABLE IF NOT EXISTS documents (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    filename        VARCHAR(255) NOT NULL,
    content_type    VARCHAR(100) NOT NULL,
    size_bytes      INTEGER NOT NULL,
    sha256          VARCHAR(64) NOT NULL,
    status          doc_status NOT NULL DEFAULT 'pending',
    chunk_count     INTEGER NOT NULL DEFAULT 0,
    error           TEXT,
    storage_path    VARCHAR(500) NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- dedupe identical files within one conversation
    CONSTRAINT uq_document_conv_sha UNIQUE (conversation_id, sha256)
);
CREATE INDEX IF NOT EXISTS ix_documents_conversation_id ON documents (conversation_id);
CREATE INDEX IF NOT EXISTS ix_documents_user_id ON documents (user_id);
CREATE INDEX IF NOT EXISTS ix_documents_sha256 ON documents (sha256);

--  Messages (chat history persisted in Postgres) 
CREATE TABLE IF NOT EXISTS messages (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role            VARCHAR(20) NOT NULL,               -- user | assistant | tool | system
    content         TEXT NOT NULL,
    citations       JSONB,                              -- [{n, document_id, chunk_index, source, section, page, score, text}]
    token_usage     JSONB,                              -- {input, output, total}
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- [{id, tool, label, status, detail}]: what the agent did to produce the answer
ALTER TABLE messages ADD COLUMN IF NOT EXISTS steps JSONB;
-- false: the answer was cut short (stopped by the user, or an error)
ALTER TABLE messages ADD COLUMN IF NOT EXISTS complete BOOLEAN NOT NULL DEFAULT TRUE;
CREATE INDEX IF NOT EXISTS ix_messages_conversation_id ON messages (conversation_id);
CREATE INDEX IF NOT EXISTS ix_messages_conv_created ON messages (conversation_id, created_at);



-- CUSTOM AGENTS

CREATE TABLE IF NOT EXISTS agents (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id           UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name               VARCHAR(150) NOT NULL,
    description        TEXT,
    visibility         agent_visibility NOT NULL DEFAULT 'private',
    public_slug        VARCHAR(64) UNIQUE,                 -- set when shared publicly
    public_key_hash    VARCHAR(64),                        -- sha256 of the access key
    default_version_id UUID,                               -- FK added after agent_versions
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_agents_owner_id ON agents (owner_id);
CREATE INDEX IF NOT EXISTS ix_agents_public_slug ON agents (public_slug);

CREATE TABLE IF NOT EXISTS agent_versions (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    agent_id           UUID NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    parent_version_id  UUID REFERENCES agent_versions(id) ON DELETE SET NULL,
    version_number     INTEGER,                            -- NULL while draft; set on deploy
    status             agent_version_status NOT NULL DEFAULT 'draft',
    system_prompt      TEXT NOT NULL DEFAULT '',
    model              VARCHAR(128),                       -- NULL => global llm.yml chat model
    change_summary     TEXT,                               -- what changed vs parent
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    published_at       TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_agent_versions_agent_id ON agent_versions (agent_id);
-- at most one published version per (agent, number); drafts have NULL number
CREATE UNIQUE INDEX IF NOT EXISTS uq_agent_version_number
    ON agent_versions (agent_id, version_number) WHERE version_number IS NOT NULL;
-- at most one draft per agent
CREATE UNIQUE INDEX IF NOT EXISTS uq_agent_single_draft
    ON agent_versions (agent_id) WHERE status = 'draft';

ALTER TABLE agents
    DROP CONSTRAINT IF EXISTS fk_agents_default_version;
ALTER TABLE agents
    ADD CONSTRAINT fk_agents_default_version
    FOREIGN KEY (default_version_id) REFERENCES agent_versions(id) ON DELETE SET NULL;

CREATE TABLE IF NOT EXISTS agent_documents (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    agent_id     UUID NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    version_id   UUID NOT NULL REFERENCES agent_versions(id) ON DELETE CASCADE,
    owner_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    filename     VARCHAR(255) NOT NULL,
    content_type VARCHAR(100) NOT NULL,
    size_bytes   INTEGER NOT NULL,
    sha256       VARCHAR(64) NOT NULL,
    status       doc_status NOT NULL DEFAULT 'pending',
    chunk_count  INTEGER NOT NULL DEFAULT 0,
    error        TEXT,
    storage_path VARCHAR(500) NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_agent_doc_version_sha UNIQUE (version_id, sha256)
);
CREATE INDEX IF NOT EXISTS ix_agent_documents_version_id ON agent_documents (version_id);
CREATE INDEX IF NOT EXISTS ix_agent_documents_agent_id ON agent_documents (agent_id);

-- Explicit per-user access grants for `restricted` visibility.
CREATE TABLE IF NOT EXISTS agent_access (
    agent_id   UUID NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    user_id    UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (agent_id, user_id)
);

-- Conversations may be bound to an agent + the version they were chatting with.
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS agent_id UUID;
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS agent_version_id UUID;
ALTER TABLE conversations DROP CONSTRAINT IF EXISTS fk_conversations_agent;
ALTER TABLE conversations
    ADD CONSTRAINT fk_conversations_agent
    FOREIGN KEY (agent_id) REFERENCES agents(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS ix_conversations_agent_id ON conversations (agent_id);


-- AUTH SUPPORT TABLES

-- Opaque refresh tokens: stored only as SHA-256 hash, rotated on every refresh,
-- grouped into a family so reuse of a rotated token revokes the whole family.
CREATE TABLE IF NOT EXISTS refresh_tokens (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    family_id   UUID NOT NULL,                          -- shared across a rotation chain
    token_hash  VARCHAR(64) NOT NULL UNIQUE,            -- sha256 hex of the opaque token
    revoked     BOOLEAN NOT NULL DEFAULT FALSE,
    used_at     TIMESTAMPTZ,                            -- set when rotated; reuse => family revoke
    expires_at  TIMESTAMPTZ NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_refresh_tokens_user_id ON refresh_tokens (user_id);
CREATE INDEX IF NOT EXISTS ix_refresh_tokens_family ON refresh_tokens (family_id);

-- Denylist for still-valid access-token JTIs (logout / forced revoke).
CREATE TABLE IF NOT EXISTS revoked_access_tokens (
    jti         VARCHAR(64) PRIMARY KEY,
    user_id     UUID REFERENCES users(id) ON DELETE CASCADE,
    expires_at  TIMESTAMPTZ NOT NULL,                   -- prune rows past this
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_revoked_access_expires ON revoked_access_tokens (expires_at);

-- Personal API keys for programmatic access. Only the SHA-256 hash is stored;
-- key_prefix is the non-secret head shown in listings.
CREATE TABLE IF NOT EXISTS api_keys (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id      UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name         VARCHAR(100) NOT NULL,
    key_prefix   VARCHAR(16) NOT NULL,
    key_hash     VARCHAR(64) NOT NULL UNIQUE,
    last_used_at TIMESTAMPTZ,
    expires_at   TIMESTAMPTZ,                           -- NULL => never expires
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_api_keys_user_id ON api_keys (user_id);

-- Single-use, short-TTL, hashed email-verification tokens.
CREATE TABLE IF NOT EXISTS email_verification_tokens (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash  VARCHAR(64) NOT NULL UNIQUE,
    used        BOOLEAN NOT NULL DEFAULT FALSE,
    expires_at  TIMESTAMPTZ NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_email_verif_user ON email_verification_tokens (user_id);

-- Single-use, short-TTL, hashed password-reset tokens.
CREATE TABLE IF NOT EXISTS password_reset_tokens (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash  VARCHAR(64) NOT NULL UNIQUE,
    used        BOOLEAN NOT NULL DEFAULT FALSE,
    expires_at  TIMESTAMPTZ NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_pwd_reset_user ON password_reset_tokens (user_id);

-- Per-account login failure tracking for progressive backoff / lockout.
CREATE TABLE IF NOT EXISTS login_attempts (
    email           CITEXT PRIMARY KEY,
    failed_count    INTEGER NOT NULL DEFAULT 0,
    locked_until    TIMESTAMPTZ,
    last_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now()
);


-- REDIS-REPLACEMENT TABLES (rate limiting, daily token budget)
-- Fixed-window rate-limit counters. Key encodes route + IP and/or user; the
-- window_start bucketises time so old windows are simply ignored / pruned.
CREATE TABLE IF NOT EXISTS rate_limit_counters (
    bucket_key   VARCHAR(255) NOT NULL,                 -- e.g. "auth:login:ip:1.2.3.4"
    window_start TIMESTAMPTZ NOT NULL,                  -- start of the current window
    count        INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (bucket_key, window_start)
);
CREATE INDEX IF NOT EXISTS ix_rate_limit_window ON rate_limit_counters (window_start);

-- Per-user/day token budget counter (cost guardrail).
CREATE TABLE IF NOT EXISTS token_usage_daily (
    user_id      UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    usage_date   DATE NOT NULL,
    tokens_used  BIGINT NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, usage_date)
);


-- Maintenance helper: prune expired ephemeral rows. Call from a periodic task.
CREATE OR REPLACE FUNCTION prune_expired() RETURNS void AS $$
BEGIN
    DELETE FROM revoked_access_tokens     WHERE expires_at < now();
    DELETE FROM refresh_tokens            WHERE expires_at < now();
    DELETE FROM email_verification_tokens WHERE expires_at < now();
    DELETE FROM password_reset_tokens     WHERE expires_at < now();
    DELETE FROM tenant_invites            WHERE expires_at < now();
    DELETE FROM rate_limit_counters       WHERE window_start < now() - INTERVAL '1 day';
    DELETE FROM token_usage_daily         WHERE usage_date  < (now() - INTERVAL '7 days')::date;
END;
$$ LANGUAGE plpgsql;


-- TENANTS, LIBRARY, FEEDBACK, GUARDRAILS

ALTER TABLE users ADD COLUMN IF NOT EXISTS tenant_id UUID REFERENCES tenants(id) ON DELETE CASCADE;
ALTER TABLE users ADD COLUMN IF NOT EXISTS role VARCHAR(20) NOT NULL DEFAULT 'member'
    CHECK (role IN ('admin', 'member'));
-- accounts from before tenants existed: each becomes the admin of its own company
DO $$
DECLARE u RECORD; t UUID;
BEGIN
    FOR u IN SELECT id, email, display_name FROM users WHERE tenant_id IS NULL LOOP
        INSERT INTO tenants (name) VALUES (left(COALESCE(u.display_name, u.email::text), 150))
            RETURNING id INTO t;
        UPDATE users SET tenant_id = t, role = 'admin' WHERE id = u.id;
    END LOOP;
END $$;
ALTER TABLE users ALTER COLUMN tenant_id SET NOT NULL;
CREATE INDEX IF NOT EXISTS ix_users_tenant ON users (tenant_id);

-- The default fills the column from the transaction's tenant; the policies verify it.
ALTER TABLE conversations   ADD COLUMN IF NOT EXISTS tenant_id UUID DEFAULT app_tenant() REFERENCES tenants(id) ON DELETE CASCADE;
ALTER TABLE documents       ADD COLUMN IF NOT EXISTS tenant_id UUID DEFAULT app_tenant() REFERENCES tenants(id) ON DELETE CASCADE;
ALTER TABLE messages        ADD COLUMN IF NOT EXISTS tenant_id UUID DEFAULT app_tenant() REFERENCES tenants(id) ON DELETE CASCADE;
ALTER TABLE agents          ADD COLUMN IF NOT EXISTS tenant_id UUID DEFAULT app_tenant() REFERENCES tenants(id) ON DELETE CASCADE;
ALTER TABLE agent_versions  ADD COLUMN IF NOT EXISTS tenant_id UUID DEFAULT app_tenant() REFERENCES tenants(id) ON DELETE CASCADE;
ALTER TABLE agent_documents ADD COLUMN IF NOT EXISTS tenant_id UUID DEFAULT app_tenant() REFERENCES tenants(id) ON DELETE CASCADE;
ALTER TABLE agent_access    ADD COLUMN IF NOT EXISTS tenant_id UUID DEFAULT app_tenant() REFERENCES tenants(id) ON DELETE CASCADE;

UPDATE conversations c   SET tenant_id = u.tenant_id FROM users u         WHERE c.tenant_id IS NULL AND u.id = c.user_id;
UPDATE documents d       SET tenant_id = u.tenant_id FROM users u         WHERE d.tenant_id IS NULL AND u.id = d.user_id;
UPDATE messages m        SET tenant_id = c.tenant_id FROM conversations c WHERE m.tenant_id IS NULL AND c.id = m.conversation_id;
UPDATE agents a          SET tenant_id = u.tenant_id FROM users u         WHERE a.tenant_id IS NULL AND u.id = a.owner_id;
UPDATE agent_versions v  SET tenant_id = a.tenant_id FROM agents a        WHERE v.tenant_id IS NULL AND a.id = v.agent_id;
UPDATE agent_documents d SET tenant_id = a.tenant_id FROM agents a        WHERE d.tenant_id IS NULL AND a.id = d.agent_id;
UPDATE agent_access g    SET tenant_id = a.tenant_id FROM agents a        WHERE g.tenant_id IS NULL AND a.id = g.agent_id;

ALTER TABLE conversations   ALTER COLUMN tenant_id SET NOT NULL;
ALTER TABLE documents       ALTER COLUMN tenant_id SET NOT NULL;
ALTER TABLE messages        ALTER COLUMN tenant_id SET NOT NULL;
ALTER TABLE agents          ALTER COLUMN tenant_id SET NOT NULL;
ALTER TABLE agent_versions  ALTER COLUMN tenant_id SET NOT NULL;
ALTER TABLE agent_documents ALTER COLUMN tenant_id SET NOT NULL;
ALTER TABLE agent_access    ALTER COLUMN tenant_id SET NOT NULL;

CREATE INDEX IF NOT EXISTS ix_messages_tenant        ON messages (tenant_id, created_at);
CREATE INDEX IF NOT EXISTS ix_conversations_tenant   ON conversations (tenant_id);
CREATE INDEX IF NOT EXISTS ix_agents_tenant          ON agents (tenant_id);
CREATE INDEX IF NOT EXISTS ix_agent_documents_tenant ON agent_documents (tenant_id);

-- A document without a conversation is in the company library.
ALTER TABLE documents ALTER COLUMN conversation_id DROP NOT NULL;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS page_count INTEGER;          -- NULL: the format has no pages
ALTER TABLE documents ADD COLUMN IF NOT EXISTS flagged_chunks INTEGER NOT NULL DEFAULT 0;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS origin VARCHAR(20) NOT NULL DEFAULT 'upload'; -- upload | correction
ALTER TABLE documents ADD COLUMN IF NOT EXISTS queued_at TIMESTAMPTZ;       -- library: handed to a worker
ALTER TABLE documents ADD COLUMN IF NOT EXISTS stalls INTEGER NOT NULL DEFAULT 0;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS file_type TEXT
    GENERATED ALWAYS AS (lower(substring(filename from '\.([^.]+)$'))) STORED;
ALTER TABLE agent_documents ADD COLUMN IF NOT EXISTS page_count INTEGER;
ALTER TABLE agent_documents ADD COLUMN IF NOT EXISTS flagged_chunks INTEGER NOT NULL DEFAULT 0;
ALTER TABLE agent_documents ADD COLUMN IF NOT EXISTS file_type TEXT
    GENERATED ALWAYS AS (lower(substring(filename from '\.([^.]+)$'))) STORED;

CREATE UNIQUE INDEX IF NOT EXISTS uq_library_sha ON documents (tenant_id, sha256) WHERE conversation_id IS NULL;
CREATE INDEX IF NOT EXISTS ix_documents_tenant_created ON documents (tenant_id, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS ix_documents_name ON documents USING gin (tenant_id, filename gin_trgm_ops);
CREATE INDEX IF NOT EXISTS ix_library_waiting ON documents (tenant_id, created_at)
    WHERE conversation_id IS NULL AND queued_at IS NULL AND status IN ('pending', 'processing');
CREATE INDEX IF NOT EXISTS ix_library_in_flight ON documents (queued_at)
    WHERE conversation_id IS NULL AND queued_at IS NOT NULL AND status IN ('pending', 'processing');

CREATE TABLE IF NOT EXISTS tenant_invites (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   UUID NOT NULL DEFAULT app_tenant() REFERENCES tenants(id) ON DELETE CASCADE,
    email       CITEXT NOT NULL,
    role        VARCHAR(20) NOT NULL DEFAULT 'member' CHECK (role IN ('admin', 'member')),
    token_hash  VARCHAR(64) NOT NULL UNIQUE,
    expires_at  TIMESTAMPTZ NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_invite_email UNIQUE (tenant_id, email)
);
CREATE INDEX IF NOT EXISTS ix_invites_email ON tenant_invites (email);

-- {status: supported | partial | unsupported | unchecked, note}
ALTER TABLE messages ADD COLUMN IF NOT EXISTS grounding JSONB;

CREATE TABLE IF NOT EXISTS message_feedback (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id      UUID NOT NULL DEFAULT app_tenant() REFERENCES tenants(id) ON DELETE CASCADE,
    message_id     UUID NOT NULL UNIQUE REFERENCES messages(id) ON DELETE CASCADE,
    user_id        UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    rating         SMALLINT NOT NULL CHECK (rating IN (-1, 1)),
    comment        TEXT,
    correction_id  UUID REFERENCES documents(id) ON DELETE SET NULL,  -- library entry made from it
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_feedback_tenant ON message_feedback (tenant_id, created_at DESC);

CREATE TABLE IF NOT EXISTS guardrail_events (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   UUID NOT NULL DEFAULT app_tenant() REFERENCES tenants(id) ON DELETE CASCADE,
    user_id     UUID REFERENCES users(id) ON DELETE SET NULL,   -- NULL: public visitor or worker
    kind        VARCHAR(40) NOT NULL,   -- prompt_attack | document_instructions | unsupported_answer
    detail      TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_guardrail_tenant ON guardrail_events (tenant_id, created_at DESC);


-- FUNCTIONS THAT LOOK ACROSS TENANTS
-- They run as the owner, past row-level security, so each returns the bare minimum.

-- Public links name an agent, not a tenant.
CREATE OR REPLACE FUNCTION public_agent_tenant(slug text) RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT tenant_id FROM agents WHERE public_slug = slug AND visibility = 'public' $$;

CREATE OR REPLACE FUNCTION public_slug_taken(slug text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT EXISTS (SELECT 1 FROM agents WHERE public_slug = slug) $$;

-- ILIKE can't use an index under row-level security (it isn't leakproof), so this
-- applies the tenant itself. Callers join the ids to a query the policies do cover.
CREATE OR REPLACE FUNCTION match_documents(pattern text) RETURNS SETOF uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT id FROM documents WHERE tenant_id = app_tenant() AND filename ILIKE pattern $$;

-- Hands out waiting library documents, one per company in turn, so a huge import can't
-- starve the others. Work lost with a crashed worker is offered again, three times.
CREATE OR REPLACE FUNCTION claim_library_documents(max_in_flight integer)
RETURNS TABLE (doc_id uuid, company_id uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE free integer;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext('claim_library_documents'));  -- one at a time

    UPDATE documents d SET
        queued_at = NULL,
        stalls = d.stalls + 1,
        status = CASE WHEN d.stalls >= 2 THEN 'failed'::doc_status ELSE 'pending'::doc_status END,
        error = CASE WHEN d.stalls >= 2 THEN 'Processing kept stopping. Try again.' END
    WHERE d.conversation_id IS NULL AND d.status IN ('pending', 'processing')
      AND d.queued_at < now() - INTERVAL '1 hour';

    SELECT max_in_flight - count(*) INTO free FROM documents d
    WHERE d.conversation_id IS NULL AND d.status IN ('pending', 'processing')
      AND d.queued_at IS NOT NULL;
    IF free <= 0 THEN RETURN; END IF;

    RETURN QUERY
    WITH picked AS (
        SELECT w.id FROM tenants t CROSS JOIN LATERAL (
            SELECT q.id, row_number() OVER (ORDER BY q.created_at) AS turn FROM (
                SELECT d.id, d.created_at FROM documents d
                WHERE d.tenant_id = t.id AND d.conversation_id IS NULL
                  AND d.queued_at IS NULL AND d.status IN ('pending', 'processing')
                ORDER BY d.created_at LIMIT free
            ) q
        ) w ORDER BY w.turn LIMIT free
    )
    UPDATE documents d SET queued_at = now() FROM picked WHERE d.id = picked.id
    RETURNING d.id, d.tenant_id;
END $$;

-- Counts per company for the operator of the server. No names of files or people.
CREATE OR REPLACE FUNCTION company_totals()
RETURNS TABLE (id uuid, name varchar, created_at timestamptz, members bigint,
               documents bigint, pages bigint, chunks bigint, bytes bigint, waiting bigint, failed bigint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT t.id, t.name, t.created_at,
           (SELECT count(*) FROM users u WHERE u.tenant_id = t.id),
           count(d.id), COALESCE(sum(d.page_count), 0)::bigint,
           COALESCE(sum(d.chunk_count), 0)::bigint, COALESCE(sum(d.size_bytes), 0)::bigint,
           count(*) FILTER (WHERE d.status IN ('pending', 'processing')),
           count(*) FILTER (WHERE d.status = 'failed')
    FROM tenants t LEFT JOIN documents d ON d.tenant_id = t.id
    GROUP BY t.id ORDER BY count(d.id) DESC
$$;


-- THE APP'S OWN LOGIN + ROW-LEVEL SECURITY

SELECT 'CREATE ROLE openrag_app' WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'openrag_app')
\gexec
ALTER ROLE openrag_app WITH LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD :'app_password';
GRANT USAGE ON SCHEMA public TO openrag_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO openrag_app;

REVOKE EXECUTE ON FUNCTION public_agent_tenant(text), public_slug_taken(text), match_documents(text),
    claim_library_documents(integer), company_totals() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public_agent_tenant(text), public_slug_taken(text), match_documents(text),
    claim_library_documents(integer), company_totals() TO openrag_app;

DO $$
DECLARE t text;
BEGIN
    -- content: only ever the current tenant
    FOREACH t IN ARRAY ARRAY['conversations', 'documents', 'messages', 'agents', 'agent_versions',
                             'agent_documents', 'agent_access', 'message_feedback', 'guardrail_events'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (tenant_id = (SELECT app_tenant())) '
                       'WITH CHECK (tenant_id = (SELECT app_tenant()))', t);
    END LOOP;
    -- accounts: the current tenant, or sign-in
    FOREACH t IN ARRAY ARRAY['users', 'tenant_invites'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON %I USING '
                       '((SELECT app_is_system()) OR tenant_id = (SELECT app_tenant()))', t);
    END LOOP;
    -- belongs to a user; the subquery is itself limited by the policy on users
    FOREACH t IN ARRAY ARRAY['oauth_accounts', 'refresh_tokens', 'revoked_access_tokens', 'api_keys',
                             'email_verification_tokens', 'password_reset_tokens', 'token_usage_daily'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON %I USING ((SELECT app_is_system()) OR '
                       'EXISTS (SELECT 1 FROM users u WHERE u.id = %I.user_id))', t, t);
    END LOOP;
END $$;
ALTER TABLE tenants ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON tenants;
CREATE POLICY tenant_isolation ON tenants USING ((SELECT app_is_system()) OR id = (SELECT app_tenant()));
