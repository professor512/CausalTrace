# CausalTrace — Full Project Schedule & Progress Tracker

**Project:** A root-cause debugger for multi-agent AI systems using counterfactual replay
**Team size:** 4 (BE-AI&DS)
**Duration:** 8–10 months
**Doc purpose:** Single source of truth for scope + progress. Update task statuses as you go, then paste this whole doc back into a conversation and ask "here's where I am, what's next" — the task IDs and statuses give enough structure to pick up exactly where you left off.

---

## How to Use This Document

- Every task has an ID like `CT-1.3.2` (Phase.Week-group.Task). IDs never change once assigned — if you add a task later, append it rather than renumbering.
- Status values: `Not Started` · `In Progress` · `Blocked` · `Done` · `Skipped`
- Mark a task done by changing `[ ]` to `[x]` **and** updating its Status field — both, so it's readable as a checklist and greppable as a status field.
- `Owner:` is blank — assign initials (e.g. `AK`) per task during team planning.
- `Notes:` is for blockers, decisions made, or links to PRs/commits — keep it short, one line.
- The **Progress Summary** table at the top is the only part you need to hand-update yourself; everything else is source of truth.
- When you bring this back to Claude, mention which Phase/Week you're in and paste any sections with `In Progress` or `Blocked` items — that's enough context to get unstuck without re-explaining the project.

---

## Progress Summary

*(Update this table manually as phases close — it's your at-a-glance dashboard)*

| Phase | Description | Target Months | Status | % Complete |
|---|---|---|---|---|
| Phase 0 | Setup & Planning | Pre-M1 | Done | 100% |
| Phase 1 | Foundation — instrumentation, toy pipeline, trace storage | M1–M2 | Done | 100% |
| Phase 2 | Causal / counterfactual replay engine | M3–M4 | Done | 100% |
| Phase 3 | Failure classifier, explanation generator, dashboard v1 | M5–M6 | In Progress | 96% (all done except CT-3.2.4 human eval, on hold until priority Gemini keys: 26/27) |
| Phase 4 | Drill-down panel, evaluation, refinement | M7–M8 | In Progress | 88% (all done except team items: 4.3.3 blind scoring → 4.4.3, 4.5.1 bug bash; 4.2.2 skipped: 23/26) |
| Phase 5 | Paper, polish, pitch, buffer | M9–M10 | In Progress | 14% (5.6 chat playground built, PR #61: 5/37; 5.6.6 Postgres tests still to run locally; 5.6.7 live demo 8 Dec) |

---

## Legend

- 🔴 High risk item (see Risk Tracker at the end)
- 📄 Produces a written artifact (doc, report, paper section)
- 🧪 Has a testing/validation component

---

## PHASE 0 — Setup & Planning (Pre-Month 1)

### 0.1 Team & Process
- [x] `CT-0.1.1` Assign roles (backend/causal-engine owner, ML/classifier owner, frontend owner, docs/paper owner) — rotate as needed but have a default owner per area
  Status: Done | Owner: | Notes:
- [x] `CT-0.1.2` Set up project management board (Trello/Notion/Jira/GitHub Projects) mirroring this doc's phases
  Status: Done | Owner: | Notes:
- [x] `CT-0.1.3` Set up weekly sync cadence + decide async communication channel (Slack/Discord)
  Status: Done | Owner: | Notes:
- [x] `CT-0.1.4` Set up shared drive/folder for papers, meeting notes, figures
  Status: Done | Owner: | Notes:

### 0.2 Repository & Environment
- [x] `CT-0.2.1` Create GitHub repo, add `.gitignore`, `LICENSE`, initial `README.md`
  Status: Done | Owner: | Notes:
- [x] `CT-0.2.2` Define branch strategy (e.g. `main` protected, feature branches, PR review required)
  Status: Done | Owner: | Notes:
- [x] `CT-0.2.3` Set up repo folder skeleton: `agents/`, `instrumentation/`, `causal_engine/`, `classifier/`, `explain/`, `api/`, `dashboard/`, `tests/`, `docs/`, `data/`
  Status: Done | Owner: | Notes:
- [x] `CT-0.2.4` Python environment setup (venv/poetry), pin base dependencies (`langchain`, `fastapi`, `networkx`, `sqlalchemy`, `psycopg2-binary`, `pytest`)
  Status: Done | Owner: | Notes:
- [x] `CT-0.2.5` Node/React environment setup for dashboard (create app, base deps: `react`, `d3`, `axios`)
  Status: Done | Owner: | Notes:
- [x] `CT-0.2.6` Docker + docker-compose skeleton (postgres service stubbed in, api service stubbed in)
  Status: Done | Owner: | Notes:
- [x] `CT-0.2.7` CI pipeline skeleton (GitHub Actions: lint + test on PR)
  Status: Done | Owner: | Notes:
- [x] `CT-0.2.8` Decide LLM provider(s) for explanation generation + counterfactual generation, get API keys, set up secrets management (`.env`, not committed)
  Status: Done | Owner: | Notes:
- [x] `CT-0.2.9` Budget/cost check for LLM API usage across the full project (rough estimate of call volume during dev + eval)
  Status: Done | Owner: | Notes:

### 0.3 Literature Review 📄
- [x] `CT-0.3.1` Read & summarize: *Which Agent Causes Task Failures and When?* (ICML 2025)
  Status: Done | Owner: | Notes:
- [x] `CT-0.3.2` Read & summarize: *AgenTracer* (arXiv 2025)
  Status: Done | Owner: | Notes:
- [x] `CT-0.3.3` Read & summarize: *Automatic Failure Attribution and Critical Step Prediction via Causal Inference* (AAAI 2026)
  Status: Done | Owner: | Notes:
- [x] `CT-0.3.4` Read & summarize: *From Flat Logs to Causal Graphs* (arXiv Feb 2026)
  Status: Done | Owner: | Notes:
- [x] `CT-0.3.5` Read & summarize: *AgentTrace: Causal Graph Tracing for Root Cause Analysis* (ICLR 2026 workshop)
  Status: Done | Owner: | Notes:
- [x] `CT-0.3.6` 🔴 Deep read: *Causal Agent Replay* (arXiv 2026) — closest competitor, near-identical mechanism. Document exactly how our design will differ before finalizing architecture
  Status: Done | Owner: | Notes:
- [x] `CT-0.3.7` Read & summarize: *Anomaly Detection and RCA in Cloud-Native Environments Using LLMs and Bayesian Networks* (IEEE Access 2025) — best IEEE journal anchor
  Status: Done | Owner: | Notes:
- [x] `CT-0.3.8` Read & summarize: *LLM and AI agents for autonomous systems: survey* (IEEE Access 2025) — context/survey citation
  Status: Done | Owner: | Notes:
- [x] `CT-0.3.9` 📄 Write consolidated literature review doc with a differentiation table (our approach vs. each prior-art item)
  Status: Done | Owner: | Notes:
- [x] `CT-0.3.10` Patent landscape check against 2025–2026 prior art before committing to any patent claim later
  Status: Done | Owner: | Notes:

### 0.4 Scoping & Architecture Doc 📄
- [x] `CT-0.4.1` Write finalized problem statement + scope doc (what's in v1, what's explicitly deferred)
  Status: Done | Owner: | Notes:
- [x] `CT-0.4.2` Draft system architecture doc covering all 5 layers (instrumentation, causal engine, failure classifier, explanation generator, dashboard)
  Status: Done | Owner: | Notes:
- [x] `CT-0.4.3` Define trace/DAG data model (nodes, edges, attributes) on paper before writing schema code
  Status: Done | Owner: | Notes:
- [x] `CT-0.4.4` Decide toy pipeline design: which 5 agent roles, what task domain (e.g. a QA pipeline, a customer-support pipeline), what "correct" output looks like
  Status: Done | Owner: | Notes:

---

## PHASE 1 — Foundation: Instrumentation, Toy Pipeline, Trace Storage (Months 1–2)

### 1.1 Toy Multi-Agent Pipeline
- [x] `CT-1.1.1` Implement `planner` agent (stub or small LLM call)
  Status: Done | Owner: | Notes:
- [x] `CT-1.1.2` Implement `retriever` agent (simple vector/keyword lookup over a small fixed corpus)
  Status: Done | Owner: | Notes:
- [x] `CT-1.1.3` Implement `tool-caller` agent (calls 1–2 fake/mock tools with structured args)
  Status: Done | Owner: | Notes:
- [x] `CT-1.1.4` Implement `critic` agent (checks intermediate output against a simple rubric)
  Status: Done | Owner: | Notes:
- [x] `CT-1.1.5` Implement `executor` agent (produces final output)
  Status: Done | Owner: | Notes:
- [x] `CT-1.1.6` Wire the 5 agents into a single sequential pipeline runnable end-to-end
  Status: Done | Owner: | Notes:
- [x] `CT-1.1.7` 🧪 Write 3–5 "golden" test cases where the pipeline should produce a known-correct output
  Status: Done | Owner: | Notes:
- [x] `CT-1.1.8` Build deliberate failure injection: hallucinated tool argument scenario
  Status: Done | Owner: | Notes:
- [x] `CT-1.1.9` Build deliberate failure injection: schema mismatch scenario
  Status: Done | Owner: | Notes:
- [x] `CT-1.1.10` Build deliberate failure injection: stale retrieval scenario
  Status: Done | Owner: | Notes:
- [x] `CT-1.1.11` Build deliberate failure injection: context truncation scenario
  Status: Done | Owner: | Notes:

### 1.2 Instrumentation Layer
- [x] `CT-1.2.1` Design instrumentation interface (decorator or context manager) that wraps any agent call
  Status: Done | Owner: | Notes:
- [x] `CT-1.2.2` Capture per-call: input, output, tool calls, token usage, timestamp, latency
  Status: Done | Owner: | Notes: depends on CT-1.6.* landing first so extraction hooks are built against real LLM paths, not stubs
- [x] `CT-1.2.3` Assign stable node IDs and parent/child links to build the DAG structure in memory
  Status: Done | Owner: | Notes:
- [x] `CT-1.2.4` Integrate instrumentation into all 5 toy pipeline agents
  Status: Done | Owner: | Notes: depends on CT-1.6.* — becomes a mechanical @instrument(...) pass once agents are LLM-proven
- [x] `CT-1.2.5` 🧪 Unit tests: instrumentation captures correct data for a known run
  Status: Done | Owner: | Notes:
- [x] `CT-1.2.6` Build NetworkX DAG object from a captured trace
  Status: Done | Owner: | Notes:
- [x] `CT-1.2.7` Sanity-check DAG visually (simple `networkx.draw` or print) on 2–3 real pipeline runs
  Status: Done | Owner: | Notes:

### 1.3 Trace Storage
- [x] `CT-1.3.1` Design Postgres schema: `runs`, `nodes`, `edges` tables (+ indices on run_id)
  Status: Done | Owner: | Notes:
- [x] `CT-1.3.2` Set up SQLAlchemy models matching the schema
  Status: Done | Owner: | Notes:
- [x] `CT-1.3.3` Write persistence layer: save a completed trace (DAG) to Postgres
  Status: Done | Owner: | Notes:
- [x] `CT-1.3.4` Write retrieval layer: load a trace back into a NetworkX DAG from Postgres by run_id
  Status: Done | Owner: | Notes:
- [x] `CT-1.3.5` 🧪 Round-trip test: save a trace, reload it, confirm structure matches
  Status: Done | Owner: | Notes:
- [x] `CT-1.3.6` Docker-compose Postgres service running locally, confirm persistence survives container restart (via volume)
  Status: Done | Owner: | Notes:

### 1.4 Basic API Layer
- [x] `CT-1.4.1` FastAPI app skeleton with health-check endpoint
  Status: Done | Owner: | Notes:
- [x] `CT-1.4.2` `POST /runs` — trigger a pipeline run (with optional injected failure type) and store the trace
  Status: Done | Owner: | Notes:
- [x] `CT-1.4.3` `GET /runs` — list all runs with status/timestamp/duration
  Status: Done | Owner: | Notes:
- [x] `CT-1.4.4` `GET /runs/{id}` — return full trace/DAG for one run
  Status: Done | Owner: | Notes:
- [x] `CT-1.4.5` 🧪 API tests for the above 3 endpoints
  Status: Done | Owner: | Notes:
- [x] `CT-1.4.6` Basic API auth (API key or token) even if minimal, so it's not an afterthought later
  Status: Done | Owner: | Notes:

### 1.5 Phase 1 Wrap-up
- [x] `CT-1.5.1` 📄 Write short internal doc: "how to run the toy pipeline + inspect a trace" (onboarding doc for teammates)
  Status: Done | Owner: | Notes: docs/CausalTrace_Onboarding_Run_Pipeline_and_Inspect_Trace.md
- [x] `CT-1.5.2` Team review: confirm trace schema is sufficient for Phase 2's replay needs before moving on
  Status: Done | Owner: | Notes: docs/CausalTrace_Phase1_Schema_Review.md — F1/F2 fixed, F4 DDL validated (api/db/proposed_phase2.sql)
- [x] `CT-1.5.3` Milestone demo: run pipeline, inject a failure, show the stored trace/DAG (no replay yet)
  Status: Done | Owner: | Notes: scripts/milestone_demo.py + docs/CausalTrace_Phase1_Milestone_Demo.md
- [x] `CT-1.5.4` (added) Fix issues found by the schema review: record critic `truncate_fields` in node input (F1); importable correctness checks + seed-case registry in `causal_engine/` (F2); replay-sufficiency test
  Status: Done | Owner: | Notes: 259 tests passing on live Postgres; open items F5/F7/F8 carried into Phase 2/3

### 1.6 LLM Wiring (post-hoc addition — not in original Phase 1 scope)
Added after CT-1.2.1 shipped. Deliberately sequenced *before* CT-1.2.2/1.2.4
so those instrumentation tasks wire real per-agent extraction hooks once,
against agents that actually have LLM paths, instead of building shallow
None/[] hooks now and reopening them later. See CT-1.6.6 for the reasoning
behind skipping tool_caller.

Each CT-1.6.x task is scoped to: (a) the agent's own rule_based_X/
llm_based_X/X() router, (b) threading llm_client through
agents/pipeline.py's run_pipeline() for that one stage, (c) wrapping that
agent's LLM call site with instrumented_call(...) so token_usage/model_used
are captured when the LLM path is taken. Full uniform @instrument(...)
decoration across every agent/branch stays CT-1.2.4's job, not this
section's.

- [x] `CT-1.6.1` Wire planner's existing LLM path into the pipeline orchestrator + instrumentation (token_usage/model_used capture)
  Status: Done | Owner: | Notes: planner LLM path wired into run_pipeline + instrumentation; verified by tests/test_pipeline.py and test_pipeline_instrumentation.py
- [x] `CT-1.6.2` Add llm_based_retrieve to retriever.py, schema-constrained to the 3 fixed policy_ids; thread llm_client through pipeline.py's retriever stage
  Status: Done | Owner: | Notes:
- [x] `CT-1.6.3` Add optional LLM-phrased `reasoning` to critic.py (decision/return_window_days/days_since_order stay 100% rule-based); thread llm_client through pipeline.py's critic stage
  Status: Done | Owner: | Notes:
- [x] `CT-1.6.4` Add optional LLM response generation to executor.py for order_status/policy_question only — return_eligibility branch stays templated (exact_match dependency); thread llm_client through pipeline.py's executor stage
  Status: Done | Owner: | Notes:
- [x] `CT-1.6.5` 🧪 Full regression: confirm all 9 golden/injected test_pipeline.py cases still pass with LLM wiring enabled (both llm_client=None and llm_client=<fake/real client> paths)
  Status: Done | Owner: | Notes:
- [x] `CT-1.6.6` Decision: tool_caller — confirmed no LLM role (args already structured from planner's output, no NL parsing step exists), explicitly marked Skipped with rationale
  Status: Skipped | Owner: | Notes: tool_caller has no LLM role (args already structured from planner output)

### 1.7 Carried forward from the Phase 1 schema review (see docs/CausalTrace_Phase1_Schema_Review.md)
- [x] `CT-1.7.1` (F8) Extract `build_critic_input` / `build_executor_input` from `run_pipeline` as pure functions — do this **before** CT-2.1.1/2.1.3
  Status: Not Started | Owner: | Notes: prevents original run and replay drifting apart
- [x] `CT-1.7.2` (F4/F6) Apply Phase 2 migration (`test_cases` incl. `query`/`pipeline_kwargs`, `replay_results`) and update Data Model §3
  Status: Not Started | Owner: | Notes: DDL already validated in api/db/proposed_phase2.sql
- [x] `CT-1.7.3` (F7) Optional `test_case_name` on `POST /runs` so `is_correct`/`test_case_id` get set
  Status: Not Started | Owner: | Notes: needed by CT-2.4.3
- [x] `CT-1.7.4` (F5) Decide + implement schema auto-init
  Status: Not Started | Owner: | Notes: must land before CT-3.6.2

---

## PHASE 2 — Causal / Counterfactual Replay Engine (Months 3–4)

### 2.1 Core Replay Mechanism
- [x] `CT-2.1.1` Design the intervention interface: given a node, produce a "corrected" substitute output
  Status: Done | Owner: | Notes: causal_engine/intervention.py — Intervention + Corrector protocol; Manual + Reference (oracle) correctors; jsonschema-validated
- [x] `CT-2.1.2` Implement "corrected output" generation via LLM call constrained to the node's expected schema
  Status: Done | Owner: | Notes: causal_engine/llm_corrector.py — schema-in-prompt + JSON mode, role grounding (corpus / mock-tool re-exec / raw_query), validate+retry; hooks & expected answer hidden from the LLM
- [x] `CT-2.1.3` Implement downstream re-execution: given a substituted node output, rerun every downstream agent using it
  Status: Done | Owner: | Notes: causal_engine/replay.py replay_from() — reuses agents/stage_inputs.py builders + gating; downstream injection hooks preserved; records a new counterfactual Trace
- [x] `CT-2.1.4` Implement outcome comparison: does the final output become "correct" after intervention? (define correctness check per test case)
  Status: Done | Owner: | Notes: causal_engine/outcome.py — same check_correctness as the original run; fixed/still_wrong/still_correct/broke + delta
- [x] `CT-2.1.5` 🧪 Manual end-to-end test: single node substitution on a known-bad trace, confirm outcome flips to correct
  Status: Done | Owner: | Notes: scripts/replay_single_node.py + tests/test_replay_engine.py — all 4 injected cases flip only on their ground-truth node; no golden run breaks

### 2.2 Side-Effect Safety 🔴
- [x] `CT-2.2.1` Identify every tool call in the toy pipeline with real-world side effects (even mocked ones)
  Status: Done | Owner: | Notes: agents/tool_safety.py TOOL_REGISTRY — get_order_status=read_only, issue_refund=write/irreversible; non-tool surfaces (reply delivery, LLM calls, Postgres, trace pollution) inventoried in docs/CausalTrace_Side_Effect_Safety.md §2
- [x] `CT-2.2.2` Build a sandboxed/mock execution mode that intercepts tool calls during replay and never performs the real action
  Status: Done | Owner: | Notes: causal_engine/sandbox.py ReplaySandbox — separate mock-only backend (recording -> simulator -> fail closed); replay, ReferenceCorrector and LLMCorrector grounding all use it; @live_tool tripwire blocks live tools while any sandbox is open
- [x] `CT-2.2.3` 🧪 Test: confirm replay mode never triggers a real side effect, only mocked ones
  Status: Done | Owner: | Notes: tests/test_side_effect_safety.py — every node x every seed case: zero live executions, zero refunds; hostile registries blocked; static no-import check; mutation-checked
- [x] `CT-2.2.4` 📄 Document the safety guarantee clearly (for both engineering and the eventual paper)
  Status: Done | Owner: | Notes: docs/CausalTrace_Side_Effect_Safety.md (guarantee, inventory, mechanism, evidence, new-tool checklist, limitations, paper paragraph)

### 2.3 Blame Scoring (all nodes)
- [x] `CT-2.3.1` Generalize single-node replay into "try every node, one at a time" loop
  Status: Done | Owner: | Notes: causal_engine/blame.py intervene_each_node() — every recorded node, pipeline order, N trials/node; identity corrections skip the replay; correction errors recorded per trial
- [x] `CT-2.3.2` Define blame score formula (e.g. normalized outcome-improvement per node, structural-causal-model-style)
  Status: Done | Owner: | Notes: sufficiency_i = fixes/valid trials (empirical probability of sufficiency); blame_i = sufficiency_i / Σ sufficiency; pure compute_blame(); docs/CausalTrace_Blame_Scoring.md §3
- [x] `CT-2.3.3` Implement blame score computation across a full trace
  Status: Done | Owner: | Notes: score_trace() -> BlameReport (verdict, root causes, per-node blame/sufficiency/rank + replay_results fields, cost, suppressed side effects)
- [x] `CT-2.3.4` 🧪 Validate blame scores against hand-labeled ground truth on the 4 injected-failure scenarios (1.1.8–1.1.11) — does the injected-failure node get the highest score?
  Status: Done | Owner: | Notes: scripts/validate_blame.py + tests — 4/4 injected cases top-blamed = ground truth (100%), 0/5 golden false positives (reference corrector; LLM run via --corrector llm)
- [x] `CT-2.3.5` Handle edge cases: multiple contributing nodes, no node fixes the outcome, ties
  Status: Done | Owner: | Notes: verdicts root_cause / joint_cause / unattributed / inconclusive / not_failed; ties -> upstream_first; joint fallback = progressive repair + leave-one-out (MULTI_FAULT_CASES two-fault case -> 50/50)

### 2.4 CLI / Dev Tooling
- [x] `CT-2.4.1` Build a CLI command to manually trigger a replay on a given run_id and print blame scores
  Status: Done | Owner: | Notes: scripts/replay_run.py — <run_id> | --new-run CASE | --list | --show; reference/llm corrector, --trials, --rpm, --no-save, --json; table via causal_engine/report_format.py
- [x] `CT-2.4.2` Store replay results (per-node blame scores, corrected outputs) back to Postgres, linked to the original run
  Status: Done | Owner: | Notes: api/db/replay_store.py — new replay_batches table (verdict, root causes, corrector, full report JSON) + replay_results row per tested node; composite FK (run_id, replay_batch_id); docs/CausalTrace_Replay_CLI_and_API.md §3
- [x] `CT-2.4.3` `POST /runs/{id}/replay` API endpoint wrapping the CLI logic
  Status: Done | Owner: | Notes: shared api/replay_service.replay_run(); plus GET /runs/{id}/replays and /replays/{batch_id}; synchronous (LLM runs take minutes)

### 2.5 Phase 2 Wrap-up
- [x] `CT-2.5.1` 🧪 Run full blame-scoring pipeline across all 4 injected-failure scenarios + all golden test cases (no false positives on correct runs)
  Status: Done | Owner: | Notes: scripts/phase2_validation.py (--api / --db / --offline) — run → store → replay → stored blame → ground-truth check; 4/4 top-1, 0/5 false positives, multi-fault 1/1 (reference corrector); docs/results/phase2_validation_reference_offline.md; DB/API sweep in tests/test_phase2_wrapup_db.py
- [x] `CT-2.5.2` 📄 Write up causal engine design + validation results as an internal doc (this becomes the Methods section skeleton later)
  Status: Done | Owner: | Notes: docs/CausalTrace_Causal_Engine_Methods.md — formulation, correctors, replay faithfulness, safety, blame + joint fallback, interfaces, validation (reference + LLM T=1), cost, threats to validity, open items
- [x] `CT-2.5.3` Milestone demo: trigger replay via API, show blame scores per node for a failed run
  Status: Done | Owner: | Notes: scripts/phase2_demo.py + docs/CausalTrace_Phase2_Milestone_Demo.md (script, talking points, troubleshooting, recorded runs)

---

## PHASE 3 — Failure Classifier, Explanation Generator, Dashboard v1 (Months 5–6)

### 3.1 Failure Classifier
- [x] `CT-3.1.1` Define failure-type taxonomy (hallucinated tool arg, schema mismatch, stale retrieval, context truncation, + "other")
  Status: Done | Owner: | Notes: classifier/taxonomy.py — labelling rule + precedence (stale → schema → hallucinated → truncation → other), signature, nearest-neighbour note per label; SQL CHECKs/ORM/API kept in lockstep by test; docs/CausalTrace_Failure_Classifier.md §2
- [x] `CT-3.1.2` Generate/label a training dataset (synthetic runs with known failure types, expand beyond the original 4 scenarios)
  Status: Done | Owner: | Notes: new hooks planner.force_query_type, executor.force_decision/drop_context_fields; classifier/scenarios.py grid (81 base queries × single faults, independent oracle) → 1,056 labelled failed runs, all 5 classes, 0 misattributed; data/failure_classifier/dataset_v1.csv + card; oracle found a retriever tie bug (8 queries excluded)
- [x] `CT-3.1.3` Feature engineering: what per-node features feed the classifier (blame score, output diff features, node type, etc.)
  Status: Done | Owner: | Notes: classifier/features.py — 84 features from trace + BlameReport only (role, causal, output diff incl. JSON-type changes, counterfactual final diff, output/IO consistency); hooks stripped first (tested); deterministic
- [x] `CT-3.1.4` Train baseline classifier (gradient boosting / lightgbm)
  Status: Done | Owner: | Notes: classifier/model.py — sklearn HistGradientBoosting (LightGBM-style histogram GBDT, class-balanced, deterministic); optional lightgbm backend; shipped model excludes seed groups; scripts/train_failure_classifier.py; scikit-learn==1.9.1 pinned
- [x] `CT-3.1.5` 🧪 Evaluate accuracy/F1 per failure class, identify weakest class
  Status: Done | Owner: | Notes: grouped 5-fold CV macro-F1 1.000 (role-only baseline 0.706), seed holdout 4/4; leave-one-fault-out exposes mechanism overfitting; weakest = context_truncation (0.00 held-out recall, GBM and GNN); docs/results/failure_classifier_v1.md
- [x] `CT-3.1.6` (Optional/stretch) Try a small GNN variant, compare against gradient boosting baseline
  Status: Done | Owner: | Notes: classifier/gnn.py SGC (2-hop propagation over the execution DAG + logistic regression, no torch); ties GBM in CV, better held-out `other` recall (0.63 vs 0.00); GBM stays primary
- [x] `CT-3.1.7` Integrate classifier into the replay pipeline (tag each node with predicted failure type)
  Status: Done | Owner: | Notes: replay_service tags blamed nodes (best-effort) → new classification_results table (schema_phase3.sql; type, confidence, probabilities, features snapshot, model version; FK to replay batch); API/CLI fields + classify flag; Docker keeps the dataset

### 3.2 Explanation Generator
- [x] `CT-3.2.1` Design prompt template that takes ONLY causal-test outputs (blame scores, before/after outcome, failure type) as input — no raw logs
  Status: Done | Owner: | Notes: explain/facts.py whitelist → fact sheet of cited ids (verdict, before/after outcomes, per-agent blame/fixes, failure types, joint test); query, agent I/O, corrected outputs, ids and case name excluded (tested); explain/prompt.py explain-v1
- [x] `CT-3.2.2` Implement explanation generator call (small LLM) producing plain-language root-cause explanation
  Status: Done | Owner: | Notes: explain/generator.py LLMExplainer (EXPLANATION_MODEL gemini-3.6-flash, JSON sentences each citing fact ids, retries with violations, 429 handling) + deterministic template generator (offline / fallback)
- [x] `CT-3.2.3` 🔴 Build guardrails against hallucinated claims: explanation must reference only fields present in the causal test result
  Status: Done | Owner: | Notes: explain/guardrails.py — 9 code-enforced checks (citations exist; numbers/agents/failure types match cited facts; causal claims only for blamed agents; no trace-content vocabulary; quotes; coverage); red-team test table; never returns an unguarded LLM explanation (template fallback)
- [ ] `CT-3.2.4` 🧪 Human eval pass: read 10–15 generated explanations, flag any unsupported claims
  Status: On Hold | Owner: | Notes: to be completed by CT-4.3.3's blind review (same reviews; kit with --llm works on the current key with --rpm pacing). Was: ON HOLD until priority Gemini keys (free-tier 503s; may fold into CT-4.3.3, the blind human eval). Before rerunning: add a per-call timeout + per-item progress/resume to scripts/explanation_eval.py. Kit done — scripts/explanation_eval.py (15 runs, every verdict + agent; review sheet + CSV + --summarize); template baseline committed. REMAINING: run with GEMINI_API_KEY, human review of the LLM sheet, record rate in Explanation_Generator.md §5
- [x] `CT-3.2.5` `POST /runs/{id}/explain` API endpoint
  Status: Done | Owner: | Notes: + GET /runs/{id}/explanations[/{id}]; explanations table (schema_phase3.sql, FK to replay batch); api/explain_service.py; scripts/explain_run.py (incl. offline --case); 404/409/422/503 handling

### 3.3 Dashboard Scaffold
- [x] `CT-3.3.1` React app setup, routing (`/`, `/runs/:id`)
  Status: Done | Owner: | Notes: Vite template removed; dependency-free router (src/router: pure match.js + useLocation/navigate + Link; lockfile unchanged); pages for / and /runs/:runId + not-found; Vite /api proxy; `npm test` (node --test); docs/CausalTrace_Dashboard.md
- [x] `CT-3.3.2` Base layout, design tokens (colors incl. red/gray blame scale, green/red success/danger), typography
  Status: Done | Owner: | Notes: theme/tokens.css + tokens.js (tested in sync): gray + validated one-hue red blame ramp (quantised), reserved status colors always with icon+label, all text >= 4.5:1 (tested); type/spacing scales; AppShell, Card, Pill, BlameLegend, Loading/ErrorState, ApiStatus
- [x] `CT-3.3.3` API client layer (axios) wired to backend endpoints
  Status: Done | Owner: | Notes: api/client.js — all 10 endpoints, X-API-Key, long timeouts for replay/explain, ApiError kinds + hints (422 flattened); ApiProvider/useApi, useRequest (abort, reload, keeps data); config via VITE_API_KEY / proxy

### 3.4 Screen 1 — Trace List
- [x] `CT-3.4.1` Table of all runs: status, timestamp, duration
  Status: Done | Owner: | Notes: RunsTable: run, test case, outcome, status, injected failure, started, duration, created by; 25/page with pagination; GET /runs now returns test_case_name; docs/CausalTrace_Dashboard.md §4
- [x] `CT-3.4.2` Row click navigates to Screen 2
  Status: Done | Owner: | Notes: whole row opens /runs/:id (cmd/ctrl-click = new tab); run id is a keyboard-focusable link; back returns to the same filtered page
- [x] `CT-3.4.3` Basic filtering/sorting (by status, date)
  Status: Done | Owner: | Notes: outcome / run status / injected failure / date range filters, Started & Duration column sort; server-side via new GET /runs params (is_correct, started_from/to, sort, order); state in the URL (lib/runQuery.js, tested)

### 3.5 Screen 2 — Trace Detail / Flow Bar
- [x] `CT-3.5.1` DAG layout left-to-right using D3.js
  Status: Done | Owner: | Notes: lib/dagLayout.js longest-path layered layout (tested: chains, skipped stages, fan-out/in, cycles); FlowBar SVG with d3.linkHorizontal edges; docs/CausalTrace_Dashboard.md §5
- [x] `CT-3.5.2` Color/label nodes by blame score (red = high blame, gray = low)
  Status: Done | Owner: | Notes: validated blame tokens + % in every node, ROOT CAUSE ring/label, failure type (uncertain < 80%) under the node; keyboard-selectable nodes, description strip, table view
- [x] `CT-3.5.3` "Root cause" card rendering the generated explanation below the flow bar
  Status: Done | Owner: | Notes: per-verdict card; explanation of this exact batch with Evidence (cited facts + values); final answer vs answer after the fix; Generate explanation (LLM / template, 503 handled)
- [x] `CT-3.5.4` "View [agent] inputs" button → navigates to Screen 3 (stub for now)
  Status: Done | Owner: | Notes: on the card and the selection strip → /runs/:id/agents/:role stub showing the agent's recorded input/output (real drill-down CT-4.1)
- [x] `CT-3.5.5` "Replay with fix" button → triggers live replay via API, updates view on completion
  Status: Done | Owner: | Notes: corrector choice (reference / LLM) → POST /runs/{id}/replay; busy state; on completion the new batch loads and the bar/card update in place; api/useAction.js

### 3.6 Full-Stack Packaging
- [x] `CT-3.6.1` docker-compose covering postgres + api + frontend, single `docker-compose up` bring-up
  Status: Done | Owner: | Notes: dashboard service (dashboard/Dockerfile: Node build → nginx) proxying /api/* to the api and adding the key (none in the bundle); healthchecks so services start in order; ports on 127.0.0.1; works with no .env; docs/DOCKER_GUIDE.md §3
- [x] `CT-3.6.2` 🧪 Fresh-machine test: clone repo, `docker-compose up`, confirm the whole stack works with zero manual steps
  Status: Done | Owner: | Notes: scripts/smoke_stack.py (app, deep links, proxy + key, 401 direct, seeded case → replay blames retriever + classifier tag → template explanation); CI job "Stack — docker compose smoke test" does clean checkout + no .env + compose up + smoke + restart on every PR
- [x] `CT-3.6.3` 📄 Update README with setup instructions matching the fresh-machine test
  Status: Done | Owner: | Notes: README "Getting Started" = the CI steps (clone, docker compose up, smoke test, open :8080), plus optional .env settings and the dev workflow

### 3.7 Phase 3 Wrap-up
- [x] `CT-3.7.1` Milestone demo: full flow from run list → trace detail → colored DAG → root-cause explanation → replay-with-fix
  Status: Done | Owner: | Notes: scripts/phase3_demo.py (prepares a correct run + one per failure type, replayed/classified/explained and checked against ground truth; leaves the hero un-replayed for the live Replay with fix; prints the walk-through) + docs/CausalTrace_Phase3_Milestone_Demo.md (script, recorded run, acceptance checklist, limits, troubleshooting); rehearsed on the real stack in CI on every PR

---

## PHASE 4 — Drill-Down Panel, Evaluation, Refinement (Months 7–8)

### 4.1 Screen 3 — Agent Drill-Down Panel
- [x] `CT-4.1.1` Show flagged agent's exact input
  Status: Done | Owner: | Notes: Screen 3 input card; fault-injection hooks flagged + highlighted as test-harness settings; GET /runs/{id}/agents/{role} (drilldown/); docs/CausalTrace_Dashboard.md §6
- [x] `CT-4.1.2` Side-by-side "Actual output" (red/danger) vs "Corrected output" (green/success)
  Status: Done | Owner: | Notes: two columns with changed lines highlighted + text markers, diff table (drilldown/diff.py: value/type/added/removed); joint-cause agents compared in the repaired world (joint steps now store output_before + corrected_output)
- [x] `CT-4.1.3` Supporting metadata display (e.g. document index date for retrieval nodes)
  Status: Done | Owner: | Notes: per-role details; retriever: returned document + every corpus document's keyword score for the query; tool caller: where each argument comes from. The toy corpus has no index dates (documents by id; stated on the page)
- [x] `CT-4.1.4` "Why the wrong output was picked" mechanism card
  Status: Done | Owner: | Notes: drilldown/evidence.py: wrong_document, ungrounded_arg, arg_type, missing_context, misrouted, decision_mismatch, changed_fields; every sentence with its recorded evidence (tested to exist); harness note; classifier tag shown as uncertain < 80%
- [x] `CT-4.1.5` "Trace downstream effect" action — shows how the bad output propagated
  Status: Done | Owner: | Notes: blame report stores replayed_downstream (counterfactual outputs of re-run agents); timeline per downstream agent (changed fields / same / skipped / added) → final answer before vs after; pre-4.1 batches show final answers only
- [x] `CT-4.1.6` "Suggest a fix" action
  Status: Done | Owner: | Notes: replay-verified correction (fixes x of y trials / joint), exact field patch, prevention steps per mechanism (fixed rules, no LLM), harness note
- [x] `CT-4.1.7` Wire Screen 2 → Screen 3 navigation fully (replace stub from 3.5.4)
  Status: Done | Owner: | Notes: card / selection strip / table rows → /runs/:id/agents/:role?batch=; agent tabs keep the batch; back → Screen 2 with ?agent= selected

### 4.2 Evaluation Dataset 🔴
- [x] `CT-4.2.1` Decide dataset strategy: public (AgentBench/WebArena traces) vs. self-constructed vs. both
  Status: Done | Owner: | Notes: self-built + an LLM-agent subset (exact ground truth, fully replayable); public pilot optional later as a case study; trade-offs in docs/CausalTrace_Evaluation_Dataset.md §1
- [x] `CT-4.2.2` If public: adapt AgentBench/WebArena traces into our trace schema
  Status: Skipped | Owner: | Notes: not chosen in 4.2.1 (no per-step ground truth, not replayable); optional public pilot listed as an open item
- [x] `CT-4.2.3` If self-built: expand injected-failure scenarios to a larger, more varied set (target: 50–100+ labeled runs)
  Status: Done | Owner: | Notes: evaluation/dataset.py → data/eval/eval_v1.jsonl: 842 items (58 golden, 5 organic, 485 single + 161 masked, 104 two-fault incl. 40 joint + 29 masked), all 5 failure types × all agents. LLM-agent subset generated (evaluation/llm_subset.py → data/eval/eval_v1_llm.jsonl: 37 items, 36 labelled with recorded Gemini traces, 0 fallbacks; per-call pacing + retries)
- [x] `CT-4.2.4` Ground-truth labeling: which node actually caused each failure, what type
  Status: Done | Owner: | Notes: never from CausalTrace: by construction (single), masked → not_failed, fault removal (two faults: minimal removal sets → root / joint), intervention (organic: oracle document fixes it); re-checked by re-running in tests. Found a real retriever tie-break bug (5 organic failures)
- [x] `CT-4.2.5` Hold out a test split not used during classifier training (3.1.2)
  Status: Done | Owner: | Notes: new phrasings only (no query string in the training grid), new fault values where possible (`seen_value` flag otherwise), two-fault items; dev 30% / test 70% by base query; tests enforce all of it

### 4.3 Evaluation & Metrics 🧪
- [x] `CT-4.3.1` Blame-attribution accuracy: does the top-blamed node match ground truth?
  Status: Done | Owner: | Notes: reference (oracle; test): top-1 100%, exact 99.1%, 0% false alarms. LLM corrector (the method, 81 runs): dataset top-1 92.1%, 0/8 false alarms, organic 5/5 (oracle 0/5), LLM-agent traces 73.3%; outside refunds 45/45 — refund misses from hidden state (order total not in the tool caller's input); 12 compensation ties. docs/CausalTrace_Evaluation_Results.md §3, §5
- [x] `CT-4.3.2` Failure classifier precision/recall per class on held-out set
  Status: Done | Owner: | Notes: conditional 98.2% (macro-F1 0.985), end to end 97.4%; single faults 100% on seen and unseen fault values; only errors: 9 `other` → context_truncation in two-fault runs; per-class P/R/F1 in docs/results/eval_v1_metrics.md §2
- [ ] `CT-4.3.3` Explanation quality: human eval rubric (accuracy, groundedness, clarity) scored by team members blind to which run is which
  Status: In Progress | Owner: | Notes: kit built (data/eval/human_eval/: 48 blind entries, template + LLM via gemini-3.5-flash-lite), rubric, --summarize with reviewer agreement. REMAINING: ≥2 team members score (scores_<name>.csv), then --summarize. Completes CT-3.2.4
- [x] `CT-4.3.4` Replay runtime/cost benchmarking (time + LLM cost per full-trace blame scoring)
  Status: Done | Owner: | Notes: reference: 4.9 corrections, 1 replay, ≈20 ms per run. LLM corrector (flash-lite, free tier, 12 calls/min): 28.8 s per run (p95 70 s), 5.4 corrections, 4,738 tokens per run (340k prompt + 43k completion over 81 runs); money = tokens × current price
- [x] `CT-4.3.5` Compare against a naive baseline (e.g. "blame the last node" or "blame node with lowest critic score") to demonstrate causal method adds value
  Status: Done | Owner: | Notes: same information for all (trace + "answer wrong"): log heuristic 52.5% (best), first agent 35%, majority role 34%, last agent 26%, random 25% vs CausalTrace 100% (reference); paired McNemar p ≈ 1e-67; most faults leave no error in the logs. Re-check with the LLM corrector numbers

### 4.4 Refinement
- [x] `CT-4.4.1` Refine blame score formula based on 4.3.1 results
  Status: Done | Owner: | Notes: LLM-corrector prompt v2 (read-only data access for hidden state + no-compensation rules); re-run on v1 misses + shared + controls: top-1 11 fixed / 0 broken (p≈0.001), no-attribution 8→0, shared blame 12→1 on the shared group; whole-sample estimate 62/73 → 73/73. The blame formula itself is unchanged (the errors came from corrections, not scoring). Remaining (next refinement): the critic also reads the order total → extend read-only access to the critic for refunds (4 refund runs still share blame with it). From 4.3.1: (a) compensation — a downstream LLM correction that "fixes" the answer despite a faulty input shares blame 50/50 (12 runs); (b) latent faults in agents that never ran are invisible (4 joint causes); (c) hidden state — refunds need the order total, which the tool caller reads internally and doesn't record, so input-only corrections guess it (all 11 LLM-corrector misses): record such reads in the trace, or let the corrector repeat them in the sandbox; (d) constrain LLM corrections to the agent's own input
- [x] `CT-4.4.2` Retrain/tune classifier based on 4.3.2 results
  Status: Done | Owner: | Notes: classifier v2: + io_decision_overridden (renders a different decision than it received); same training scenarios/labels (dataset_v2 card = v1); held-out conditional 98.2% → 100% (two-fault roots 103/112 → 112/112), singles unchanged; shipped GBM stress tests unchanged; SGC comparison's LOFO `other` recall 0.63 → 0.06 (recorded). docs/CausalTrace_Failure_Classifier.md §12, docs/results/failure_classifier_v2.md
- [ ] `CT-4.4.3` Iterate explanation prompt based on 4.3.3 findings
  Status: Not Started | Owner: | Notes:

### 4.5 QA & Hardening
- [ ] `CT-4.5.1` Full bug bash across dashboard + API (assign each team member a section to break)
  Status: In Progress | Owner: team | Notes: kit ready: docs/CausalTrace_Bug_Bash.md (4 sections — Screen 1, Screen 2 + replay/explain, Screen 3, API + Docker — with checklists, severity S1–S4, results table) + .github/ISSUE_TEMPLATE/bug_report.md. Assign owners, run the bash, file issues labelled `bug-bash`, triage (S1/S2 fixed before the demo)
- [x] `CT-4.5.2` Performance test with larger/deeper DAGs (10+ nodes, longer pipelines)
  Status: Done | Owner: | Notes: docs/CausalTrace_Performance.md. Layout + flow bar: 5–200-node chains and fan DAGs render in ≤ 10 ms; fixed: long DAGs shrank to unreadable (now ≥ 75% scale + sideways scroll), "0%" on tinted boxes (now "<1%"), O(n²) layout queue. Scoring 15.5 ms median per trace (reference); LLM replays bounded by provider latency + time budget. Limit: the replay engine re-runs the 5 pipeline roles, so 10+ agent traces are refused up front (422, with the reason); generic replay = design change (options in §4)
- [x] `CT-4.5.3` Security pass: API auth, secrets not leaked in logs/frontend, dependency vulnerability scan
  Status: Done | Owner: | Notes: docs/CausalTrace_Security.md. Every route except /health needs a key (test reads the route list from the app; fails closed); provider error texts redacted of keys before logs/exceptions/stored reports/HTTP; smoke test check 8: key not in any served dashboard file; CI greps container logs; new CI job: pip-audit, npm audit (shipped, high+), gitleaks over full history
- [x] `CT-4.5.4` Error handling review: what happens on LLM API failure, malformed trace, replay timeout
  Status: Done | Owner: | Notes: docs/CausalTrace_Error_Handling.md. Fixed: replays touched by a provider outage were stored as results → refused (503, nothing saved); LLM runs whose agents fell back were stored as LLM runs → refused; malformed traces crashed (500) → validate_trace, 422 with the problems listed; no time limit → per-request budgets (504). Quota/key stops → 503; explanations fall back to the template with the reason. Also corrector prompt v3: critic gets the order record for refunds (leftover from 4.4.1; LLM measurement pending, with 4.4.3)

### 4.6 Phase 4 Wrap-up
- [x] `CT-4.6.1` 📄 Write up evaluation results as an internal report (becomes the paper's Results section skeleton)
  Status: Done | Owner: | Notes: docs/CausalTrace_Phase4_Evaluation_Report.md: draft abstract sentences, RQ1–RQ6, setup, Tables 1–8 (all numbers from the generated eval_v1_metrics.md), findings F1–F4, threats to validity, planned figures, open items before the paper (human eval Table 8; fresh LLM-corrector sample with prompt v3)
- [x] `CT-4.6.2` Milestone demo: full 3-screen flow including drill-down, with real evaluation numbers to cite
  Status: Done | Owner: | Notes: docs/CausalTrace_Phase4_Milestone_Demo.md + scripts/phase4_demo.py: prepares the run list, rehearses the live replay and checks Screen 3 (blamed + mechanism + propagation + fix), prints the numbers to cite read from the generated metrics file (exit 1 if a row is missing); CI Stack job runs --rehearse on every PR

---

## PHASE 5 — Paper, Polish, Pitch, Buffer (Months 9–10)

### 5.1 Paper Writing 📄
- [ ] `CT-5.1.1` Finalize target venue (IEEE Access / IEEE Transactions — per A.9, open lane identified)
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.1.2` Paper outline: Abstract, Intro, Related Work, Method, Experiments, Results, Discussion, Limitations, Conclusion
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.1.3` Write Introduction (motivation from A.3, problem statement from A.2)
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.1.4` Write Related Work using the differentiation table from `CT-0.3.9`; explicitly distinguish from *Causal Agent Replay*
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.1.5` Write Method section (architecture, causal engine, classifier, explanation generator) from internal design docs
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.1.6` Write Experiments section (dataset, metrics, baseline comparison) from `CT-4.6.1`
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.1.7` Write Results + Discussion, including honest treatment of limitations/failure cases
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.1.8` Create figures: architecture diagram, DAG visualization screenshot, blame-score results chart, dashboard screenshots
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.1.9` Format to IEEE template (LaTeX or Word template per target venue)
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.1.10` Internal review pass (all 4 team members read full draft)
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.1.11` Advisor/faculty review pass
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.1.12` Revise based on feedback, finalize references list (all prior-art + IEEE citations from `CT-0.3`)
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.1.13` Submit to target venue
  Status: Not Started | Owner: | Notes:

### 5.2 Demo & Deployment Polish
- [ ] `CT-5.2.1` Deploy a stable demo instance (cloud VM or free-tier hosting) separate from dev environment
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.2.2` Seed the demo instance with a curated set of interesting failure traces (good storytelling examples)
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.2.3` Write demo script (2–3 minute walkthrough hitting all 3 screens)
  Status: Not Started | Owner: | Notes: start on the chat page (`CT-5.6`): ask → 👎 → Find root cause → Full analysis (Screen 2) → Inspect (Screen 3)
- [ ] `CT-5.2.4` UI polish pass: consistent spacing, loading states, empty states, error states
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.2.5` Record a backup demo video in case of live-demo failure during evaluation/defense
  Status: Not Started | Owner: | Notes:

### 5.3 Pitch Materials (if pursuing startup angle)
- [ ] `CT-5.3.1` Pitch deck: problem, "Datadog but for figuring out why your AI agents fail" framing, market, demo, roadmap
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.3.2` One-pager summarizing product + traction/validation so far
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.3.3` Sketch Future Scope narrative: fleet-wide pattern detection, LangChain/CrewAI/AutoGen plugin integration (per A.13)
  Status: Not Started | Owner: | Notes:

### 5.4 Documentation
- [ ] `CT-5.4.1` Final README: setup, architecture overview, how to run, how to reproduce eval results
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.4.2` API documentation (OpenAPI/Swagger, auto-generated from FastAPI is fine — just verify it's complete)
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.4.3` Architecture doc finalized for submission/report (diagram + written walkthrough of all 5 layers)
  Status: Not Started | Owner: | Notes:

### 5.5 Buffer & Final Presentation
- [ ] `CT-5.5.1` Buffer week(s) for outstanding bugs found during polish
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.5.2` Presentation slides for academic defense/evaluation (distinct from pitch deck — emphasize novelty, rigor, results)
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.5.3` Full team rehearsal of defense presentation + demo
  Status: Not Started | Owner: | Notes:
- [ ] `CT-5.5.4` Final submission package assembled (paper, code repo link, demo link/video, presentation)
  Status: Not Started | Owner: | Notes:

### 5.6 Chat Playground — live-demo entry point (added 7 Dec 2026; not in the original plan)
*Added because* a live demo was scheduled for 8 Dec 2026 and the existing screens only replay prepared runs. *Why:* for presentations, the audience should see a user ask the system a question like a chatbot, see a wrong answer, and watch CausalTrace find the agent that caused it, inside the existing Screen 1 → 2 → 3 flow. An ad-hoc question has no test case, so "correct" was undefined and the run couldn't be replayed; user feedback now supplies it.
- [x] `CT-5.6.1` `POST /runs/{run_id}/feedback`: user verdict (`correct`, or `wrong` + expected answer, exact or contains) → the run's own test case `user-feedback-<run_id>`, `runs.is_correct` set, run becomes replayable
  Status: Done | Owner: | Notes: PR #61; api/feedback.py (pure) + api/feedback_service.py; no schema change (category golden / injected_failure as the run's injection says); 409 for runs created from a stored case; repeat feedback updates the same case
- [x] `CT-5.6.2` `GET /test-cases`: stored scenarios for suggestion chips (feedback cases hidden unless `include_feedback=true`)
  Status: Done | Owner: | Notes: api/routes/test_cases.py
- [x] `CT-5.6.3` Dashboard chat page `/chat` ("Try it" in the header): composer + failure injection + LLM toggle, scenario chips, staged pipeline animation, answer bubble with the recorded flow bar, 👍/👎 + expected-answer form, Find root cause (reference/LLM corrector) → blame-coloured flow bar, verdict, top blame, template explanation, links into Screens 2 and 3
  Status: Done | Owner: | Notes: src/pages/ChatPage.jsx, src/lib/chat.js; chat kept in sessionStorage across navigation; trace list / Screens 2–3 label feedback runs "chat feedback"
- [x] `CT-5.6.4` 🧪 Tests for the chat flow
  Status: Done | Owner: | Notes: tests/test_feedback.py (17, offline, incl. typed query + injected stale retrieval → feedback → reference replay blames retriever); tests/test_feedback_api.py (Postgres: feedback → replay, 409/404/422/401, test-case list); dashboard chat.test.js (10) + client/format tests; checked in headless Chromium against real pipeline output via a mock API
- [x] `CT-5.6.5` 📄 Docs: Dashboard §6a, Replay CLI & API ("Where correct comes from"), dashboard README
  Status: Done | Owner: | Notes: screenshots docs/images/dashboard/chat-*.png
- [ ] `CT-5.6.6` Run the Postgres-backed tests (`tests/test_feedback_api.py`) and `npm run lint`; fix anything they find
  Status: In Progress | Owner: | Notes: CI on PR #61: Python lint & test, Stack smoke test and security scan pass; dashboard lint found 1 error (`Date.now()` in ChatPage render, react-hooks/purity), fixed by moving turn ids to `newTurnId()` in lib/chat.js. CI's Python job has no Postgres, so `test_feedback_api.py` is skipped there: run `pytest tests/test_feedback_api.py` locally with `docker compose up -d postgres`
- [ ] `CT-5.6.7` Live demo on 8 Dec 2026, opening on the chat page, then Screens 2–3 and the Phase 4 numbers; rehearse against the live stack and record a backup video (`CT-5.2.5`)
  Status: In Progress | Owner: | Notes: scripted, verified inputs (reference corrector): `Can I return order #1055, headphones bought 20 days ago?` + stale retrieval, 👎 "No, outside the return window" → retriever; `Where's my order #1042?` + hallucinated tool argument, 👎 contains "delivered" → tool caller; `Can I return order #1042, a blender bought 10 days ago?` + context truncation, 👎 "Yes, eligible for return" → critic; same question without injection → 👍, no blame. Only orders #1042/#1055/#1099 exist; avoid un-injected "wrong" answers live (they are unattributed with the reference corrector). Fallbacks: `python scripts/phase4_demo.py --open --pause`, then the backup video
- [ ] `CT-5.6.8` (optional) Async replay for the LLM corrector from the chat page (background job + polling instead of one long request)
  Status: Not Started | Owner: | Notes: today the request is synchronous (up to REPLAY_DEADLINE_S); fine for reference-corrector demos
- [ ] `CT-5.6.9` (optional) Chat hint when the pipeline can't help: fallback answer ("needs an order number") or failed order lookup (e.g. #1000 isn't in the demo data; try #1042 / #1055 / #1099); dashboard only, no agent change
  Status: Not Started | Owner: | Notes: found while testing 7 Dec: questions without an order number or with an unknown one look broken to an audience

---

## Cross-Cutting Tasks (ongoing throughout all phases)

- [ ] `CT-X.1` Weekly team sync + progress update against this doc
  Status: Not Started | Owner: | Notes:
- [ ] `CT-X.2` Keep test coverage growing alongside features (not just at the end)
  Status: Not Started | Owner: | Notes:
- [ ] `CT-X.3` Keep README/setup docs in sync with actual repo state after every phase
  Status: Not Started | Owner: | Notes:
- [ ] `CT-X.4` Track LLM API spend monthly against the Phase 0 budget estimate
  Status: Not Started | Owner: | Notes:
- [ ] `CT-X.5` Maintain a running "decisions log" (architecture choices + why) — saves re-litigating decisions later and feeds directly into the paper's Method section
  Status: Not Started | Owner: | Notes:

---

## Risk Tracker

*(Sourced from Section A.11 of the project brief — revisit monthly)*

| Risk | Likelihood | Impact | Mitigation | Status |
|---|---|---|---|---|
| Counterfactual replay accidentally triggers real side effects (emails, payments, etc.) | Medium | High | Sandboxed/mocked execution mode (`CT-2.2.*`) built before any real-tool integration | Not Started |
| Explanation generator hallucinates claims not established by the causal test | Medium | High | Strict prompt constraints + guardrails (`CT-3.2.3`) + human eval pass (`CT-3.2.4`) | In Progress (fact-sheet input + 9 code-enforced guardrails + template fallback built; human eval pending) |
| No suitable public benchmark available / self-built dataset takes longer than planned | Medium | Medium | Start dataset work early (`CT-4.2.*` overlaps Phase 3, don't wait for Month 7) | Not Started |
| Prior art (*Causal Agent Replay*) too close to differentiate cleanly | Low–Medium | High | Deep read + written differentiation early (`CT-0.3.6`), revisit before paper writing | Not Started |
| Blame scoring formula doesn't generalize past the 4 seed failure scenarios | Medium | Medium | Validate on expanded dataset in Phase 4, not just original 4 scenarios | Not Started |

---

## Appendix — Feature Checklist (mapped to Architecture Layers from the Brief)

Quick cross-reference so you can sanity-check nothing from the original architecture (A.5–A.8) got dropped along the way.

- [ ] Instrumentation layer (wraps agent calls, logs to DAG) → `CT-1.2.*`
- [ ] Causal engine (counterfactual replay, blame scoring) → `CT-2.*`
- [ ] Failure classifier (per-node failure type tagging) → `CT-3.1.*`
- [ ] Explanation generator (plain-language, causally-grounded) → `CT-3.2.*`
- [ ] Dashboard Screen 1 — Trace list → `CT-3.4.*`
- [ ] Dashboard Screen 2 — Flow bar / DAG + root cause card → `CT-3.5.*`
- [ ] Dashboard Screen 3 — Agent drill-down → `CT-4.1.*`
- [x] Chat playground (live-demo entry point: ask, judge, find root cause) → `CT-5.6.*`
- [ ] Docker packaging / deployment → `CT-3.6.*` (done), `CT-5.2.1`
- [ ] Evaluation against benchmark/self-built dataset → `CT-4.2.*`, `CT-4.3.*`
- [ ] Paper → `CT-5.1.*`
- [ ] Startup pitch materials (optional track) → `CT-5.3.*`
