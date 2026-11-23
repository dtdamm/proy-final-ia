-- Schema for Conversations, Turns, Turn metrics and retrieved Chunks. Documented in docs/schema.md.
-- Postgres runs this once, on an empty data volume (/docker-entrypoint-initdb.d).

CREATE TABLE IF NOT EXISTS conversations (
    id          uuid PRIMARY KEY,
    mode        text NOT NULL CHECK (mode IN ('chat', 'single')),
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS turns (
    id               uuid PRIMARY KEY,
    conversation_id  uuid NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
    position         int NOT NULL,
    question         text NOT NULL,
    answer           text,
    unanswerable     boolean NOT NULL DEFAULT false,
    status           text NOT NULL CHECK (status IN ('ok', 'failed')),
    error            text,
    created_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (conversation_id, position)
);
CREATE INDEX IF NOT EXISTS turns_created_at_idx ON turns (created_at);

CREATE TABLE IF NOT EXISTS turn_metrics (
    turn_id                uuid PRIMARY KEY REFERENCES turns (id) ON DELETE CASCADE,
    model                  text NOT NULL,
    tokens_in              int NOT NULL DEFAULT 0,
    tokens_out             int NOT NULL DEFAULT 0,
    latency_retrieval_ms   int NOT NULL DEFAULT 0,
    latency_rerank_ms      int NOT NULL DEFAULT 0,
    latency_generation_ms  int NOT NULL DEFAULT 0,
    latency_total_ms       int NOT NULL DEFAULT 0,
    cached                 boolean NOT NULL DEFAULT false
);
CREATE INDEX IF NOT EXISTS turn_metrics_model_idx ON turn_metrics (model);

CREATE TABLE IF NOT EXISTS chunks (
    id       text PRIMARY KEY,
    section  text NOT NULL,
    page     int NOT NULL,
    kind     text NOT NULL,
    text     text NOT NULL
);

CREATE TABLE IF NOT EXISTS turn_chunks (
    turn_id       uuid NOT NULL REFERENCES turns (id) ON DELETE CASCADE,
    chunk_id      text NOT NULL REFERENCES chunks (id),
    rank          int NOT NULL,
    hybrid_score  double precision,
    rerank_score  double precision,
    cited         boolean NOT NULL DEFAULT false,
    PRIMARY KEY (turn_id, chunk_id)
);
