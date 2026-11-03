# CausalTrace — Onboarding: Run the Toy Pipeline & Inspect a Trace

**Task:** `CT-1.5.1`
**Audience:** a teammate who has just cloned the repo and wants to run the pipeline, break it on purpose, and read the resulting trace.
**Time to complete:** ~20 minutes.
**Next after this doc:** `CausalTrace_Phase1_Milestone_Demo.md` (the 3-minute demo) · `CausalTrace_Phase1_Schema_Review.md` (what Phase 2 builds on)
**Related docs:** `README.md` (env setup) · `docs/DOCKER_GUIDE.md` (Docker/Postgres) · `docs/CausalTrace_Toy_Pipeline_Test_Cases.md` (the 9 cases) · `docs/CausalTrace_Data_Model.md` (what a trace contains)

---

## 1. What you are about to run

A fixed 5-agent e-commerce support pipeline:

```
planner -> retriever -> tool_caller -> critic -> executor
```

Not every agent runs on every query. The planner decides what is needed:

| Query type | Example | Agents that run |
|---|---|---|
| order status | "Where's my order #1042?" | planner, tool_caller, critic, executor |
| return eligibility | "Can I return order #1042, a blender bought 10 days ago?" | all 5 |
| policy question | "What's your return policy on gift cards?" | planner, retriever, critic, executor |
| refund | "Refund order #1042, I already confirmed eligibility." | planner, tool_caller, critic, executor |

Every agent that runs becomes one **node** in the trace. Consecutive nodes are linked by **sequential edges**. Together they form the DAG that the Phase 2 causal engine will replay.

By default the pipeline is **fully deterministic** (rules and fixtures, no network). Passing an `llm_client` switches planner, retriever, critic and executor onto their Gemini paths, with automatic fallback to the deterministic logic if the LLM output is unusable. `tool_caller` never uses an LLM.

---

## 2. One-time setup

From the repo root.

**Windows (PowerShell)**
```powershell
py -3.12 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
```

**macOS / Linux**
```bash
./setup_env.sh && source venv/bin/activate
```

Copy the env template and fill it in:
```powershell
Copy-Item .env.example .env
```

| `.env` variable | Needed for |
|---|---|
| `DATABASE_URL` | saving/loading traces from your host (use port `5433` if you have a `docker-compose.override.yml`) |
| `API_KEYS` | calling the API (`name:key`; the key is the part after the colon) |
| `GEMINI_API_KEY` | **only** LLM mode. Everything in sections 3–5 works without it |

---

## 3. Check your install (no database needed)

```powershell
pytest -q
```

Expected: **259 passed** with Postgres up. Without Postgres, the DB-backed tests (`test_persistence.py`, `test_db_models.py`, DB parts of `test_api.py`) show as **skipped**. Run `pytest -rs` to see the skip reasons. A green run with skips is *not* a full pass; repeat after section 6 with Postgres up.

---

## 4. Run the pipeline and see the DAG

### 4.1 The quick way

```powershell
python scripts\show_dag.py
```

This runs four cases (golden-1, golden-2, golden-4, stale-retrieval) and prints, for each, the role chain plus one line per node:

```
run 3f1c...
planner -> retriever -> tool_caller -> critic -> executor
  [0] planner      id=9a2b41c0  latency=0ms
  [1] retriever    id=...
  [2] tool_caller  id=...  tools=['get_order_status']
  ...
  nodes=5 edges=4
```

Add `--draw` (needs matplotlib, already in `requirements-dev.txt`) to also save PNGs under `data\generated\` (gitignored).

### 4.2 Interactive, with the real LLM (needs `GEMINI_API_KEY`)

```powershell
python scripts\demo_live.py
```

Type a customer query, pick an injection (1–5), and it prints every node's output, model and token usage plus the final response. If the LLM misbehaves you will see a "LLM fallback warning" line. That is the fallback working, not a bug.

### 4.3 From your own Python

```python
import sys
sys.path.insert(0, "agents")           # agents import each other as top-level modules

from pipeline import run_pipeline
from instrumentation.instrument import Trace, active_trace
from instrumentation.dag import build_dag, render_dag_text

trace = Trace()
with active_trace(trace):               # without this block, nothing is recorded
    run = run_pipeline("Can I return order #1042, a blender bought 10 days ago?")

print(run.final_output["response_text"])   # Yes, eligible for return
print(render_dag_text(build_dag(trace)))
```

---

## 5. Break it on purpose (failure injection)

Each injection corrupts exactly one node in an otherwise-correct run. These are the ground-truth cases the causal engine will be validated against in Phase 2.

| Failure type | `run_pipeline(...)` kwarg | Base query | Corrupted node | What you should see |
|---|---|---|---|---|
| `hallucinated_tool_arg` | `force_order_id="1099"` | Where's my order #1042? | tool_caller | Reply is about order **#1099** (desk lamp, in_transit). No error is raised: the wrong order is valid. |
| `schema_mismatch` | `force_amount="49.99 dollars"` | Refund order #1042, ... | tool_caller | `tool_caller.output.error` is set, `confirmation` is `None`, reply says the refund could not be processed. |
| `stale_retrieval` | `force_policy_id="standard_30_day"` | Can I return order #1055, headphones bought 20 days ago? | retriever | Reply is **"Yes, eligible for return"** (should be "No, outside the return window"). |
| `context_truncation` | `truncate_fields=["order_date","status"]` | Can I return order #1042, a blender bought 10 days ago? | critic | `critic.output.used_fallback` is `True`, reply is **"No, outside the return window"** (should be "Yes"). |

Example:
```python
trace = Trace()
with active_trace(trace):
    run = run_pipeline(
        "Can I return order #1055, headphones bought 20 days ago?",
        force_policy_id="standard_30_day",
    )
print(run.final_output["response_text"])   # Yes, eligible for return  <- wrong on purpose
```

You can also run any seed case by name and get a correct/incorrect verdict:
```python
from causal_engine.cases import CASES_BY_NAME, run_case
trace, run, ok = run_case(CASES_BY_NAME["injected-stale-retrieval-1"])
print(ok)   # False
```

Where to look to confirm which node was corrupted: `trace.step("retriever").output["policy_id"]`, `trace.step("tool_caller").output["args"]`, `trace.step("critic").output["used_fallback"]`.

---

## 6. Store a trace and read it back

### 6.1 Start Postgres and apply the schema

```powershell
docker-compose up -d postgres
# wait until `docker ps --filter name=causaltrace` shows (healthy), then:
Get-Content api\db\schema.sql | docker exec -i causaltrace-postgres psql -U causaltrace -d causaltrace -v ON_ERROR_STOP=1
```
The schema is idempotent. "already exists, skipping" notices are normal. (The schema is **not** auto-applied yet; see DOCKER_GUIDE §6 gotcha 3.)

### 6.2 CLI round trip

```powershell
python scripts\demo_persist.py save        # runs the pipeline, stores the trace, prints the run_id
python scripts\demo_persist.py list        # 10 most recent runs
python scripts\demo_persist.py load <run_id>
```
`load` rebuilds the NetworkX DAG from the database and prints the same text view as `show_dag.py`.

### 6.3 Inspect with SQL

```powershell
docker exec -it causaltrace-postgres psql -U causaltrace -d causaltrace
```
```sql
-- latest runs
SELECT run_id, status, injected_failure_type, duration_ms, created_by
FROM runs ORDER BY started_at DESC LIMIT 5;

-- the nodes of one run, in pipeline order
SELECT sequence_index, agent_role, latency_ms, model_used
FROM nodes WHERE run_id = '<run_id>' ORDER BY sequence_index;

-- one node's exact input and output
SELECT jsonb_pretty(input) AS input, jsonb_pretty(output) AS output
FROM nodes WHERE run_id = '<run_id>' AND agent_role = 'critic';

-- the edges
SELECT source_node_id, target_node_id, edge_type FROM edges WHERE run_id = '<run_id>';
```

---

## 7. Use the API

Start the stack (`docker-compose up -d`), then set your key (the part **after** the colon in `API_KEYS`):

```powershell
$h = @{ "X-API-Key" = "<your key>" }

Invoke-RestMethod http://localhost:8000/health                      # open, no key needed

$run = Invoke-RestMethod -Method Post http://localhost:8000/runs -Headers $h -ContentType "application/json" `
  -Body '{"query":"Can I return order #1055, headphones bought 20 days ago?","injected_failure_type":"stale_retrieval"}'

$run.final_output.response_text                                     # Yes, eligible for return (wrong on purpose)
$run.nodes | Select sequence_index, agent_role                      # the 5 nodes
Invoke-RestMethod "http://localhost:8000/runs/$($run.run_id)" -Headers $h
Invoke-RestMethod "http://localhost:8000/runs?injected_failure_type=stale_retrieval" -Headers $h
```

Or open `http://localhost:8000/docs`, click **Authorize**, paste the key, and use **Try it out**.

`POST /runs` body fields: `query` (required, 1–500 chars) · `injected_failure_type` (optional: `hallucinated_tool_arg`, `schema_mismatch`, `stale_retrieval`, `context_truncation`) · `use_llm` (default `false`).

Status codes: `201` created · `401` missing/wrong key · `503` `API_KEYS` unset (fail-closed) or LLM unavailable · `422` bad body · `404` unknown run.

---

## 8. How to read a node

Each node mirrors one `nodes` row (see Data Model §5):

| Field | Meaning |
|---|---|
| `agent_role` / `sequence_index` | which agent, and its position among the agents that actually ran (0-based, no gaps) |
| `input` | exactly what the agent received. Includes any injection hook that was active: `force_order_id`, `force_amount` (tool_caller), `force_policy_id` (retriever), `truncate_fields` (critic) |
| `output` | exactly what it produced. This is what the causal engine will substitute during replay |
| `expected_output_schema` | JSON Schema for `output`; Phase 2 constrains "corrected outputs" to this |
| `tool_calls` | `[{tool_name, args, mocked_result}]`, only populated for tool_caller |
| `token_usage` / `model_used` | `NULL` on deterministic nodes; real values on LLM-path nodes |
| `latency_ms`, `started_at`, `completed_at` | timing |

Structure comes from the `edges` table. `parent_node_id` is derived from edges when loading and is never stored.

---

## 9. Where things live

| Path | What |
|---|---|
| `agents/` | the 5 agents + `pipeline.py` (`run_pipeline`) |
| `instrumentation/instrument.py` | `@instrument`, `instrumented_call`, `Trace`, `active_trace` |
| `causal_engine/` | `correctness.py` (is the final output correct?) and `cases.py` (the 9 seed cases as data + `run_case`). Phase 2 engine code goes here |
| `instrumentation/dag.py` | `build_dag`, `render_dag_text`, `draw_dag`, `downstream_of` |
| `api/` | FastAPI app, auth, routes, services; `api/db/` = schema, models, persistence |
| `scripts/` | `show_dag.py`, `demo_live.py`, `demo_persist.py`, `milestone_demo.py` |
| `tests/` | one test file per module + the 9-case regression matrix |

---

## 10. Troubleshooting (quick)

| Symptom | Fix |
|---|---|
| `ModuleNotFoundError: planner` (or other agent) in your own script | add `sys.path.insert(0, "agents")` and run from the repo root |
| Trace is empty after `run_pipeline` | you forgot the `with active_trace(trace):` block |
| `RuntimeError: GEMINI_API_KEY not set` | only imported in LLM mode; set it in `.env` or don't use `demo_live.py` / `use_llm` |
| DB tests are skipped | Postgres isn't reachable from your host; check `DATABASE_URL` and the port (5433 with override) |
| API returns 401/503 | see section 7 status codes, and DOCKER_GUIDE §6/§10 |
| Anything Docker-related | DOCKER_GUIDE §10 |

---

## 11. Done when you can

- [ ] run `pytest -q` green (with DB up: no skips)
- [ ] print the DAG for a golden case and an injected case
- [ ] name which node each of the 4 injections corrupts, and how you can tell from the trace
- [ ] save a run, reload it by `run_id`, and find it with SQL and with `GET /runs/{id}`
- [ ] run `python scripts\milestone_demo.py` and explain the diff in step 4
