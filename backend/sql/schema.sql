-- Runs automatically on the first start of a fresh Postgres volume  if mounted into /docker-entrypoint-initdb.d by compose.yml.
-- To re-run: docker compose down -v && docker compose up -d

CREATE EXTENSION IF NOT EXISTS vector;

-- Embedding size matches sentence-transformers/all-MiniLM-L6-v2 (384).

-- Seed data (loaded by scripts/ingest.py): backend/seed/tickets.csv (tickets) and
-- backend/seed/kb_articles.csv + kb_chunks.csv (knowledge base).
-- Every ticket is a standalone row. Which tickets are duplicates of each other is
-- evaluation ground truth and lives only in backend/seed/clusters.json.
-- Category / intent / priority values follow that data's fixed taxonomy.

-- ---------------------------------------------------------------------------
-- Ticket history + new tickets
-- ---------------------------------------------------------------------------
CREATE TABLE tickets (
    id                TEXT PRIMARY KEY,                -- T-10001 ...
    title             TEXT NOT NULL,
    description       TEXT NOT NULL DEFAULT '',
    symptoms          TEXT,
    affected_services TEXT[] NOT NULL DEFAULT '{}',    -- all services named on the ticket
    service           TEXT,                            -- primary service = affected_services[1]
    environment       TEXT,                            -- prod / staging / dev; not in seed data
    assignment_group  TEXT,
    category          TEXT
                      CHECK (category IN ('Access & Identity', 'Email & Collaboration',
                                          'Network & VPN', 'Software & OS', 'Hardware',
                                          'Business Applications', 'Database & Server', 'Security')),
    subcategory       TEXT,
    intent            TEXT
                      CHECK (intent IN ('Incident', 'Service Request', 'Question', 'Change Request')),
    priority          TEXT CHECK (priority IN ('P1', 'P2', 'P3', 'P4')),
    status            TEXT NOT NULL DEFAULT 'open'
                      CHECK (status IN ('open', 'in_progress', 'resolved', 'closed')),
    sensitivity       TEXT NOT NULL DEFAULT 'internal'
                      CHECK (sensitivity IN ('public', 'internal', 'restricted')),
    resolution_notes  TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at       TIMESTAMPTZ,
    is_synthetic      BOOLEAN NOT NULL DEFAULT FALSE,  -- generated data, flagged per the brief
    is_reference      BOOLEAN NOT NULL DEFAULT FALSE,  -- passed the quality gate; usable as evidence
    split             TEXT CHECK (split IN ('train', 'val', 'test')),  -- evaluation only
    embedding         vector(384),
    tsv               tsvector GENERATED ALWAYS AS (
                          setweight(to_tsvector('english', coalesce(title, '')), 'A') ||
                          setweight(to_tsvector('english', coalesce(description, '') || ' ' || coalesce(symptoms, '')), 'B') ||
                          setweight(to_tsvector('english', coalesce(service, '')), 'C')
                      ) STORED,
    CONSTRAINT tickets_resolved_after_created
        CHECK (resolved_at IS NULL OR resolved_at >= created_at),
    -- resolved/closed tickets carry a resolution time; open work does not
    CONSTRAINT tickets_status_lifecycle
        CHECK ((status IN ('resolved', 'closed')) = (resolved_at IS NOT NULL)),
    CONSTRAINT tickets_reference_is_resolved
        CHECK (NOT is_reference OR status = 'resolved')
);

CREATE INDEX tickets_embedding_hnsw ON tickets USING hnsw (embedding vector_cosine_ops);
CREATE INDEX tickets_tsv_gin        ON tickets USING gin (tsv);
CREATE INDEX tickets_services_gin   ON tickets USING gin (affected_services);
CREATE INDEX tickets_filters        ON tickets (status, sensitivity, category, service, environment, assignment_group);
CREATE INDEX tickets_created_at     ON tickets (created_at);
CREATE INDEX tickets_reference      ON tickets (created_at) WHERE is_reference;

-- ---------------------------------------------------------------------------
-- Knowledge base (only approved articles are used as evidence)
-- ---------------------------------------------------------------------------
CREATE TABLE kb_articles (
    id          TEXT PRIMARY KEY,                   -- KB-001 ...
    title       TEXT NOT NULL,
    category    TEXT
                CHECK (category IN ('Access & Identity', 'Email & Collaboration',
                                    'Network & VPN', 'Software & OS', 'Hardware',
                                    'Business Applications', 'Database & Server', 'Security')),
    version     INT NOT NULL DEFAULT 1 CHECK (version >= 1),
    approved    BOOLEAN NOT NULL DEFAULT FALSE,     -- drafts exist; approval is explicit
    owner       TEXT,                               -- owning assignment group
    sensitivity TEXT NOT NULL DEFAULT 'internal'
                CHECK (sensitivity IN ('public', 'internal', 'restricted')),
    is_synthetic BOOLEAN NOT NULL DEFAULT FALSE,
    related_clusters TEXT[] NOT NULL DEFAULT '{}',  -- clusters.json ids it answers (evaluation only)
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT kb_articles_updated_after_created CHECK (updated_at >= created_at)
);

CREATE INDEX kb_articles_filters ON kb_articles (approved, sensitivity, category);

CREATE TABLE kb_chunks (
    id          TEXT PRIMARY KEY,               -- e.g. KB-007#2 (1-based, in section order)
    article_id  TEXT NOT NULL REFERENCES kb_articles (id) ON DELETE CASCADE,
    section     TEXT,
    text        TEXT NOT NULL,
    embedding   vector(384),
    tsv         tsvector GENERATED ALWAYS AS (
                    to_tsvector('english', coalesce(section, '') || ' ' || text)
                ) STORED
);

CREATE INDEX kb_chunks_embedding_hnsw ON kb_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX kb_chunks_tsv_gin        ON kb_chunks USING gin (tsv);
CREATE INDEX kb_chunks_article        ON kb_chunks (article_id);

-- ---------------------------------------------------------------------------
-- Audit trail (FR-08): one row per /analyze call, full result as JSON
-- ---------------------------------------------------------------------------
CREATE TABLE analyses (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id        TEXT,
    ticket_id         TEXT REFERENCES tickets (id),
    role              TEXT,
    input             JSONB NOT NULL,        -- redacted input
    result            JSONB NOT NULL,        -- AnalysisResult as returned to the client
    confidence_level  TEXT,                  -- HIGH / MEDIUM / LOW
    decision          TEXT,                  -- recommend / recommend_with_caution / escalate
    model_versions    JSONB,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX analyses_ticket ON analyses (ticket_id);

-- ---------------------------------------------------------------------------
-- Analyst feedback (FR-06)
-- ---------------------------------------------------------------------------
CREATE TABLE feedback (
    id           BIGSERIAL PRIMARY KEY,
    analysis_id  UUID NOT NULL REFERENCES analyses (id) ON DELETE CASCADE,
    target_type  TEXT NOT NULL CHECK (target_type IN ('similar_ticket', 'recommendation', 'classification')),
    target_id    TEXT NOT NULL,
    verdict      TEXT NOT NULL CHECK (verdict IN ('useful', 'incorrect', 'unresolved')),
    comment      TEXT,
    analyst      TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX feedback_analysis ON feedback (analysis_id);

-- ---------------------------------------------------------------------------
-- MTTR events (FR-09)
-- ---------------------------------------------------------------------------
CREATE TABLE ticket_events (
    id         BIGSERIAL PRIMARY KEY,
    ticket_id  TEXT NOT NULL REFERENCES tickets (id) ON DELETE CASCADE,
    event      TEXT NOT NULL CHECK (event IN ('created', 'analysed', 'viewed', 'resolved')),
    assisted   BOOLEAN NOT NULL DEFAULT FALSE,   -- handled with the assistant?
    at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX ticket_events_ticket ON ticket_events (ticket_id, event);
