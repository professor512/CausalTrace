-- CausalTrace — Postgres schema (CT-1.3.1)
--
-- Source of truth: docs/CausalTrace_Data_Model.md §4 (Run), §5 (Node), §6 (Edge).
-- Scope: Phase 1 minimum only — runs, nodes, edges. TestCase, ReplayResult,
-- ClassificationResult and Explanation tables arrive in Phase 2-3; the columns
-- here are shaped so adding them needs no changes to these three tables
-- (runs.test_case_id gets its FK via ALTER TABLE when `test_cases` exists).
--
-- Conventions:
--   * Enums are TEXT + CHECK, not CREATE TYPE ... AS ENUM. Adding a value to a
--     CHECK is one ALTER; altering a native enum is clumsy inside transactions.
--   * Structured payloads (input/output/schemas/tool_calls/token_usage) are JSONB.
--   * Timestamps are timestamptz (instrumentation emits UTC ISO-8601 strings).
--   * Idempotent: safe to re-run (IF NOT EXISTS everywhere).

BEGIN;

-- ---------------------------------------------------------------------
-- runs — one end-to-end pipeline execution (data model §4)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS runs (
    run_id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    test_case_id          UUID,                       -- FK added once test_cases exists (Phase 2)
    status                TEXT NOT NULL DEFAULT 'pending'
                          CHECK (status IN ('pending', 'running', 'completed', 'failed')),
    is_correct            BOOLEAN,                    -- NULL until correctness check has run
    final_output          JSONB,                      -- executor's terminal output
    injected_failure_type TEXT
                          CHECK (injected_failure_type IS NULL OR injected_failure_type IN
                                 ('hallucinated_tool_arg', 'schema_mismatch',
                                  'stale_retrieval', 'context_truncation', 'other')),
    started_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at          TIMESTAMPTZ,
    duration_ms           INTEGER CHECK (duration_ms IS NULL OR duration_ms >= 0),
    created_by            TEXT NOT NULL DEFAULT 'unknown',   -- API key/token id (CT-1.4.6)
    CHECK (completed_at IS NULL OR completed_at >= started_at)
);

-- Primary filters / sort on GET /runs (CT-1.4.3)
CREATE INDEX IF NOT EXISTS idx_runs_status                ON runs (status);
CREATE INDEX IF NOT EXISTS idx_runs_injected_failure_type ON runs (injected_failure_type);
CREATE INDEX IF NOT EXISTS idx_runs_started_at            ON runs (started_at DESC);

-- ---------------------------------------------------------------------
-- nodes — one agent call within a run (data model §5)
-- Edge is the source of truth for structure; sequence_index is a cached
-- convenience written once by the instrumentation layer. There is
-- deliberately NO parent_node_id column (the in-memory CapturedCall has
-- one; it is derivable from edges and must not become a second source
-- of truth).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS nodes (
    node_id                UUID PRIMARY KEY,           -- assigned by Trace.record(), not by the DB
    run_id                 UUID NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    agent_role             TEXT NOT NULL
                           CHECK (agent_role IN ('planner', 'retriever', 'tool_caller',
                                                 'critic', 'executor')),
    sequence_index         INTEGER NOT NULL CHECK (sequence_index >= 0),
    input                  JSONB NOT NULL,
    output                 JSONB NOT NULL,
    expected_output_schema JSONB NOT NULL,             -- required: replay (CT-2.1.2) is schema-constrained
    tool_calls             JSONB NOT NULL DEFAULT '[]'::jsonb
                           CHECK (jsonb_typeof(tool_calls) = 'array'),
    token_usage            JSONB,                      -- NULL for deterministic (non-LLM) nodes
    started_at             TIMESTAMPTZ NOT NULL,
    completed_at           TIMESTAMPTZ NOT NULL,
    latency_ms             INTEGER NOT NULL CHECK (latency_ms >= 0),
    model_used             TEXT,                       -- NULL for deterministic nodes
    CHECK (completed_at >= started_at),
    -- one position per run; also serves "all nodes for run X, in order"
    UNIQUE (run_id, sequence_index),
    -- target of the composite FK from edges (guarantees edge endpoints share the edge's run)
    UNIQUE (run_id, node_id)
);

-- ---------------------------------------------------------------------
-- edges — DAG structure (data model §6)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS edges (
    edge_id        UUID PRIMARY KEY,
    run_id         UUID NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    source_node_id UUID NOT NULL,
    target_node_id UUID NOT NULL,
    edge_type      TEXT NOT NULL DEFAULT 'sequential'
                   CHECK (edge_type IN ('sequential', 'branch', 'parallel')),  -- branch/parallel reserved, unused in v1
    CHECK (source_node_id <> target_node_id),
    -- both endpoints must be nodes of THIS run
    FOREIGN KEY (run_id, source_node_id) REFERENCES nodes (run_id, node_id) ON DELETE CASCADE,
    FOREIGN KEY (run_id, target_node_id) REFERENCES nodes (run_id, node_id) ON DELETE CASCADE,
    UNIQUE (run_id, source_node_id, target_node_id)
);

-- "whole DAG for run X" in one query (CT-1.3.4)
CREATE INDEX IF NOT EXISTS idx_edges_run_id ON edges (run_id);
CREATE INDEX IF NOT EXISTS idx_edges_target ON edges (target_node_id);

COMMIT;
