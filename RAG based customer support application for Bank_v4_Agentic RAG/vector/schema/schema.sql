-- vector/schema/schema.sql
-- Conceptual relational schema for the ChromaDB vector store.
-- ChromaDB uses its own internal SQLite; this SQL documents the logical
-- structure so developers understand what is stored and how to query it.
-- For production use, this schema can be ported to PostgreSQL + pgvector.

-- ─────────────────────────────────────────────────────────────────────────────
-- COLLECTION
-- Each ChromaDB collection maps to one logical knowledge base partition.
-- BankRAG v4 uses a single collection: "bankrag_v4"
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS collections (
    id            TEXT PRIMARY KEY,          -- UUID
    name          TEXT UNIQUE NOT NULL,      -- e.g. "bankrag_v4"
    metadata      JSON,                      -- {"hnsw:space":"cosine","hnsw:M":16}
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ─────────────────────────────────────────────────────────────────────────────
-- EMBEDDING DOCUMENTS
-- One row per chunk ingested from a PDF.
-- The embedding column stores the 384-dim vector from BAAI/bge-small-en-v1.5.
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS embeddings (
    id              TEXT PRIMARY KEY,         -- deterministic MD5 chunk_id
    collection_id   TEXT NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
    document        TEXT NOT NULL,            -- raw text content of the chunk
    embedding       FLOAT[] NOT NULL,         -- 384-dimensional float vector
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ─────────────────────────────────────────────────────────────────────────────
-- CHUNK METADATA
-- Rich metadata stored alongside each embedding for filtering and display.
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS chunk_metadata (
    embedding_id        TEXT PRIMARY KEY REFERENCES embeddings(id) ON DELETE CASCADE,
    chunk_id            TEXT UNIQUE NOT NULL,   -- same as embeddings.id
    chunk_type          TEXT NOT NULL           -- 'paragraph' | 'table' | 'heading'
                            CHECK (chunk_type IN ('paragraph','table','heading')),
    source              TEXT NOT NULL,           -- original PDF filename
    page                INTEGER,                 -- page number (1-indexed)
    section_heading     TEXT,                    -- nearest heading context
    loan_type           TEXT,                    -- 'home_loan' | 'personal_loan' | ...
    ingested_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    cdc_hash            TEXT NOT NULL            -- SHA-256 of source file at ingest time
);

-- ─────────────────────────────────────────────────────────────────────────────
-- CDC STATE
-- Tracks which PDF files have been ingested and their content hash.
-- Used by the Change Data Capture module to detect new / modified files.
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS cdc_state (
    filename        TEXT PRIMARY KEY,
    file_hash       TEXT NOT NULL,              -- SHA-256 prefix (16 chars)
    size_bytes      BIGINT,
    chunk_count     INTEGER DEFAULT 0,
    ingested_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ─────────────────────────────────────────────────────────────────────────────
-- RETRIEVAL LOG
-- Records every query, the chunks retrieved, and their scores.
-- Feeds directly into RAGAS evaluation and LangSmith monitoring.
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS retrieval_log (
    id              SERIAL PRIMARY KEY,
    session_id      TEXT,
    query           TEXT NOT NULL,
    retrieved_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    top_k           INTEGER,
    score_threshold FLOAT
);

CREATE TABLE IF NOT EXISTS retrieval_log_chunks (
    log_id          INTEGER REFERENCES retrieval_log(id) ON DELETE CASCADE,
    chunk_id        TEXT NOT NULL,
    score           FLOAT NOT NULL,
    source_type     TEXT NOT NULL CHECK (source_type IN ('vector','graph','web')),
    rank_position   INTEGER NOT NULL
);

-- ─────────────────────────────────────────────────────────────────────────────
-- INDEXES
-- ─────────────────────────────────────────────────────────────────────────────
CREATE INDEX IF NOT EXISTS idx_chunk_meta_source   ON chunk_metadata(source);
CREATE INDEX IF NOT EXISTS idx_chunk_meta_type     ON chunk_metadata(chunk_type);
CREATE INDEX IF NOT EXISTS idx_chunk_meta_loan     ON chunk_metadata(loan_type);
CREATE INDEX IF NOT EXISTS idx_retrieval_session   ON retrieval_log(session_id);
CREATE INDEX IF NOT EXISTS idx_retrieval_ts        ON retrieval_log(retrieved_at);

-- For PostgreSQL + pgvector, replace FLOAT[] with VECTOR(384) and add:
-- CREATE INDEX idx_embedding_cosine ON embeddings
--   USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

-- ─────────────────────────────────────────────────────────────────────────────
-- VIEWS
-- ─────────────────────────────────────────────────────────────────────────────
CREATE VIEW IF NOT EXISTS chunk_summary AS
SELECT
    m.source,
    m.chunk_type,
    m.loan_type,
    COUNT(*)                        AS chunk_count,
    AVG(LENGTH(e.document))         AS avg_chars,
    MAX(m.ingested_at)              AS last_ingested
FROM chunk_metadata m
JOIN embeddings e ON e.id = m.embedding_id
GROUP BY m.source, m.chunk_type, m.loan_type;

CREATE VIEW IF NOT EXISTS retrieval_quality AS
SELECT
    DATE(r.retrieved_at)            AS day,
    COUNT(DISTINCT r.id)            AS total_queries,
    AVG(lc.score)                   AS avg_retrieval_score,
    MIN(lc.score)                   AS min_score,
    MAX(lc.score)                   AS max_score
FROM retrieval_log r
JOIN retrieval_log_chunks lc ON lc.log_id = r.id
GROUP BY DATE(r.retrieved_at)
ORDER BY day DESC;
