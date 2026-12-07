# CausalTrace — Phase 4 Milestone Demo

**Task:** `CT-4.6.2`

**What it proves:** the dashboard now goes all the way from "this answer is
wrong" to "this agent caused it, here is why, and here is where to fix it",
across all three screens. And we can say how often it's right, with
held-out evaluation numbers. Phase 3 made the cause visible; Phase 4 adds the
drill-down (Screen 3), the evaluation and the refinements it led to.

**Duration:** about 7 minutes live (5 for the flow, 2 for the numbers).

**Needs:** Docker (`docker compose up`) and a browser. No API key to type,
no venv, no LLM key.

---

## 1. Pre-flight (2 min, before the audience arrives)

```powershell
docker compose up -d --build --wait         # postgres, api, dashboard all healthy
python scripts\smoke_stack.py               # ALL 8 CHECKS PASSED
python scripts\phase4_demo.py --rehearse    # prepares the runs, rehearses the live step + Screen 3
```

`phase4_demo.py` prepares the same run list as the Phase 3 demo:
- a correct run;
- one replayed and explained run per other failure type;
- the two-fault run, if your database has it;
- last, the un-replayed **hero run** (stale retrieval), for the live step.

Every prepared run is checked against its ground truth. `--rehearse` also
runs the live step once on a spare hero run through the API. It then checks
Screen 3 for the retriever: blamed, with a mechanism, a downstream effect
and a suggested fix. Any mismatch exits 1. CI runs exactly this on every PR
(Stack job).

- **Repeating the demo:** `python scripts\phase3_demo.py --hero-only` gives a
  fresh, un-replayed hero run (same case).
- **Numbers only** (no stack needed): `python scripts\phase4_demo.py --numbers`.

Open http://localhost:8080 full width at 100 % zoom. Have
[the evaluation report](CausalTrace_Phase4_Evaluation_Report.md) open in a
second tab at Table 1.

## 2. Script

```powershell
python scripts\phase4_demo.py --open --pause     # preparation, numbers card, then step by step
```

| # | Screen | Do | Say |
|---|---|---|---|
| 1 | Run list | Point at the wrong-answer pills; filter Outcome: Wrong, then All. | Five agents answer support questions and every step is recorded. Some answers are wrong, but the logs look fine. Which agent caused it? |
| 2 | Run detail, before | Open the newest stale-retrieval run. All agents are gray. | Headphones bought 20 days ago: the bot says returnable, but electronics have 14 days. CausalTrace isn't told which agent is broken. |
| 3 | Run detail | Corrector: Reference → **Replay with fix**. | Correct each agent in turn, re-run everything after it in a sandbox, check the answer. Evidence, not a guess. |
| 4 | Run detail, after | Retriever red, 100 %, ROOT CAUSE, *Stale retrieval*. **Use template (no LLM)** → Evidence. | Only fixing the retriever fixes the answer. The classifier names the failure; the explanation cites replay facts only. |
| 5 | Drill-down | **See why the retriever failed →**: *Wrong document retrieved*, document ranking, actual vs corrected; **Trace downstream effect**; **Suggest a fix**. | The right policy scored higher but the wrong one came back. Swap it in and watch the critic and the final answer flip. Here's where to fix it. |
| 6 | Numbers card | Show the card the script printed (or Report Table 1). | On 670 held-out runs: 100 % of failures found with a correct correction, 0 false alarms, against 52.5 % for reading the logs. Without being told the fault: 92 %, plus the real bug the oracle can't see. |
| 7 | Numbers card | Report §4.3, Table 5. | Every miss had one cause: data the agent read but the trace didn't record. Giving the corrector that read fixed all 11, broke none. |
| 8 | *(optional)* | Two-fault run: two rings, joint cause. | When faults mask each other, it finds the smallest set to fix. |
| 9 | *(optional)* | The correct run: no blame. | No culprit is invented when nothing is wrong. |
| — | Close | Back to the run list. | Observability shows what happened. CausalTrace proves which agent caused it, explains it, shows where to fix it, and we've measured how well it does. |

## 3. Numbers to cite

The script reads them from the generated `docs/results/eval_v1_metrics.md`
on every run, so the talk can't drift from the results. If a row is
missing, it says so and exits 1. As of this commit:

| Claim | Number |
|---|---|
| Root cause found, correct correction (oracle), held-out test failures | **100 %** (469/469) |
| Agent blamed on a correct run | **0 %** (0/201) |
| Joint causes found as joint | 87.1 % (27/31) |
| Best log-reading baseline | 52.5 % (246/469); CausalTrace right on 223 it misses, never the reverse (p = 1.5 × 10⁻⁶⁷) |
| Without knowing the fault (LLM corrector, sampled failures) | **92.1 %** (35/38) |
| Real pipeline bug, no injected fault | **5/5** (oracle: 0/5) |
| Recorded Gemini-agent failures, LLM corrector v1 | 73.3 % (22/30) |
| Corrector prompt v2 | 11 misses fixed, 0 broken (p = 0.00098); est. 73/73 on the sample |
| Failure type of the blamed agent (classifier v2) | **100 %** (496/496) |

**Say it carefully.**
- **"100 %" is with the oracle corrector,** which knows the fault by
  construction. It validates the scoring, not the method's real-world
  accuracy. The method's numbers are the LLM-corrector rows (Report §2, §5).
- **"73/73" is an estimate** (Report §4.3).

## 4. Phase 4 acceptance checklist

- [x] Drill-down (Screen 3): input, actual vs corrected output, mechanism, downstream effect, suggested fix (CT-4.1)
- [x] Held-out evaluation dataset, built independently of CausalTrace (CT-4.2)
- [x] Attribution, classifier, cost and baselines measured with intervals (CT-4.3.1, 4.3.2, 4.3.4, 4.3.5)
- [x] Refinements driven by the evaluation and re-measured (CT-4.4.1, 4.4.2)
- [x] QA & hardening: error handling, security, large DAGs (CT-4.5.2–4.5.4)
- [x] Internal evaluation report = Results skeleton (CT-4.6.1)
- [ ] Explanation human eval (CT-4.3.3 → 4.4.3): team scoring pending
- [ ] Bug bash (CT-4.5.1): team, scheduled

## 5. Known limits to state out loud

- **One toy domain**, self-built faults. The organic bug and the recorded
  Gemini-agent traces are the external-validity checks, and they're small.
- **Five fixed agent roles.** The replay engine doesn't take arbitrary agent
  graphs yet (Performance doc §3–4).
- **Agents that never ran** can't be corrected, so a latent fault behind a
  misroute is missed (finding F1).
- **The LLM corrector's prompt was refined on its own sample.** A fresh
  sample is planned for Phase 5.

## 6. If something goes wrong

| Symptom | Fix |
|---|---|
| Script exits 2 / "not ready" | `docker compose ps`; `docker compose up -d --wait`; check `docker compose logs api` |
| A prepared run FAILs | Don't demo it. Run `python scripts\phase2_validation.py --db` to see which case broke; fall back to the recorded screenshots in the Phase 3 demo doc |
| Hero already replayed | `python scripts\phase3_demo.py --hero-only` → use the new URL |
| Numbers card shows "(not in the metrics file)" | Regenerate: `python scripts\run_evaluation.py`; cite from the Evaluation Report instead |
| LLM button returns 503/504 | Expected without a working key or past the budget; nothing was saved. Use the reference corrector / template (Error Handling doc) |
