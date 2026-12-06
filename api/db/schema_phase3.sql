-- CausalTrace — Phase 3 tables (CT-3.1.7)
--
-- Applied AFTER schema.sql and schema_phase2.sql. Idempotent (CREATE ... IF
-- NOT EXISTS), like the earlier files.
--   * classification_results: Data Model §9 `ClassificationResult` — one
--     failure-type tag per blamed node of a replay batch. Always derived from
--     a specific replay (composite FK to replay_batches, like replay_results),
--     never from raw trace data, and stores the exact feature vector the
--     classifier saw (features_snapshot) so every tag is reproducible.

BEGIN;

CREATE TABLE IF NOT EXISTS classification_results (
    classification_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id                 UUID NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    node_id                UUID NOT NULL,
    replay_batch_id        UUID NOT NULL,
    predicted_failure_type TEXT NOT NULL CHECK (predicted_failure_type IN
                           ('hallucinated_tool_arg','schema_mismatch','stale_retrieval','context_truncation','other')),
    confidence             DOUBLE PRECISION NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    probabilities          JSONB NOT NULL CHECK (jsonb_typeof(probabilities) = 'object'),
    features_snapshot      JSONB NOT NULL CHECK (jsonb_typeof(features_snapshot) = 'object'),
    model_version          TEXT NOT NULL,
    classified_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (run_id, node_id) REFERENCES nodes (run_id, node_id) ON DELETE CASCADE,
    FOREIGN KEY (run_id, replay_batch_id) REFERENCES replay_batches (run_id, replay_batch_id) ON DELETE CASCADE,
    UNIQUE (replay_batch_id, node_id)
);
CREATE INDEX IF NOT EXISTS idx_classification_run_batch ON classification_results (run_id, replay_batch_id);
CREATE INDEX IF NOT EXISTS idx_classification_type      ON classification_results (predicted_failure_type);

COMMIT;
