CREATE TABLE IF NOT EXISTS tenants (
    id TEXT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_users_tenant_id ON users (tenant_id);

CREATE TABLE IF NOT EXISTS identities (
    issuer TEXT NOT NULL,
    subject TEXT NOT NULL,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    binding_id UUID NOT NULL UNIQUE,
    PRIMARY KEY (issuer, subject)
);

CREATE INDEX IF NOT EXISTS idx_identities_user_id ON identities (user_id);

CREATE TABLE IF NOT EXISTS groups (
    id TEXT NOT NULL,
    tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    PRIMARY KEY (tenant_id, id)
);

CREATE TABLE IF NOT EXISTS memberships (
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    group_id TEXT NOT NULL,
    PRIMARY KEY (user_id, group_id)
);

CREATE INDEX IF NOT EXISTS idx_memberships_group_id ON memberships (group_id);

CREATE TABLE IF NOT EXISTS roles (
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    PRIMARY KEY (user_id, tenant_id, role)
);

CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    classification TEXT NOT NULL CHECK (classification IN ('internal', 'confidential', 'restricted')),
    source_type TEXT NOT NULL CHECK (source_type IN ('md', 'pdf', 'docx')),
    category TEXT NOT NULL DEFAULT 'general',
    content_hash TEXT NOT NULL,
    embedding_fingerprint TEXT,
    normalized_hash TEXT,
    acl_fingerprint TEXT,
    author TEXT,
    updated_at TIMESTAMPTZ,
    family_id TEXT,
    version INTEGER NOT NULL DEFAULT 1,
    duplicate_of TEXT REFERENCES documents(id),
    pii_counts JSONB NOT NULL DEFAULT '{}'::jsonb,
    source_ref TEXT,
    deleted_at TIMESTAMPTZ,
    UNIQUE (tenant_id, family_id, version)
);

CREATE INDEX IF NOT EXISTS idx_documents_tenant_id ON documents (tenant_id);
CREATE INDEX IF NOT EXISTS idx_documents_family_id ON documents (tenant_id, family_id);

CREATE INDEX IF NOT EXISTS idx_documents_dedup
    ON documents (tenant_id, normalized_hash, acl_fingerprint, classification)
    WHERE deleted_at IS NULL AND duplicate_of IS NULL;
CREATE INDEX IF NOT EXISTS idx_documents_duplicate_of
    ON documents (duplicate_of) WHERE duplicate_of IS NOT NULL;

CREATE TABLE IF NOT EXISTS document_files (
    document_id TEXT PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    content BYTEA NOT NULL,
    size_bytes INTEGER NOT NULL CHECK (size_bytes = octet_length(content))
);

CREATE TABLE IF NOT EXISTS document_acl (
    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    principal_type TEXT NOT NULL CHECK (principal_type IN ('user', 'group')),
    principal_id TEXT NOT NULL,
    effect TEXT NOT NULL CHECK (effect IN ('allow', 'deny')),
    PRIMARY KEY (document_id, principal_type, principal_id, effect)
);

CREATE INDEX IF NOT EXISTS idx_document_acl_document_id ON document_acl (document_id);

CREATE TABLE IF NOT EXISTS sections (
    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    ord INTEGER NOT NULL,
    location TEXT NOT NULL,
    text TEXT NOT NULL,
    PRIMARY KEY (document_id, ord)
);

CREATE TABLE IF NOT EXISTS chunks (
    id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    ord INTEGER NOT NULL,
    section_ord INTEGER NOT NULL,
    location TEXT NOT NULL,
    text TEXT NOT NULL,
    embed_text TEXT NOT NULL,
    strategy TEXT NOT NULL DEFAULT 'structure_prefix',
    classification TEXT NOT NULL CHECK (classification IN ('internal', 'confidential', 'restricted')),
    embedding vector(:embed_dim) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_chunks_document_id ON chunks (document_id);
CREATE INDEX IF NOT EXISTS idx_chunks_tenant_id ON chunks (tenant_id);
CREATE INDEX IF NOT EXISTS idx_chunks_embed_text_trgm ON chunks USING gin (embed_text gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_chunks_embedding_hnsw ON chunks USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS audit_events (
    id BIGSERIAL PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    action TEXT NOT NULL,
    decision TEXT NOT NULL,
    reason_code TEXT NOT NULL,
    document_ids TEXT[] NOT NULL DEFAULT '{}'::text[],
    meta JSONB NOT NULL DEFAULT '{}'::jsonb,
    at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_audit_events_tenant_at ON audit_events (tenant_id, at DESC);

CREATE TABLE IF NOT EXISTS usage_events (
    id BIGSERIAL PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    model TEXT NOT NULL,
    route TEXT NOT NULL,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    latency_ms DOUBLE PRECISION NOT NULL,
    at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_usage_events_tenant_at ON usage_events (tenant_id, at DESC);
