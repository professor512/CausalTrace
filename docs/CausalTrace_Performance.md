# CausalTrace — Performance with 10+ node DAGs (CT-4.5.2)

**Question:** does CausalTrace hold up when a run has 10 or more agents?
**Short answer:** the generic parts do: layout, the dashboard flow bar, trace
validation, and blame aggregation. The replay engine doesn't. It re-executes
*our* five pipeline agents by role, so a 10+ agent trace can't be replayed
today. Such a trace is now refused up front with the reason (§3); it no longer
fails halfway through. Supporting arbitrary agent graphs is a design change
(§4), not a performance fix.

Measured in a headless Chromium (Playwright) and on CPython 3.11, on the dev
container. The numbers are for scale, not for a benchmark.

## 1. Dashboard: layout and the flow bar (Screen 2)

`layoutDag` (pure) and `FlowBar` (React + d3), rendered in a 1100 px card.
These are medians of 5 renders after a warm-up, including React's commit.

| DAG | nodes | render (ms) | drawn scale | card scrolls |
|---|---:|---:|---:|---|
| chain (today's runs) | 5 | 0.8 | 1.00 | no |
| chain | 10 | 1.0 | 0.75 | yes |
| chain | 20 | 0.8 | 0.75 | yes |
| chain | 50 | 1.6 | 0.75 | yes |
| fan-out/fan-in, 3 wide | 12 | 0.6 | 0.95 | no |
| fan-out/fan-in, 4 wide | 60 | 1.9 | 0.75 | yes |
| fan-out/fan-in, 5 wide | 200 | 9.7 | 0.75 | yes |

Render time isn't a concern at any size we'd see. Two problems turned up, and
both are fixed:

- **Long DAGs were drawn too small to read.** The SVG scaled to the card's
  width, so a 20-agent chain was drawn at about 30% (unreadable labels).
  Now it never goes below 75% (`MIN_RENDER_SCALE`), and the card scrolls
  sideways past that. Today's 5-agent runs are unchanged.
- **"0%" on a red-tinted box.** With many agents, small non-zero blame shares
  rounded to "0%" while the box took the first blame color. They now read
  "<1%" (`formatPercent`), so the text and the color agree.

Also: `layoutDag`'s queue is now linear (an index pointer instead of
`Array.shift`). It was O(n²), harmless at 200 nodes, but free to fix.

Tests: `dagLayout.test.js` covers chains of 10/25/50/200 and fan DAGs up to
321 nodes. It checks no overlaps, that every edge points right, that boxes
stay inside the canvas, and a < 50 ms budget. The minimum-scale rule is
tested too.

## 2. Backend: validation, scoring, storage

| Step | Today (5 agents) | Grows with n agents |
|---|---|---|
| `validate_trace` | < 1 ms | linear |
| `score_trace`, reference corrector (all single-agent replays + joint repair) | 15.5 ms median, 23.9 ms max over the 9 built-in cases | ~n²/2 agent re-executions per trial (each replay re-runs everything downstream of the corrected agent) + up to n joint steps |
| `score_trace`, LLM corrector | dominated by the provider: n correction calls (+ retries), paced at `LLM_RPM` | linear in calls; one replay of 5 agents at 15 RPM ≈ 20–40 s |
| Blame report size (JSON) | 5.4 KB median, 6.5 KB max | linear in n (one entry per node + replayed outputs) |

The API stores traces and reports as JSONB rows; at these sizes storage and
the `/runs` list are not a bottleneck. A regression guard keeps a whole-trace
reference scoring under 1 s (`tests/test_error_handling.py`).

**Time budgets (CT-4.5.4) matter more than CPU here.** With the LLM
corrector, replay time grows with n × (provider latency + pacing). The API
stops at `REPLAY_DEADLINE_S` (540 s, under nginx's 660 s proxy timeout) and
returns 504 with nothing saved. At 15 RPM that budget fits about 130 calls,
so roughly a 20-agent trace with one trial.

## 3. Where 10+ agents stop working: the replay engine

`causal_engine/replay.py` re-executes the pipeline from the corrected agent
onwards. It does this by role: `AGENT_SEQUENCE` = planner → retriever →
tool_caller → critic → executor, and each role has its own input builder
that knows which upstream outputs it reads. A trace whose agents aren't
those five roles (or repeats one) can't be replayed. That's because the
engine has no code to re-run an arbitrary agent, not because it's slow.

What happens now: `validate_trace` rejects such a trace before any replay.
For example, "node 5 has unknown agent_role 'agent_5'". The API returns a
422 with that reason (tested with a 12-node trace).

## 4. Options for real 10+ agent support (decision needed)

1. **Generic replay contract.** Each agent registers a `run(input)` callable
   plus a declared mapping from upstream outputs to its input (derivable
   from the DAG's edges). The engine then replays in topological order and
   needs no per-role code. This is the real fix. It touches replay.py, the
   instrumentation (record the input mapping) and the correctors. Rough
   size: 1–2 weeks with tests.
2. **Recorded-output replay for a subgraph.** Replay only the agents that
   have a registered runner, and treat the rest as fixed (recorded outputs).
   It's cheaper, but blame for un-replayable agents would be "untested".
3. **Stay at 5 agents for the course project.** Document the limit, as here.
   The evaluation (eval-v1) and the demo only use the 5-agent pipeline.

Option 3 is the current state. Option 1 is what a production version needs.
