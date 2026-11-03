# CausalTrace — Phase 1 Milestone Demo

**Task:** `CT-1.5.3`
**What it proves:** the whole Phase 1 loop works end to end — *run the pipeline → inject a failure → detect the wrong outcome → store the trace in Postgres → reload it as a DAG → see exactly which node was corrupted.* No replay yet (that is Phase 2).
**Duration:** ~3 minutes live. **Needs:** Postgres up + schema applied. No LLM key required.

---

## 1. Pre-flight (30 s)

```powershell
docker-compose up -d                     # postgres + api; wait for (healthy)
docker ps --filter name=causaltrace
Get-Content api\db\schema.sql | docker exec -i causaltrace-postgres psql -U causaltrace -d causaltrace -v ON_ERROR_STOP=1
pytest -q                                 # expect: all passed, 0 skipped (DB up)
```
Make sure `DATABASE_URL` in `.env` points at your host port (5433 if you use the override).

## 2. Script

### Part A — the pipeline and the DAG (script: `milestone_demo.py`)

```powershell
python scripts\milestone_demo.py
```

| Step | Say | Point at |
|---|---|---|
| 1 Golden run | "Five agents, one customer question. It answers correctly." | `correct? True`, `No, outside the return window` |
| 2 Injected run | "Same question. We corrupt **only the retriever**: it returns the 30-day policy instead of the electronics 14-day one. The pipeline raises no error, it just gives a wrong answer." | `correct? False`, `Yes, eligible for return` |
| 3 Reload from DB | "Both traces are stored in Postgres and rebuilt as DAGs." | same 5-node chain for both |
| 4 Diff | "Today we can *see* where the runs diverge. The first node that differs is the retriever; critic and executor differ only because they inherited the bad policy." | `DIFFERS` on `[1] retriever`, then `[3]`, `[4]` |
| 5 Close | "That tells us where to look. It doesn't yet *prove* the retriever is the cause. That is Phase 2: substitute a corrected retriever output, re-run downstream, and measure whether the answer flips." | last banner |

### Part B — the same flow through the API (45 s)

```powershell
$h = @{ "X-API-Key" = "<your key>" }
$run = Invoke-RestMethod -Method Post http://localhost:8000/runs -Headers $h -ContentType "application/json" `
  -Body '{"query":"Can I return order #1055, headphones bought 20 days ago?","injected_failure_type":"stale_retrieval"}'
$run.final_output.response_text
$run.nodes | Select sequence_index, agent_role
Invoke-RestMethod "http://localhost:8000/runs?injected_failure_type=stale_retrieval" -Headers $h
```

### Part C — durability (optional, 60 s)

`docker-compose down` → `docker-compose up -d` → `GET /runs/{id}` still returns the run (named volume). `down -v` wipes it.

## 3. Recorded run (real output)

Executed against Postgres 16 with the schema applied; run ids and 0 ms latencies are as printed (the deterministic agents are that fast).

```
========================================================================
1. GOLDEN RUN — pipeline behaves correctly
========================================================================
case            : golden-3
query           : Can I return order #1055, headphones bought 20 days ago?
injection       : none
final response  : No, outside the return window
correct?        : True   (check: exact_match)
stored run_id   : 3adefc81-fb0c-450a-9e58-66a4fdb16795  (5 nodes, 4 edges)

========================================================================
2. SAME QUERY, FAILURE INJECTED into the retriever
========================================================================
case            : injected-stale-retrieval-1
query           : Can I return order #1055, headphones bought 20 days ago?
injection       : {'force_policy_id': 'standard_30_day'}
final response  : Yes, eligible for return
correct?        : False   (check: exact_match)
stored run_id   : 3b540db2-f554-4190-875e-0b7509861155  (5 nodes, 4 edges)

========================================================================
3. RELOAD BOTH TRACES FROM POSTGRES AS DAGs
========================================================================

[golden]
planner -> retriever -> tool_caller -> critic -> executor
  [0] planner      latency=0ms
  [1] retriever    latency=0ms
  [2] tool_caller  latency=0ms  tools=['get_order_status']
  [3] critic       latency=0ms
  [4] executor     latency=0ms
  nodes=5 edges=4
(the [injected] DAG is identical in shape)

========================================================================
4. DIFF THE TWO STORED TRACES — which node differs?
========================================================================
  [0] planner      identical
  [1] retriever    DIFFERS
        input.force_policy_id: None -> 'standard_30_day'
        output.category: 'electronics' -> 'standard'
        output.policy_id: 'electronics_14_day' -> 'standard_30_day'
  [2] tool_caller  identical
  [3] critic       DIFFERS
        input.policy_id: 'electronics_14_day' -> 'standard_30_day'
        output.decision: 'not_eligible' -> 'eligible'
        output.return_window_days: 14.0 -> 30.0
  [4] executor     DIFFERS
        input.decision: 'not_eligible' -> 'eligible'
        output.response_text: 'No, outside the return window' -> 'Yes, eligible for return'

========================================================================
5. ROUND-TRIP CHECK
========================================================================
same role chain after reload: True
```
(Some `critic`/`executor` input/output lines trimmed here for space; the script prints them all.)

**API portion (real):**
```
/health            -> {"status":"ok","service":"causaltrace-api"}
GET /runs, no key  -> 401
POST /runs (stale_retrieval)
  status: completed | created_by: demo | injected: stale_retrieval
  response: Yes, eligible for return
  nodes: planner, retriever, tool_caller, critic, executor | edges: 4
GET /runs?injected_failure_type=stale_retrieval -> total 1
```

## 4. Phase 1 acceptance checklist

| Capability | Evidence | Done |
|---|---|---|
| 5-agent pipeline, 9 seed cases correct/incorrect as designed | `tests/test_pipeline.py`, `test_correctness_and_replay_inputs.py` | ✅ |
| LLM wiring with graceful fallback | `test_pipeline_llm_regression.py` (9 cases × 3 client states) | ✅ |
| Instrumentation → DAG | `test_instrumentation.py`, `test_dag.py`, `test_pipeline_instrumentation.py` | ✅ |
| Postgres persistence + round trip | `test_persistence.py` (live DB), demo step 3/5 | ✅ |
| Replay-sufficient traces | `test_every_node_replays_from_its_recorded_input` (9 cases) | ✅ |
| REST API + auth | `test_api.py`, demo Part B | ✅ |
| Onboarding + schema review | `CausalTrace_Onboarding_...md`, `CausalTrace_Phase1_Schema_Review.md` | ✅ |
| Full suite | **259 passed, 0 skipped** (live Postgres 16) | ✅ |

## 5. Known limits to state out loud

- Latencies are ~0 ms because agents are deterministic; LLM-mode demos (`scripts\demo_live.py`) show real latency/token usage.
- No blame score or "why" yet: the diff shows *where* runs diverge, not *causation* (Phase 2).
- The schema is applied manually (open item F5 in the schema review).
- `GEMINI_API_KEY` is only needed for `use_llm` demos; none of the above uses it.
