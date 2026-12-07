# CausalTrace — Trace/DAG Data Model

**Task:** `CT-0.4.3`
**Status:** Draft for team review → finalize before `CT-1.3.1` (Postgres schema)
**Depends on:** `CT-0.4.1` (Problem Statement & Scope), `CT-0.4.2` (System Architecture)
**Feeds:** `CT-1.3.1` (Postgres schema), `CT-1.2.*` (instrumentation), `CT-2.*` (causal engine), `CT-3.1.*`/`CT-3.2.*` (classifier/explanation)

---

## 1. Purpose of This Doc

This defines the data model **on paper** — entities, attributes, relationships — before any SQLAlchemy/schema code is written (`CT-1.3.2`). Every entity here maps directly to a Postgres table in `CT-1.3.1`. Nothing below should require a redesign once implementation starts; if it does, that's a signal this doc was wrong, not that the code should improvise around it.

Scope and layer boundaries are inherited from `CausalTrace_Problem_Statement_and_Scope.md` and `CausalTrace_System_Architecture.md` — this doc doesn't re-argue them, just gives them concrete shape.

Two things constrain every decision below:
1. **v1 topology is a fixed 5-node sequential DAG** (scope doc §4) — the model must not over-build for arbitrary branching/parallel graphs, but must leave a clean extension point (architecture doc §9.4).
2. **Everything downstream of the causal engine must be traceable back to a specific replay result** (architecture doc §9.3) — so replay output, classifier tags, and explanations are all modeled as first-class rows linked by foreign key, never embedded as untraceable blobs.

---

## 2. Entity Overview

```
TestCase ──< Run >── Node ──< Edge >── Node
                │        │
                │        ├──< ReplayResult (blame per node)
                │        └──< ClassificationResult (failure-type tag per node)
                │
                └──< Explanation (one grounded root-cause narrative per run)
```

Seven entities total: `TestCase`, `Run`, `Node`, `Edge`, `ReplayResult`, `ClassificationResult`, `Explanation`. The scope doc names three tables (`runs`, `nodes`, `edges`) as the Phase 1 minimum — `ReplayResult`, `ClassificationResult`, and `Explanation` are Phase 2–3 additions, included here now so the Phase 1 schema doesn't need retrofitting later (per `CT-1.5.2`'s "confirm trace schema is sufficient for Phase 2" gate).

---

## 3. Entity: `TestCase`

**Owns:** the definition of "correct" for a given scenario — resolves the open question in scope doc §6 ("exact correctness-check definition per golden/failure test case").

| Attribute | Type | Notes |
|---|---|---|
| `test_case_id` | UUID (PK) | |
| `name` | string | e.g. `golden-1`, `hallucinated-tool-arg-1` |
| `category` | enum | `golden` \| `injected_failure` |
| `failure_type` | enum, nullable | one of the fixed taxonomy (§7) if `category = injected_failure`; null for golden cases |
| `correctness_check_type` | enum | `exact_match` \| `schema_valid` \| `contains_keyword` \| `custom_fn` |
| `correctness_check_spec` | JSON | parameters for the check (expected value, schema ref, keyword list, or a reference to a named function in code — never an inline eval string) |
| `expected_output` | JSON, nullable | ground-truth output for `exact_match`/reference comparison |
| `ground_truth_blamed_node_role` | enum, nullable | which agent role *should* get top blame — used only for eval (`CT-4.3.1`), not by the engine at runtime |
| `created_at` | timestamp | |

**Design note:** `correctness_check_spec` is deliberately structured data, not a code string — the outcome-comparison step (`CT-2.1.4`) reads this to decide correctness, and it must be inspectable/auditable, not "whatever the test author wrote as a lambda."

---

## 4. Entity: `Run`

**Owns:** one end-to-end execution of the toy pipeline (a "trace" at the top level).

| Attribute | Type | Notes |
|---|---|---|
| `run_id` | UUID (PK) | |
| `test_case_id` | UUID (FK → TestCase), nullable | null for ad-hoc runs not tied to a formal test case |
| `status` | enum | `pending` \| `running` \| `completed` \| `failed` |
| `is_correct` | boolean, nullable | result of applying `TestCase.correctness_check_*` to `final_output`; null until evaluated |
| `final_output` | JSON | the executor's terminal output |
| `injected_failure_type` | enum, nullable | denormalized copy of `TestCase.failure_type` for fast filtering on `GET /runs` without a join |
| `started_at` | timestamp | |
| `completed_at` | timestamp, nullable | |
| `duration_ms` | integer, nullable | |
| `created_by` | string | which API key/token triggered it (`CT-1.4.6`) |

**Indices:** `run_id` (PK), plus an index on `status` and `injected_failure_type` — both are the primary filters on `GET /runs` (`CT-1.4.3`). `CT-3.4.3` added filters on `is_correct` and a `started_at` range (served by the `started_at` index) and sorting by `duration_ms`, which is unindexed; that's fine at this scale, so add an index if the run table grows large.

---

## 5. Entity: `Node`

**Owns:** one agent call within one run. This is the unit the causal engine intervenes on.

| Attribute | Type | Notes |
|---|---|---|
| `node_id` | UUID (PK) | globally unique, not just unique-within-run, so it can be referenced directly from `ReplayResult`/`ClassificationResult` without a compound key |
| `run_id` | FK → Run | |
| `agent_role` | enum | `planner` \| `retriever` \| `tool_caller` \| `critic` \| `executor` — the fixed 5-node taxonomy for v1 |
| `sequence_index` | integer | 0–4 for v1's fixed sequential pipeline; kept as an explicit field (not inferred from edges) so the dashboard's flow bar (`CT-3.5.1`) can render left-to-right without re-deriving topological order every time |
| `input` | JSON | exact input the agent received |
| `output` | JSON | exact output the agent produced |
| `expected_output_schema` | JSON (JSON Schema) | **required**, per architecture doc §3 — this is what makes the causal engine's "corrected substitute" (`CT-2.1.2`) schema-constrained rather than a free-form guess. Captured at instrumentation time, not invented later at replay time. |
| `tool_calls` | JSON array, nullable | list of `{tool_name, args, mocked_result}` — only populated for `tool_caller` nodes (and any other node that happens to call a tool); empty array otherwise |
| `token_usage` | JSON | `{prompt_tokens, completion_tokens, total_tokens}` |
| `started_at` | timestamp | |
| `completed_at` | timestamp | |
| `latency_ms` | integer | derived, but stored (not computed on read) for cheap aggregate queries in `CT-4.3.4` |
| `model_used` | string, nullable | the LLM model that produced this node's output (e.g. `gemini-3.6-flash`), per `CT-0.2.8`. Null for nodes that don't call an LLM (e.g. a pure lookup step). Required for `CT-X.4` spend tracking. |

**Indices:** `node_id` (PK), index on `(run_id, sequence_index)` — the standard access pattern is "give me all nodes for this run, in order."

**Design note — why `sequence_index` is a field and not purely derived from edges:** v1's topology is fixed and sequential, so this is redundant with edge traversal *today*. It's kept explicit because (a) it's what the dashboard actually needs on every render, and (b) per architecture doc §9.4, when arbitrary topologies arrive post-v1, `sequence_index` naturally generalizes to "index within one linear path" while `Edge` generalizes to true branching — so this isn't wasted modeling, it's the seam. **Authority:** `Edge` is the source of truth for structure; `sequence_index` is written once by the instrumentation layer at the same time as the edge (never recomputed independently elsewhere), so the two can't drift.

---

## 6. Entity: `Edge`

**Owns:** the DAG structure — which node's output fed which node's input.

| Attribute | Type | Notes |
|---|---|---|
| `edge_id` | UUID (PK) | |
| `run_id` | FK → Run | denormalized for "give me the whole DAG for run X" in one query, avoiding a join through both node ends |
| `source_node_id` | FK → Node | |
| `target_node_id` | FK → Node | |
| `edge_type` | enum | `sequential` for all v1 edges; reserved values `branch` / `parallel` are named now but unused until arbitrary topologies are in scope (scope doc §4) |

**Design note:** for v1's fixed 5-node chain this is always exactly 4 rows per run (planner→retriever→retriever→tool_caller→...). Modeling it as a real table rather than an implicit `parent_node_id` on `Node` is intentional and matches the scope doc's naming of `nodes`/`edges` as separate tables — it's the one place in the schema that's explicitly future-proofed for branching/parallel agents (deferred item in scope doc §4), since adding a second edge type or a second incoming edge to a node requires zero schema change, only new `edge_type` values and relaxing the "one node, one sequence_index" assumption above.

---

## 7. Shared Enum: Failure Type Taxonomy

Used by `TestCase.failure_type` and `ClassificationResult.predicted_failure_type` — defined once here so both stay in lockstep (this is the taxonomy from `CT-3.1.1`):

- `hallucinated_tool_arg`
- `schema_mismatch`
- `stale_retrieval`
- `context_truncation`
- `other`

---

## 8. Entity: `ReplayResult`

**Owns:** one single-node intervention outcome — the atomic unit of the causal engine's blame-scoring loop (`CT-2.1.*`, `CT-2.3.*`). One row per (run, node) pair tested during a replay.

| Attribute | Type | Notes |
|---|---|---|
| `replay_id` | UUID (PK) | |
| `run_id` | FK → Run | the *original* (failed) run being explained |
| `node_id` | FK → Node | which node was intervened on |
| `corrected_output` | JSON | the LLM-generated substitute output, constrained to `Node.expected_output_schema` (`CT-2.1.2`) |
| `outcome_after_intervention` | boolean | did the final output become correct after substituting this node and re-running downstream? (`CT-2.1.4`) |
| `blame_score` | float | normalized outcome-improvement attributable to this node (`CT-2.3.2`) |
| `replayed_at` | timestamp | |
| `replay_batch_id` | UUID | groups all `ReplayResult` rows produced by a single `POST /runs/{id}/replay` call, so "show me blame scores for the replay I just triggered" doesn't accidentally mix results from an earlier replay of the same run |
| `model_used` | string | the model used to generate `corrected_output`, per `CT-0.2.8` — currently the counterfactual tier (`gemini-3.5-flash-lite`), a lighter/cheaper model than explanation generation since this runs once per node per replay (high volume) |

**Design note — safety:** this table only ever stores `corrected_output` (the substitute) and the resulting `outcome_after_intervention`. It never stores a "real tool call was made" flag, because per architecture doc §4 there is no code path during replay that can reach a real tool — the mock-only interface (`CT-2.2.2`) makes the question moot at the data-model level too, not just the code level.

**Indices:** index on `(run_id, replay_batch_id)` for "all blame scores from this replay," and on `node_id` for `CT-2.3.4`'s validation queries.

**CT-2.4.2 additions:** `replay_batch_id` is now a real entity, `ReplayBatch` (table `replay_batches`): one row per replay call, holding the run-level `verdict`, `primary_root_cause`, `root_causes`, `corrector`, `model_used`, `trials_per_node`, `original_correct`, the full blame `report` (JSON) and timing. `replay_results (run_id, replay_batch_id)` references it, so a result row can't belong to another run's batch. `blame_score` is the CT-2.3.2 normalised probability of sufficiency. A node whose correction failed on every trial has no `replay_results` row (it was never tested); its errors are in `report.nodes[]`. See `CausalTrace_Replay_CLI_and_API.md` §3.

---

## 9. Entity: `ClassificationResult`

**Owns:** the failure-type tag for a node, derived from `ReplayResult` — never from raw trace data directly (architecture doc §5).

| Attribute | Type | Notes |
|---|---|---|
| `classification_id` | UUID (PK) | |
| `run_id` | FK → Run | |
| `node_id` | FK → Node | |
| `replay_batch_id` | FK → ReplayResult.replay_batch_id | which replay this classification was derived from — enforces the "traceable back to a specific replay result" principle |
| `predicted_failure_type` | enum | see §7 |
| `confidence` | float | model output probability for the predicted class |
| `features_snapshot` | JSON | the feature vector actually fed to the classifier (blame score, output-diff features, node type, etc. — `CT-3.1.3`) — stored for reproducibility/debugging, not recomputed from scratch each time it's displayed |
| `classified_at` | timestamp | |

**CT-3.1.7 implementation** (`classification_results` in `api/db/schema_phase3.sql`): `replay_batch_id` references `replay_batches` through the composite FK `(run_id, replay_batch_id)`, like `replay_results`, so a tag can't belong to another run's replay; `(run_id, node_id)` references `nodes`; UNIQUE `(replay_batch_id, node_id)`. Two columns added: `probabilities` (JSON, all five class probabilities) and `model_version` (e.g. `gbm-v1:hist_gb`). Only *blamed* nodes are tagged, so a batch has one row per root cause / contributor and none for golden runs. See `CausalTrace_Failure_Classifier.md` §8.

---

## 10. Entity: `Explanation`

**Owns:** the plain-language root-cause narrative, strictly grounded in `ReplayResult` + `ClassificationResult` (architecture doc §6, scope doc principle 4).

| Attribute | Type | Notes |
|---|---|---|
| `explanation_id` | UUID (PK) | |
| `run_id` | FK → Run | |
| `replay_batch_id` | FK → ReplayResult.replay_batch_id | which replay this explanation is grounded in |
| `text` | string | the generated explanation |
| `referenced_fields` | JSON array | which specific causal-test fields (e.g. `blame_score`, `predicted_failure_type`, `outcome_after_intervention`) the explanation cites — this is the structural enforcement mechanism from architecture doc §6 ("requiring the prompt/response to cite specific field names"), stored so the human-eval pass (`CT-3.2.4`) can check citations against fields rather than re-reading raw logs |
| `flagged_unsupported` | boolean, default false | set during the human-eval pass if a reviewer finds a claim not backed by `referenced_fields` |
| `model_used` | string | the model used to generate `text`, per `CT-0.2.8` — currently the explanation tier (`gemini-3.6-flash`), a stronger model than the counterfactual tier since this runs once per run (low volume) and quality matters more here per the human-eval pass |
| `generated_at` | timestamp | |

**CT-3.2.5 implementation** (`explanations` in `api/db/schema_phase3.sql`): `replay_batch_id` references `replay_batches` through the composite FK `(run_id, replay_batch_id)` (cascade delete). `referenced_fields` is the union of per-sentence citations; added columns: `claims` (each sentence with the fact ids it cites), `facts` (the exact fact sheet the generator saw), `generator` (`llm` | `template`), `prompt_version`, `guardrail` (passed, attempts, rejected-attempt violations, fallback reason), `token_usage`, `created_by`. `model_used` is null for the template generator. See `CausalTrace_Explanation_Generator.md` §6.

**Design note:** `Explanation` deliberately has no direct FK to `Node` or raw trace data — only to a `replay_batch_id`. This mirrors architecture doc §6's constraint that the generator's input is *only* causal-test output, never raw logs; if the data model let an `Explanation` point at a `Node.input`/`Node.output` directly, it would be too easy to accidentally widen the prompt's context later.

---

## 11. What This Model Deliberately Does Not Do (v1)

Matching scope doc §4's deferred list, so nobody "fixes" this later by accident:

- **No support for multiple incoming edges per node.** `sequence_index` assumes one linear path. Branching/parallel topologies are an `Edge.edge_type` extension, not built now.
- **No multi-node/combinatorial `ReplayResult`.** Every row is exactly one node intervened on at a time (`CT-2.1.*` is single-node only). A combinatorial variant would need a join table (`replay_id` ↔ multiple `node_id`s), explicitly not built for v1 — ties/no-fix cases are handled at the scoring-logic level (`CT-2.3.5`), not the schema level.
- **No tenant/user ownership model** beyond `Run.created_by` as a plain string — no RBAC tables (deferred per scope doc §4).
- **No versioning of `TestCase.expected_output_schema`** across pipeline changes — if the pipeline's node contracts change, existing runs' `Node.expected_output_schema` snapshots stay valid because it's captured per-node at instrumentation time, but there's no explicit schema-version table.

---

## 12. Open Items Before This Doc Is Final

- [x] ~~Confirm `correctness_check_type` enum covers all 3–5 golden cases + 4 injected-failure scenarios...~~ **Resolved.** `CT-0.4.4` finalized the toy pipeline domain (e-commerce order-status/refund support) and all 9 cases in `CausalTrace_Toy_Pipeline_Test_Cases.md`. All 9 map to `exact_match`, `contains_keyword`, or `schema_valid` — no case needed `custom_fn`, so the enum in §3 is sufficient as-is.
- [x] ~~Confirm LLM provider decision (`CT-0.2.8`) doesn't require extra fields...~~ **Resolved.** `CT-0.2.8` landed on Gemini, with two model tiers per `api/config/llm_client.py`: `COUNTERFACTUAL_MODEL = gemini-3.5-flash-lite` (high-volume, per-node replay generation, `CT-2.1.2`) and `EXPLANATION_MODEL = gemini-3.6-flash` (low-volume, quality-sensitive, `CT-3.2.2`). Since the two layers use different models, `model_used` is tracked per-row (on `Node`, `ReplayResult`, and `Explanation`) rather than as a single project-wide constant — see §5, §8, §10 above.
- [x] ~~Team review: does `sequence_index` + `Edge` together feel redundant for v1...~~ **Resolved.** Keep both. `Edge` is the source of truth for DAG structure; `sequence_index` is a cached convenience value, computed once by the instrumentation layer as it writes each node (not independently derived by the dashboard or any other reader). This removes the "two sources of truth can drift" risk while keeping the dashboard's cheap-render benefit from §5. Noted in §5 as the authoritative relationship.
- [ ] Status in `CausalTrace_Project_Schedule.md` updated: `CT-0.4.3` → `[x]`, `Status: Done`

---

## Sign-off

- [ ] Reviewed by all 4 team members
- [ ] Reviewed against `CausalTrace_System_Architecture.md` §3–§6 for consistency (node metadata requirements)
- [ ] Reviewed against `CausalTrace_Problem_Statement_and_Scope.md` §3.2–§3.4 and §4 for scope alignment
