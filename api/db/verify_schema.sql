-- CT-1.3.1 smoke test. Runs inside a transaction and ROLLS BACK, so it
-- leaves no data behind. Each failing statement is wrapped in a savepoint
-- so we can show every constraint firing in one run.
--
--   docker exec -i causaltrace-postgres psql -U causaltrace -d causaltrace -v ON_ERROR_STOP=0 < api/db/verify_schema.sql

BEGIN;

INSERT INTO runs (run_id, status) VALUES ('00000000-0000-0000-0000-000000000001', 'completed');

-- happy path: 2 nodes + 1 edge
INSERT INTO nodes (node_id, run_id, agent_role, sequence_index, input, output,
                   expected_output_schema, started_at, completed_at, latency_ms)
VALUES
 ('00000000-0000-0000-0000-0000000000a1', '00000000-0000-0000-0000-000000000001', 'planner', 0,
  '{}', '{}', '{}', now(), now(), 1),
 ('00000000-0000-0000-0000-0000000000a2', '00000000-0000-0000-0000-000000000001', 'critic', 1,
  '{}', '{}', '{}', now(), now(), 1);

INSERT INTO edges (edge_id, run_id, source_node_id, target_node_id)
VALUES ('00000000-0000-0000-0000-0000000000e1', '00000000-0000-0000-0000-000000000001',
        '00000000-0000-0000-0000-0000000000a1', '00000000-0000-0000-0000-0000000000a2');

-- EXPECT FAIL: bad agent_role
SAVEPOINT s1;
INSERT INTO nodes (node_id, run_id, agent_role, sequence_index, input, output,
                   expected_output_schema, started_at, completed_at, latency_ms)
VALUES (gen_random_uuid(), '00000000-0000-0000-0000-000000000001', 'bogus', 5,
        '{}', '{}', '{}', now(), now(), 1);
ROLLBACK TO s1;

-- EXPECT FAIL: duplicate (run_id, sequence_index)
SAVEPOINT s2;
INSERT INTO nodes (node_id, run_id, agent_role, sequence_index, input, output,
                   expected_output_schema, started_at, completed_at, latency_ms)
VALUES (gen_random_uuid(), '00000000-0000-0000-0000-000000000001', 'executor', 0,
        '{}', '{}', '{}', now(), now(), 1);
ROLLBACK TO s2;

-- EXPECT FAIL: edge pointing at a node that doesn't exist in this run
SAVEPOINT s3;
INSERT INTO edges (edge_id, run_id, source_node_id, target_node_id)
VALUES (gen_random_uuid(), '00000000-0000-0000-0000-000000000001',
        '00000000-0000-0000-0000-0000000000a1', gen_random_uuid());
ROLLBACK TO s3;

-- EXPECT FAIL: self-loop edge
SAVEPOINT s4;
INSERT INTO edges (edge_id, run_id, source_node_id, target_node_id)
VALUES (gen_random_uuid(), '00000000-0000-0000-0000-000000000001',
        '00000000-0000-0000-0000-0000000000a1', '00000000-0000-0000-0000-0000000000a1');
ROLLBACK TO s4;

-- EXPECT FAIL: tool_calls must be a JSON array
SAVEPOINT s5;
INSERT INTO nodes (node_id, run_id, agent_role, sequence_index, input, output,
                   expected_output_schema, tool_calls, started_at, completed_at, latency_ms)
VALUES (gen_random_uuid(), '00000000-0000-0000-0000-000000000001', 'executor', 9,
        '{}', '{}', '{}', '{}', now(), now(), 1);
ROLLBACK TO s5;

-- EXPECT: deleting the run cascades to nodes and edges (both counts 0)
DELETE FROM runs WHERE run_id = '00000000-0000-0000-0000-000000000001';
SELECT (SELECT count(*) FROM nodes) AS nodes_left, (SELECT count(*) FROM edges) AS edges_left;

ROLLBACK;
