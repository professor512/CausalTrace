# CausalTrace — Phase 3 Milestone Demo

**Task:** `CT-3.7.1`

**What it proves:** the whole loop now works in the dashboard, with no
terminal. Open the run list, pick a failed run, click **Replay with fix**,
and the agent flow turns red on the agent that caused the failure. The
dashboard then names the kind of failure and explains it, sentence by
sentence, from the replay evidence. Phase 2 proved the cause through the API;
Phase 3 makes it visible, classified and explained.

**Duration:** about 5 minutes live.

**Needs:** Docker (`docker compose up`, CT-3.6) and a browser. No API key to
type, no venv, no LLM key.

| Before the replay (live step) | After: coloured flow, root cause, explanation + evidence |
|---|---|
| ![before](images/dashboard/demo-before-replay.png) | ![after](images/dashboard/demo-explained.png) |

---

## 1. Pre-flight (2 min, before the audience arrives)

```powershell
docker compose up -d --build --wait        # postgres, api, dashboard all healthy
python scripts\smoke_stack.py              # ALL 8 CHECKS PASSED
python scripts\phase3_demo.py --rehearse   # prepares the runs, rehearses the live step once
```

`phase3_demo.py` prepares the run list and checks every outcome:

- A **correct run** (`golden-3`, the hero's question with nothing injected).
- **One run per other failure type** (hallucinated tool argument, schema
  mismatch, context truncation). Each is created, replayed with the
  reference corrector, classified and explained.
- The **two-fault run**, if your database has that case.
- Last, the **hero run** (stale retrieval). It is deliberately *not*
  replayed, so it sits at the top of the list for the live step.

Every prepared run is checked against its ground truth (verdict, root cause,
failure type); any mismatch makes it exit 1. The audience will watch the
dashboard do its own replay of the hero run.

- **Optional, once:** to include the two-fault case, run
  `python scripts\phase2_validation.py --db --include-multi` with your venv.
  It is not one of the 9 seed cases; see `causal_engine/cases.py`.
- **Repeating the demo:** run `python scripts\phase3_demo.py --hero-only` to
  get a fresh, un-replayed hero run.

Open http://localhost:8080 in a full-width window, at 100 % zoom.

## 2. Script

```powershell
python scripts\phase3_demo.py --open --pause     # same preparation, then the walk-through step by step
```

The script prints the hero run's URL and then, per step, what to do and
what to say. The table below is the same content.

| Step | Do | Say |
|---|---|---|
| 1 Run list | Open http://localhost:8080. Point at the *Wrong answer* / *Correct answer* pills and the test-case column. Click **Outcome: Wrong**, then **All**. | "Every run of the agent pipeline is recorded: each agent's input, output and timing. Some answers are right, some are wrong, and nothing in the logs says why." |
| 2 A failed run | Click the top row (the newest stale-retrieval run). The agents are laid out left to right, all gray: *not replayed*. | "A customer asks whether headphones bought 20 days ago can be returned. The answer says yes; the right answer is no. One agent was secretly corrupted, and the system isn't told which." |
| 3 Replay with fix | Leave **Reference corrector** selected and click **Replay with fix**. | "CausalTrace now corrects each agent in turn, re-runs everything downstream in a sandbox and checks whether the final answer becomes right." |
| 4 Coloured DAG | The retriever turns dark red at **100 %** with the **ROOT CAUSE** ring; the rest stay gray at 0 %. *Stale retrieval* sits under it. Open **Show as table**. | "Only fixing the retriever turns the answer right, so it carries all of the blame. The classifier then names the kind of failure: stale retrieval." |
| 5 Explanation | Point at *Final answer* vs *After correcting the retriever*. Click **Use template (no LLM)** (or **Generate explanation** with `GEMINI_API_KEY`), then open **Evidence**. | "The explanation is generated only from the replay results, and every sentence cites the facts it uses. Nothing here is guessed from the logs." |
| 6 Drill in | Click **See why the retriever failed →** (Screen 3, CT-4.1): *Wrong document retrieved* with its evidence, actual vs corrected output side by side. Click **Trace downstream effect**, then **Suggest a fix**. Back. | "From the verdict you go straight to the evidence: the electronics policy matches the query better, yet the 30-day one was returned. Here the corrected document flips the critic's decision and the final answer." |
| 7 *(optional)* Two faults | Open the multi-fault run: two rings, *Joint cause: retriever + critic*, the critic's type marked *(uncertain)*. | "When two faults mask each other, fixing either alone isn't enough. CausalTrace finds the smallest set that is." |
| 8 *(optional)* Correct run | Open the `golden-3` run: green *The final answer was correct*, no blame. | "And it doesn't invent a culprit when nothing is wrong: no false positives on correct runs." |
| Close | Back to the run list. | "Logs tell you what happened. CausalTrace proves which agent caused the failure, names the kind of failure and explains it, from one click in the dashboard." |

### Optional extras

- **LLM explanation** (needs `GEMINI_API_KEY` in `.env`, then
  `docker compose up -d`): click **Generate explanation** instead of the
  template. It usually takes seconds, but an overloaded model is retried with
  backoff and can take a few minutes (we have seen ~2.5 min). If it gives up,
  the card shows the 503 and its hint; fall back to the template, which uses the same facts and
  passes the same checks.
- **LLM corrector** (the research method): choose *LLM corrector* before
  **Replay with fix**. It takes about a minute, so it is better from a
  recording. Blame can occasionally leak to the critic or executor (Methods
  doc §8.2).
- **Other failure types:** open the prepared runs from the list. The tool
  caller is red for the hallucinated argument (order #1099 instead of
  #1042) and for the schema mismatch (`"49.99 dollars"`); the critic is red
  for context truncation.

## 3. Recorded run

From CI (job *Stack — docker compose smoke test*, step *Phase 3 milestone
demo*). That is a fresh GitHub runner: clean checkout, no `.env`, the real
containers. Run ids differ per run.

```text
Checking the stack at http://localhost:8080 ...

Preparing the run list (create -> replay -> classify -> explain):
  ok    golden-3                           not_failed  -                  -
  ok    injected-hallucinated-tool-arg-1   root_cause  tool_caller        hallucinated_tool_arg
  ok    injected-schema-mismatch-1         root_cause  tool_caller        schema_mismatch
  ok    injected-context-truncation-1      root_cause  critic             context_truncation
  SKIP  injected-multi-fault-1             not in this database (once: python scripts/phase2_validation.py --db --include-multi)
  ok    injected-stale-retrieval-1         root_cause  retriever          stale_retrieval   (rehearsal of the live step, 0.1s)
  ok    injected-stale-retrieval-1         not replayed (for the live step)

Hero run (replay it live): http://localhost:8080/runs/24ad90e8-49fd-439d-aad1-e64a052d615b
```

With the multi-fault case seeded, it adds
`ok    injected-multi-fault-1   joint_cause   retriever + critic   stale_retrieval`.
`tests/test_phase3_demo.py` checks exactly that, running the real pipeline,
blame scoring and classifier behind a fake HTTP stack.

**The screenshots above** come from the dashboard's browser check. That
check runs on the same pipeline output, served by a mock API: run ids are
placeholders, timings show *< 1 ms*. The same flow, clicked through in
headless Chromium, checks:

- **Before the replay:** 5 gray nodes and *Not replayed yet*.
- **After Replay with fix:** *Root cause: retriever*, the final answer vs
  the answer after correcting the retriever, and *Stale retrieval · 100 %*.
- **Use template:** the explanation, with the Evidence list (4 sentences,
  18 cited facts).
- **View retriever inputs:** goes to `/runs/:id/agents/retriever`.
- **Console:** 0 errors.

## 4. Phase 3 acceptance checklist

| Goal (from the project description) | Where it is now | Evidence |
|---|---|---|
| Blame score for every agent | Coloured flow bar + table, per replay batch | Phase 2 (4/4 top-1, 0/5 false positives); dashboard §5 |
| Failure classification | Gradient-boosting classifier tags every blamed node, with a confidence; < 80 % is shown as *uncertain* | Failure Classifier doc §6 (in distribution 1.000 macro-F1; stress tests §6.2+) |
| Root cause explained in plain English, grounded in replay results | LLM or template generator; 9 guardrail checks; every sentence cites its facts; shown with its evidence | Explanation Generator doc §3–4 |
| Interactive dashboard: inspect traces, replay, analyse | Screen 1 run list (filter, sort, page), Screen 2 trace detail, Replay with fix, Generate explanation | Dashboard doc §4–5 |
| One-command setup | `docker compose up`, verified on a clean machine on every PR | Docker Guide §9.3 |
| This demo | Prepared + rehearsed on the real stack on every PR | §3 above |

## 5. Known limits to state out loud

- **Toy pipeline, synthetic faults.** The 5-agent customer-support
  pipeline and its injected faults are designed for ground truth. That is
  what makes "correct" measurable, but it is not a production system yet.
- **The reference corrector is an oracle:** it knows the right output. It
  validates the method. The realistic setting is the LLM corrector (Phase 2
  validation, Methods doc), and Phase 4 evaluates it at scale.
- **The classifier's in-distribution score is perfect by construction:**
  each fault mechanism has a crisp signature. The leave-one-out stress tests
  (Classifier doc §6.2) show where it degrades, which is why low-confidence
  tags are shown as *uncertain*.
- **The explanation guardrails** catch invented numbers, agents, failure
  types, causal claims and data. They cannot catch an invented *mechanism*
  phrased in general words. The human evaluation (CT-3.2.4) that measures
  this is still open; it is planned before Phase 3 closes.
- **Screen 3 is a stub** (recorded input/output only). The side-by-side
  corrected output and diff are `CT-4.1`.
- **The two-fault case** is not seeded by default (§1).

## 6. If something goes wrong

| Symptom | Fix |
|---|---|
| `phase3_demo.py`: `not ready after 60s` | `docker compose ps`; `docker compose up -d --build --wait`; `docker compose logs api` |
| Dashboard or script: **401** / *Invalid API key* | `DASHBOARD_API_KEY` in `.env` must be the part after the colon in `API_KEYS`, then `docker compose up -d dashboard` (Docker Guide §10) |
| `ERROR POST /runs ... unknown test_case_name` for a seed case | The API started with `AUTO_INIT_SCHEMA=0`: set it back to 1 (or remove it) and `docker compose up -d api` |
| A prepared run prints `FAIL` | The causal engine or classifier changed behaviour: don't demo, run `pytest -q` and `python scripts\phase2_validation.py` |
| The hero run is already red | It was replayed (e.g. a rehearsal in the browser): `python scripts\phase3_demo.py --hero-only` and use the new top row |
| **Generate explanation** shows a 503 | No `GEMINI_API_KEY`, or the model is overloaded: use **Use template (no LLM)** |
| Dashboard looks outdated after pulling | `docker compose up -d --build dashboard`, reload |
| Port 8080 / 8000 / 5432 taken | Set `DASHBOARD_PORT` / `API_PORT` / `POSTGRES_PORT` in `.env`; with another port, pass `--dashboard-url` to the scripts |
