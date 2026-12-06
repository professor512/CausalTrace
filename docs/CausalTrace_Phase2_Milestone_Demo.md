# CausalTrace — Phase 2 Milestone Demo

**Task:** `CT-2.5.3`
**What it proves:** for a failed run, CausalTrace *proves* which agent
caused the failure. The demo triggers a replay through the API, shows blame
per agent, names the root cause, and shows the evidence: correcting that
agent alone turns the wrong answer into the right one. Phase 1 could only
show where two runs diverged; Phase 2 establishes cause.
**Duration:** about 4 minutes live. **Needs:** Docker (Postgres + API) and
the API key. No LLM key needed for the main demo.

---

## 1. Pre-flight (1 min, before the audience arrives)

```powershell
docker compose up -d                              # postgres + api
docker compose exec api printenv API_KEYS         # the key the API really uses (name:key)
$env:CAUSALTRACE_API_KEY = "<the part after the colon>"
Invoke-RestMethod http://localhost:8000/health    # status ok
python scripts/phase2_demo.py --offline           # rehearsal, no API needed
pytest -q                                         # all passed, 0 skipped
```

If the API container predates CT-2.4, restart it once so it creates the new
tables: `docker compose restart api`.

## 2. Script

```powershell
python scripts/phase2_demo.py --pause
```

| Step | Say | Point at |
|---|---|---|
| 1 API up | "Everything goes through the real API and Postgres." | `health: ok` |
| 2 Failing run | "A customer asks about returning headphones bought 20 days ago. We secretly corrupt **one** agent; the system isn't told which. The answer comes back wrong, with no error raised." | `answer: 'Yes, eligible…'`, `expected: 'No, outside…'`, `correct? False` |
| 3 Replay | "One API call. CausalTrace corrects each agent in turn, re-runs everything downstream, and measures whether the answer becomes right. Only fixing the retriever does: 100% of the blame." | `Verdict: ROOT CAUSE -> retriever`, the 100% bar |
| 4 Evidence | "This isn't a guess. Here is the corrected retriever output: the electronics 14-day policy instead of the 30-day one. With only that change, the final answer becomes correct. And the replays can't do damage: every tool call is sandboxed." | `final answer with only retriever corrected: 'No, outside the return window'`, `correct after this one change? True` |
| 5 Stored | "The result is stored against the run, ready for the explanation layer and the dashboard in Phase 3." | `GET /runs/{id}/replays` batch line |
| Close | "Logs tell you *what* happened. Counterfactual replay tells you *which agent caused it*, with evidence." | final banner |

### Optional extras (1–2 min each)

```powershell
python scripts/phase2_demo.py --case injected-hallucinated-tool-arg-1    # the tool caller invents an order id
python scripts/phase2_demo.py --case injected-context-truncation-1       # the critic loses fields
python scripts/phase2_validation.py --db --include-multi                 # once: seeds the two-fault case
python scripts/phase2_demo.py --case injected-multi-fault-1              # two faults that mask each other -> 50/50 joint
python scripts/phase2_validation.py                                      # all 9 cases through the API: 4/4 attributed, 0/5 false positives
```

The LLM corrector (the research method) is `--corrector llm`. It needs
`GEMINI_API_KEY` in the API container, takes about a minute, and is better
shown from a recording. Expect occasional blame "leaking" to the critic or
executor (compensation; see the Methods doc §8.2).

### Plain PowerShell version (no script)

```powershell
$h = @{ "X-API-Key" = $env:CAUSALTRACE_API_KEY }
$run = Invoke-RestMethod -Method Post -Uri http://localhost:8000/runs -Headers $h -ContentType "application/json" -Body '{"test_case_name": "injected-stale-retrieval-1"}'
$run.final_output.response_text; $run.is_correct
$rep = Invoke-RestMethod -Method Post -Uri "http://localhost:8000/runs/$($run.run_id)/replay" -Headers $h
$rep.verdict; $rep.primary_root_cause; $rep.nodes | Select-Object agent_role, blame
```

## 3. Recorded runs

**Through the API (real, 2026-12-06).** Context-truncation case, from the
CT-2.4 verification: `verdict = root_cause`, `primary_root_cause = critic`,
and blame planner 0 / retriever 0 / tool_caller 0 / **critic 1.0** /
executor 0.

**Full script, recorded with `--offline`** (same engine and same output
format; offline runs keep results in memory instead of Postgres, and step 1
shows the in-memory backend). Replace this with an `--api` recording after
the first live run:

```
========================================================================
1. The API is up
========================================================================
health      : {'status': 'ok', 'service': 'in-memory engine (no API, no database)'}

========================================================================
2. A failing run  (test case injected-stale-retrieval-1)
========================================================================
query       : Can I return order #1055, headphones bought 20 days ago?
injected    : stale_retrieval  (we know the culprit: retriever; the engine is not told)
answer      : 'Yes, eligible for return'
expected    : 'No, outside the return window'
correct?    : False
run_id      : 7c519ae5-c96d-44fa-bf86-ca95f1e6000a

========================================================================
3. POST /runs/{id}/replay   (corrector=reference, trials/agent=1)
========================================================================
Run 7c519ae5-c96d-44fa-bf86-ca95f1e6000a  case injected-stale-retrieval-1  corrector=reference  trials/node=1
Replay batch 9fa58fc0-cd59-49a3-803c-3620db3a2053
Verdict: ROOT CAUSE -> retriever

  agent          blame                        sufficiency  fixes  rank
  planner         0.0%                               0.00    0/1
  retriever     100.0%  ####################         1.00    1/1     1  <- root cause
  tool_caller     0.0%                               0.00    0/1
  critic          0.0%                               0.00    0/1
  executor        0.0%                               0.00    0/1

Replays: 1   corrections: 5   tokens: 0   suppressed side effects: 0

========================================================================
4. The evidence behind the verdict
========================================================================
retriever: corrected output -> {"category": "electronics", "match_score": 3.0, "matched_keywords": ["headphone", "headphones", "phone"], "policy_id": "electronics_14_day", "policy_text": "Electronic items (for example headphones, chargers, cables, laptops, and phones) may only be returned within 14 days of purchase.", "raw_query"
  final answer with only retriever corrected: 'No, outside the return window'
  correct after this one change?           : True
every replay ran in the CT-2.2 side-effect sandbox (live tools blocked); writes suppressed: 0

========================================================================
5. Replays of this run   (offline: kept in memory, nothing stored)
========================================================================
  batch 9fa58fc0-cd59-49a3-803c-3620db3a2053  verdict=root_cause  root causes=['retriever']  by=offline
  1 replay(s) for run 7c519ae5-c96d-44fa-bf86-ca95f1e6000a

========================================================================
Result: root cause matches the injected fault
========================================================================
```

## 4. If something goes wrong

| Symptom | Fix |
|---|---|
| `401 … printenv API_KEYS` | The key doesn't match the container's. Use the value printed by `docker compose exec api printenv API_KEYS`, or set it with `--api-key` |
| `cannot reach the API` | `docker compose up -d`, then check `docker compose logs api --tail 50` |
| 500 mentioning `replay_batches` | `docker compose restart api` (creates the CT-2.4 tables) |
| `422 unknown test_case_name` for the multi-fault case | Run `python scripts/phase2_validation.py --db --include-multi` once |
| Exit code 1 / `MISMATCH` | The blamed agent differs from the injected one. Expected only with `--corrector llm` (compensation) |
