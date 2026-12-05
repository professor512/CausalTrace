-- CausalTrace — Phase 2 tables (CT-1.7.2; promoted from proposed_phase2.sql)
--
-- Applied AFTER schema.sql. Idempotent (safe to re-run): CREATE ... IF NOT
-- EXISTS everywhere, and the runs -> test_cases FK is added only if absent.
--   * test_cases: query + pipeline_kwargs added vs Data Model §3 (finding F6)
--   * replay_results: one row per (run, node) intervention (Data Model §8)

BEGIN;

CREATE TABLE IF NOT EXISTS test_cases (
    test_case_id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name                          TEXT NOT NULL UNIQUE,
    category                      TEXT NOT NULL CHECK (category IN ('golden', 'injected_failure')),
    failure_type                  TEXT CHECK (failure_type IS NULL OR failure_type IN
                                  ('hallucinated_tool_arg','schema_mismatch','stale_retrieval','context_truncation','other')),
    query                         TEXT NOT NULL,
    pipeline_kwargs               JSONB NOT NULL DEFAULT '{}'::jsonb,
    correctness_check_type        TEXT NOT NULL CHECK (correctness_check_type IN
                                  ('exact_match','schema_valid','contains_keyword','custom_fn')),
    correctness_check_spec        JSONB NOT NULL,
    expected_output               JSONB,
    ground_truth_blamed_node_role TEXT CHECK (ground_truth_blamed_node_role IS NULL OR
                                  ground_truth_blamed_node_role IN ('planner','retriever','tool_caller','critic','executor')),
    created_at                    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ((category = 'golden') = (failure_type IS NULL))
);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'runs_test_case_fk') THEN
        ALTER TABLE runs ADD CONSTRAINT runs_test_case_fk
            FOREIGN KEY (test_case_id) REFERENCES test_cases (test_case_id);
    END IF;
END
$$;

CREATE TABLE IF NOT EXISTS replay_results (
    replay_id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id                     UUID NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    node_id                    UUID NOT NULL,
    replay_batch_id            UUID NOT NULL,
    corrected_output           JSONB NOT NULL,
    outcome_after_intervention BOOLEAN NOT NULL,
    blame_score                DOUBLE PRECISION NOT NULL,
    replayed_at                TIMESTAMPTZ NOT NULL DEFAULT now(),
    model_used                 TEXT NOT NULL,
    FOREIGN KEY (run_id, node_id) REFERENCES nodes (run_id, node_id) ON DELETE CASCADE,
    UNIQUE (replay_batch_id, node_id)
);
CREATE INDEX IF NOT EXISTS idx_replay_run_batch ON replay_results (run_id, replay_batch_id);
CREATE INDEX IF NOT EXISTS idx_replay_node      ON replay_results (node_id);

COMMIT;