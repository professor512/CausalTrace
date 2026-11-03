# CausalTrace — Phase 1 Schema Review: Is the Trace Sufficient for Phase 2 Replay?

**Task:** `CT-1.5.2`
**Status:** Findings F1, F2, F3 resolved in code; F4, F6 proposed and validated (SQL not applied); F5, F7, F8 carried forward as tracked items.
**Reviewed against:** `CausalTrace_Data_Model.md` · `CausalTrace_System_Architecture.md` §4 · `api/db/schema.sql` · `agents/*` · `instrumentation/*`
**Method:** read the Phase 2 requirements (`CT-2.1.1`–`CT-2.4.3`) and, for each, asked "what must be in the stored trace for this to work?", then tested the answer against real runs of all 9 seed cases stored in Postgres rather than reasoning on paper.
**Test evidence:** full suite **259 passed, 0 skipped** against a live Postgres 16 (225 before this review; +34 added here).

---

## 1. Verdict

**The `runs` / `nodes` / `edges` schema is sufficient for Phase 2 as designed, with no changes to those three tables.** The review did find one real bug in what the instrumentation *records* (F1) and two missing pieces around it (F2, F4). None need a schema change on the existing tables.

| # | Finding | Severity | Status |
|---|---|---|---|
| F1 | Critic's `truncate_fields` was not in the recorded node input, so a replay could not reproduce the truncation | **Bug (blocks `CT-2.3.4`)** | **Fixed + tested** |
| F2 | Correctness checks existed only inside `tests/`; no importable module; specs held Python types (not JSON) | Gap (blocks `CT-2.1.4`) | **Fixed + tested** |
| F3 | Nothing records whether a run used the LLM path | Question | **Resolved: derivable, no change** (rule in §3.3) |
| F4 | `test_cases` and `replay_results` tables don't exist yet | Planned | **DDL written and validated** (`api/db/proposed_phase2.sql`, not applied) |
| F5 | Schema is still applied manually (no auto-init) | Open (blocks `CT-3.6.2`, not Phase 2) | Carried forward, options in §4 |
| F6 | Data Model `TestCase` has no `query` / `pipeline_kwargs`, so a case can't be re-run from the table | Data-model gap | Proposed (in the DDL); Data Model doc needs a 2-line update |
| F7 | `Run.is_correct` is never set by `POST /runs` (no test case is attached) | Gap | Carried forward to `CT-2.4.3` |
| F8 | Downstream input construction is inline in `run_pipeline` | Refactor needed before `CT-2.1.3` | Carried forward, design in §5 |

---

## 2. The evidence: replay-sufficiency

Phase 2's core assumption (`CT-2.1.3`) is: *re-running an agent on the input stored in its `Node` row reproduces the stored output*, so a substituted upstream output can be pushed through the stored downstream inputs.

Test added: `test_every_node_replays_from_its_recorded_input` runs all 9 cases, then calls each node's agent with only `node.input` and asserts `== node.output`.

- Result after the F1 fix: **all nodes of all 9 cases replay exactly** (deterministic path).
- Before the fix, the truncation case failed this test for the critic node (see F1).

---

## 3. Findings in detail

### F1 — `truncate_fields` was invisible to the trace (fixed)

**What happened.** The context-truncation injection (`CT-1.1.11`) was passed to the critic as a *keyword argument*. `@instrument` records only `input_data`, so the stored critic node looked identical to a normal one apart from its output.

**Why it matters.** Replaying the critic from its recorded input silently *un-truncated* it. Measured on the real case:

```
recorded decision : not_eligible  used_fallback: True
replay w/o hook   : eligible      used_fallback: False   -> reproduces failure? False
```

The engine would have "fixed" the failure without touching any upstream node and blamed the wrong place. The other three injection hooks (`force_order_id`, `force_amount`, `force_policy_id`) were already inside node inputs.

**Fix (2 small, non-invasive edits).**
- `agents/pipeline.py`: add `truncate_fields` to `critic_input` **only when set** (clean runs are byte-identical to before).
- `agents/critic.py`: if the kwarg is `None`, read `input_data["truncate_fields"]` (both `critic_agent` and `critic_agent_with_usage`).

**Tests.** `test_truncation_hook_is_recorded_in_critic_input`, `test_clean_run_critic_input_has_no_truncate_fields_key`, `test_critic_replays_identically_from_its_recorded_input` (golden-2 and truncation case).

### F2 — correctness checks were not importable (fixed)

**Fix.** New package `causal_engine/`:
- `correctness.py`: `check_correctness(final_output, check_type, spec)`; specs are JSON-serializable (types are named `"string"`, `"number"`, ... instead of Python `str`, `(int, float)`), as Data Model §3 requires. `number` rejects `bool`.
- `cases.py`: the 9 seed cases as structured data using Data Model §3 field names, plus `run_case(case) -> (trace, run, is_correct)`.

**Semantics decision.** Injected cases reuse the *golden expectation* as their check, so a corrupted run yields `is_correct = False`. The hallucinated-arg case now checks for `1042` + `delivered`; the previous test file checked for `1099`, which defined "correct" as the failure.

**Tests.** 9 cases × (golden → correct, injected → incorrect); JSON-serializability; ground-truth fields; unknown check type raises; `number` type strictness.

### F3 — "was this run LLM-backed?" (resolved, no change)

Every node already stores `model_used`, and deterministic nodes store `NULL`. **Rule for Phase 2:** a node took the LLM path iff `model_used IS NOT NULL`. If `token_usage IS NULL` while `model_used` is set, the LLM call failed and the agent fell back to its deterministic logic. Replay of a node should therefore re-execute with the same mode the original used. Adding a run-level flag would duplicate information and risk drift, so none is added.

### F4 — Phase 2 tables (written and validated)

`api/db/proposed_phase2.sql` creates `test_cases` (plus the deferred `runs.test_case_id` FK) and `replay_results` exactly per Data Model §3 and §8, with composite FK `(run_id, node_id) → nodes` so a replay row can't point at another run's node, and `UNIQUE (replay_batch_id, node_id)`.

Validated on real Postgres inside a rolled-back transaction: DDL applies; all 9 cases insert; 9 runs saved with `test_case_id`; zero runs where `is_correct` contradicts the case category; a `replay_results` row inserts; a `golden` case with a `failure_type` is rejected by the CHECK. `ClassificationResult` and `Explanation` are Phase 3 and intentionally excluded.

### F5 — schema auto-init (carried forward)

Decide before `CT-3.6.2`. Options: (a) mount `schema.sql` into `/docker-entrypoint-initdb.d/` (zero-code, only fires on an empty volume); (b) apply the schema in the API's startup (idempotent already); (c) adopt Alembic once Phase 2 tables land. Recommendation: **(b) now, (c) if the schema churns in Phase 2.**

### F6 — `TestCase` needs `query` and `pipeline_kwargs`

Data Model §3 defines how to *judge* a case but not how to *run* it. Added to the proposed DDL (`query TEXT`, `pipeline_kwargs JSONB`). Action: add both rows to Data Model §3 when the migration lands.

### F7 — `is_correct` is not set via the API (carried forward)

`POST /runs` takes a free-text query, so there is no case to judge against and `is_correct` stays NULL. Phase 2's replay endpoint (`CT-2.4.3`) needs it. Suggested: optional `test_case_name` on `POST /runs`, which also sets `test_case_id`. Not done now to keep Phase 1 closed.

### F8 — input construction is inline in `run_pipeline` (carried forward)

How `critic_input` is built from `planner_out`/`retriever_out`/`tool_out`, and `executor_input` from the critic, lives in the orchestrator body. A replay substitutes one node's output and must rebuild exactly those downstream inputs. **Required before `CT-2.1.3`:** extract `build_critic_input(...)` and `build_executor_input(...)` as pure functions and have `run_pipeline` call them, so the original run and the replay cannot drift. Covered by the existing 9-case regression matrix.

---

## 4. Things confirmed sufficient (no action)

| Phase 2 need | Where it is | Status |
|---|---|---|
| Exact input/output per node | `nodes.input`, `nodes.output` | ✅ replay-tested |
| Schema to constrain "corrected output" (`CT-2.1.2`) | `nodes.expected_output_schema` (NOT NULL) | ✅ present on all 5 roles |
| DAG structure + downstream set (`CT-2.1.3`) | `edges`; `downstream_of(dag, node_id)` | ✅ |
| Which tool was called and with what args (`CT-2.2.*`) | `nodes.tool_calls` | ✅ includes malformed args verbatim |
| Cost tracking (`CT-4.3.4`, `CT-X.4`) | `token_usage`, `model_used`, `latency_ms` | ✅ |
| Save/reload fidelity | round-trip tests on all 9 cases | ✅ `load_trace_dict == trace.to_dict()` |
| Replay safety (architecture §4) | tool_caller only calls in-process mocks; no real side-effect path exists | ✅ for now; a dedicated mock-only interface is still `CT-2.2.2` |

---

## 5. Decisions requested from the team

- [ ] Approve F4 DDL as the Phase 2 starting migration (and the two added `test_cases` columns, F6).
- [ ] Approve the F8 refactor as the first Phase 2 task, ahead of `CT-2.1.1`.
- [ ] Pick the F5 option (recommended: startup apply).
- [ ] Agree that "corrupted run ⇒ `is_correct = false`" is the intended semantics (F2).

## 6. Sign-off

- [ ] Reviewed by all 4 team members
- [ ] `CausalTrace_Data_Model.md` §3 updated for F6 (when the migration is accepted)
- [ ] Schedule updated: `CT-1.5.2` → `[x]`, `Status: Done`
