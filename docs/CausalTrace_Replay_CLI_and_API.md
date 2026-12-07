# CausalTrace — Replay a Stored Run: CLI, Storage, API

**Tasks:** `CT-2.4.1` (CLI) · `CT-2.4.2` (store replay results) · `CT-2.4.3` (`POST /runs/{id}/replay`)
**Code:** `scripts/replay_run.py`, `api/replay_service.py`, `api/db/replay_store.py`, `api/routes/runs.py`, `causal_engine/report_format.py`
**Schema:** `replay_batches` (new) + `replay_results` in `api/db/schema_phase2.sql`
**Tests:** `tests/test_replay_storage_api.py` (Postgres), `tests/test_blame_report_format.py` (offline)

---

## 1. What happens on a replay

```
stored run (runs/nodes/edges)
   │  load_trace_dict
   ▼
resolve "correct"  ── run.test_case_id, or test_case_name (same query required)
   │
   ▼
score_trace (CT-2.3)  ── corrector per node → replay downstream in the CT-2.2 sandbox → blame
   │
   ▼
tag_report (CT-3.1.7) ── failure type per blamed node (skip with classify=false / --no-classify)
   │
   ▼
save_replay_batch (CT-2.4.2)
   ├── replay_batches          1 row: verdict, root causes, corrector, full report JSON
   ├── replay_results          1 row per tested node: corrected_output, outcome, blame_score
   └── classification_results  1 row per tagged node (CT-3.1.7; see CausalTrace_Failure_Classifier.md §8)
```

The CLI and the API both call the same function,
`api.replay_service.replay_run()`, so they cannot drift apart.

**Where "correct" comes from.** Blame needs a correctness check.
- Runs created from a test case (`POST /runs` with `test_case_name`, or
  `--new-run`) carry `test_case_id`, and that case is used.
- An ad-hoc run (plain `query`) has none. Pass `test_case_name` for a case
  with the **same query**, or the replay is rejected (422 / exit 2). A run's
  own test case can't be overridden with a different one.
- Or give the ad-hoc run **user feedback** first (CT-5.6.1, the dashboard's
  chat page): `POST /runs/{run_id}/feedback` with `{"verdict": "correct"}` or
  `{"verdict": "wrong", "expected_answer": "...", "match": "exact" | "contains"}`.
  This creates (or updates) the run's own test case `user-feedback-<run_id>`,
  links the run and sets `is_correct`; the run then replays like a seeded
  one. Returns `RunDetail`. Errors: `404` unknown run · `409` run created
  from a stored test case · `422` invalid body, run not completed, no text
  answer. `GET /test-cases` lists the stored scenarios (feedback cases only
  with `include_feedback=true`).

Only `completed` runs with an executor node can be replayed.

---

## 2. CLI (CT-2.4.1)

Needs Postgres (`docker compose up -d postgres`, `DATABASE_URL` in `.env`).

```powershell
python scripts/replay_run.py --list                                   # recent runs + test case
python scripts/replay_run.py --new-run injected-stale-retrieval-1     # create a run, then replay it
python scripts/replay_run.py <run_id>                                 # replay + store + print
python scripts/replay_run.py <run_id> --no-save                       # print only
python scripts/replay_run.py <run_id> --corrector llm --trials 3 --rpm 14
python scripts/replay_run.py <run_id> --test-case golden-2            # ad-hoc run
python scripts/replay_run.py --show <run_id>                          # stored replays of a run
python scripts/replay_run.py --show <run_id> --batch <replay_batch_id>
```

Output:

```
Run 853b…  case injected-stale-retrieval-1  corrector=reference  trials/node=1
Verdict: ROOT CAUSE -> retriever

  agent          blame                        sufficiency  fixes  rank
  planner         0.0%                               0.00    0/1
  retriever     100.0%  ####################         1.00    1/1     1  <- root cause
  tool_caller     0.0%                               0.00    0/1
  critic          0.0%                               0.00    0/1
  executor        0.0%                               0.00    0/1

Replays: 1   corrections: 5   tokens: 0   suppressed side effects: 0

Stored as replay batch 6a1e…  (GET /runs/853b…/replays/6a1e…)
```

Exit codes: `0` ok · `2` bad request (unknown run, no test case, failed run,
bad `--trials`) · `3` Postgres unreachable · `4` LLM unavailable.
`--json` prints the full report instead of the table.

---

## 3. Storage (CT-2.4.2)

**`replay_batches`** (new): one row per replay call.

| Column | Notes |
|---|---|
| `replay_batch_id` (PK) | groups this replay's `replay_results` rows (Data Model §8) |
| `run_id` → runs | cascade delete |
| `test_case_id` → test_cases | which correctness definition was used |
| `corrector` | `reference` / `llm` / `manual` |
| `model_used` | e.g. `gemini-3.5-flash-lite`, `reference:clean_rerun` |
| `trials_per_node` | ≥ 1 |
| `verdict` | `not_failed` / `root_cause` / `joint_cause` / `unattributed` / `inconclusive` |
| `original_correct` | |
| `primary_root_cause` | set **iff** verdict is `root_cause` or `joint_cause` (CHECK) |
| `root_causes` | JSON array |
| `report` | full `BlameReport.to_dict()`: per-node sufficiency, fixes, rank, errors, counterfactual final answer, joint repair log, cost, suppressed side effects |
| `created_by`, `started_at`, `completed_at`, `duration_ms` | |

**`replay_results`** (existing, unchanged columns): one row per **tested**
node. `blame_score` = the node's blame; `corrected_output`,
`outcome_after_intervention` and `model_used` come from the representative
trial (the first fixing trial, otherwise the first valid one).
- New composite FK `(run_id, replay_batch_id) → replay_batches`: a result
  row can't belong to another run's batch. It is added `NOT VALID`, so it
  doesn't fail on pre-existing rows but is enforced for all new ones.
- A node whose correction failed on every trial has no corrected output, so
  it has no `replay_results` row. Its errors are in `report.nodes[]`.

**Why a batch table?** The Data Model's `replay_batch_id` grouped results
but had nowhere to hold the run-level verdict, root causes or corrector.
The explanation layer (CT-3.2) and the dashboard need those per replay.

**Not stored:** the counterfactual traces as `runs` rows. They would show up
in the run list. Each node's counterfactual final answer is kept in
`report.nodes[].replayed_final_output`, which is enough for the
actual-vs-corrected answer; full counterfactual traces can be added for
dashboard Screen 3.

---

## 4. API (CT-2.4.3)

All endpoints require `X-API-Key`.

### `POST /runs/{run_id}/replay` → 201 `ReplayBatchDetail`

The body is optional; every field has a default:

```json
{"corrector": "reference", "trials": 1, "test_case_name": null, "joint_fallback": true, "classify": true}
```

| Field | Values |
|---|---|
| `corrector` | `reference` (oracle baseline, offline, free) or `llm` (the research method, needs `GEMINI_API_KEY`) |
| `trials` | 1–5 per node (LLM: 3) |
| `test_case_name` | only for runs created without a test case; must have the same query |
| `joint_fallback` | multi-fault fallback (CT-2.3.5) |
| `classify` | tag blamed nodes with a predicted failure type (CT-3.1.7) |

Response: the summary fields plus `nodes[]` (per agent: `blame`,
`sufficiency`, `fixes`, `rank`, `corrected_output`,
`outcome_after_intervention`, `replayed_final_output`, `errors`,
`replay_id`, and since CT-3.1.7 `predicted_failure_type`,
`failure_type_confidence`, `failure_type_probabilities`,
`classification_id`), `contributors`, `tie`, `tie_break`, `joint`, `cost`,
`suppressed_side_effects`. Summaries also carry `failure_type` (the primary
root cause's predicted type) and `classifier` (model version).

Errors: `404` unknown run · `422` invalid body, no or mismatched test case,
incomplete run · `503` LLM unavailable · `401` / `503` auth.

**Synchronous by design for v1.** With the reference corrector it returns
in well under a second. With the LLM corrector it can take minutes
(≈ nodes × trials calls, plus rate-limit waits), so use the CLI for LLM
runs, or a client timeout of several minutes. A background-job version
belongs with the dashboard work.

### `GET /runs/{run_id}/replays` → `ReplayBatchList`
Every stored replay of the run, newest first (`limit`, `offset`).

### `GET /runs/{run_id}/replays/{replay_batch_id}` → `ReplayBatchDetail`
One stored replay; same shape as the POST response.

```powershell
$h = @{ "X-API-Key" = "dev-secret-change-me" }
$run = Invoke-RestMethod -Method Post -Uri http://localhost:8000/runs -Headers $h `
  -ContentType "application/json" -Body '{"test_case_name": "injected-stale-retrieval-1"}'
$rep = Invoke-RestMethod -Method Post -Uri "http://localhost:8000/runs/$($run.run_id)/replay" -Headers $h
$rep.verdict; $rep.primary_root_cause; $rep.nodes | Select-Object agent_role, blame
```

---

## 5. Safety

Every replay goes through the CT-2.2 sandbox. A test replays stored refund
runs (golden-5 and the schema-mismatch case) and asserts that zero live tool
calls happen.

---

## 6. Explanations (CT-3.2.5)

A stored replay batch can be explained in plain language; full design in
`CausalTrace_Explanation_Generator.md`.

| Endpoint | |
|---|---|
| `POST /runs/{run_id}/explain` | body (optional) `{"replay_batch_id": null, "generator": "llm"}`: explain the run's newest replay batch (or the given one) → 201. 409 if never replayed, 503 for `llm` without `GEMINI_API_KEY` |
| `GET /runs/{run_id}/explanations` | stored explanations, newest first (`limit`, `offset`) |
| `GET /runs/{run_id}/explanations/{explanation_id}` | one explanation |

```bash
python scripts/explain_run.py <run_id> --generator template   # CLI equivalent
```

