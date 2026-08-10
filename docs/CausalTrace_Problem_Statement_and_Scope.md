# CausalTrace — Problem Statement & Scope Doc

**Task:** `CT-0.4.1`
**Status:** Draft for team review → finalize before `CT-0.4.2` (architecture doc)
**Owner:** _Karan Salunkhe_
**Last updated:** _fill in on merge_

---

## 1. Problem Statement

When a multi-agent LLM pipeline (planner → retriever → tool-caller → critic →
executor) produces a wrong or harmful output, there is currently no reliable way
to identify which agent or step caused it. Existing observability tools
(LangSmith, Langfuse, Arize Phoenix, Helicone) log *what* happened at each
step — inputs, outputs, latency, token usage — but cannot determine *why* a
pipeline failed. They show a timeline, not a cause. Engineers are left
manually reading logs and guessing which upstream step is actually
responsible when a downstream failure appears.

This gap matters because agentic AI systems are being deployed in production
rapidly, and pipeline failures — hallucinated tool arguments, schema
mismatches, stale retrieval, unchecked errors propagating downstream — are a
top operational pain point with almost no dedicated tooling. It is both an
open research gap (no IEEE journal paper currently addresses counterfactual
causal attribution for multi-agent LLM failures specifically) and a real,
urgent commercial need.

**CausalTrace's answer:** treat every agent-to-agent handoff as a node in a
dynamic causal graph. When a failure occurs, re-run the downstream pipeline
while substituting a "corrected" version of one agent's output at a time, and
measure whether the final outcome becomes correct. This produces a quantified
**blame score** per agent step, grounded in an actual re-executed test rather
than a plausible-sounding guess — plus a classifier that tags *what kind* of
failure occurred, and a constrained explanation generator that turns the
causal-test results into a plain-language root-cause explanation.

---

## 2. Guiding Scope Principles

These principles resolve most "is X in scope?" questions without re-litigating
each one individually:

1. **Depth over breadth for v1.** One toy pipeline, exercised thoroughly
   (golden cases + 4 injected-failure scenarios + full replay/blame/classify/
   explain loop), beats partial support across many pipeline shapes.
2. **Prove the causal mechanism first, generalize later.** The core research
   and product bet is the counterfactual replay + blame scoring loop working
   correctly and safely. Everything else (classifier sophistication, UI
   polish, framework integrations) is secondary until that's validated.
3. **Safety is not optional and not deferred.** Side-effect-safe replay
   (`CT-2.2.*`) ships with the causal engine, not after it — a replay that
   could re-send a real email or re-charge a real payment is disqualifying,
   not a "later" refinement.
4. **Explanations must be grounded, never invented.** The explanation
   generator only describes what the causal test actually showed. This
   constraint is v1-scope, not a stretch goal, because an unconstrained
   explainer undermines the whole "proof, not guess" premise of the project.
5. **Real-world pipeline integration is explicitly out of scope for v1.** The
   toy pipeline is a controlled proxy for realistic multi-agent behavior, not
   a production integration target. LangChain/CrewAI/AutoGen plugin support
   is future scope (see §4).

---

## 3. In Scope for v1

### 3.1 Toy multi-agent pipeline
- Five fixed agent roles: `planner`, `retriever`, `tool-caller`, `critic`,
  `executor`, wired sequentially and runnable end-to-end.
- A small, fixed corpus for the retriever (not live/external search).
- 1–2 mock tools with structured arguments for the tool-caller (no real
  external side effects).
- 3–5 golden (known-correct) test cases.
- Four deliberately injected failure scenarios: hallucinated tool argument,
  schema mismatch, stale retrieval, context truncation.

### 3.2 Instrumentation & trace storage
- Instrumentation wrapper capturing input, output, tool calls, token usage,
  timestamp, and latency per agent call.
- DAG construction (NetworkX) with stable node IDs and parent/child links.
- Postgres-backed trace persistence (`runs`, `nodes`, `edges`) with
  save/reload round-tripping.

### 3.3 Causal / counterfactual replay engine
- Single-node intervention: generate a corrected substitute output for one
  node, constrained to that node's expected schema.
- Downstream re-execution using the substituted output.
- Outcome comparison against a defined per-case correctness check.
- Full blame-scoring loop: try every node, score each by outcome-improvement.
- **Sandboxed/mocked execution mode is mandatory** — replay must never
  trigger a real-world side effect from any tool call.

### 3.4 Failure classifier
- Fixed taxonomy: hallucinated tool argument, schema mismatch, stale
  retrieval, context truncation, + "other".
- Baseline model only (gradient boosting / LightGBM) trained on synthetic
  labeled runs expanded from the four seed scenarios.
- GNN variant is optional/stretch (`CT-3.1.6`), not required for v1 completion.

### 3.5 Explanation generator
- Small-LLM-generated, plain-language root-cause explanation.
- Input is strictly the causal-test output (blame scores, before/after
  outcome, failure type) — never raw logs.
- Guardrails + a human-eval pass to catch unsupported claims are in scope,
  not deferred hardening.

### 3.6 Dashboard (3 screens)
- **Screen 1 — Trace list:** table of runs with status/timestamp/duration,
  basic filter/sort.
- **Screen 2 — Trace detail / flow bar:** left-to-right DAG colored by blame
  score, root-cause explanation card, "View inputs" and "Replay with fix"
  actions.
- **Screen 3 — Agent drill-down:** flagged agent's input, actual vs.
  corrected output side-by-side, supporting metadata, "why the wrong output
  was picked" card, "trace downstream effect" and "suggest a fix" actions.

### 3.7 API & packaging
- FastAPI endpoints: health check, `POST /runs`, `GET /runs`,
  `GET /runs/{id}`, `POST /runs/{id}/replay`, `POST /runs/{id}/explain`.
- Minimal API auth (token/key) — not production-grade auth, but present.
- `docker-compose up` bring-up covering postgres + api + frontend with zero
  manual steps.

### 3.8 Evaluation
- Blame-attribution accuracy against ground truth on the injected-failure
  scenarios, expanded to 50–100+ labeled runs (self-built and/or adapted from
  a public benchmark such as AgentBench/WebArena).
- Failure classifier precision/recall per class on a held-out split.
- Explanation quality via blind human eval rubric.
- Comparison against a naive baseline ("blame the last node" / "blame lowest
  critic score") to demonstrate the causal method adds value.
- Runtime/cost benchmarking for full-trace blame scoring.

### 3.9 Paper & documentation
- IEEE Access / IEEE Transactions submission (per `CT-5.1.1`), differentiated
  explicitly from *Causal Agent Replay* (arXiv, 2026) and the other prior-art
  items catalogued in `CT-0.3.*`.
- README, architecture doc, and API docs sufficient for a fresh-machine
  reviewer to reproduce the eval results.

---

## 4. Explicitly Deferred (Out of Scope for v1)

Deferring these isn't a judgment that they're unimportant — it's a decision
to prove the core causal mechanism cleanly before expanding surface area.
Each has a note on when/whether it's likely to return.

| Item | Why deferred | Likely future path |
|---|---|---|
| **Fleet-wide pattern detection** ("this failure mode occurred in 40% of production traces this week") | Requires a corpus of many traces over time and cross-trace analytics; v1 is single-trace diagnosis | Natural v2 feature; noted in `CT-5.3.3` future-scope narrative |
| **LangChain / CrewAI / AutoGen plugin integration** | Real-framework integration multiplies the instrumentation surface before the causal engine itself is validated | Post-v1, once blame scoring is proven on the toy pipeline; also the path to the "Datadog for agent failures" pitch |
| **Production-grade multi-tenant auth/security** | v1 auth is a token check, not RBAC/SSO/tenant isolation | Only relevant once there's a real deployment target beyond the demo instance |
| **Arbitrary/dynamic pipeline topologies** (branching, parallel agents, loops) | Toy pipeline is a fixed 5-node sequential DAG; supporting arbitrary graphs is a real engineering expansion of the causal engine | Candidate v2 work once sequential-case blame scoring is validated |
| **GNN-based failure classifier as the primary model** | Gradient boosting baseline is sufficient to validate the classifier concept; a GNN is a comparison, not a dependency | Stays optional/stretch (`CT-3.1.6`) through v1; could become primary if it clearly outperforms |
| **Live/external retrieval and real third-party tool calls** | Real side effects during development risk violating the side-effect-safety guarantee before it's fully proven | Only after the sandboxed replay mode (`CT-2.2.*`) is validated and hardened |
| **Multi-node / combinatorial intervention** (testing combinations of corrected nodes together) | v1 blame scoring is one-node-at-a-time; multi-node interventions are a harder causal-inference problem (interaction effects) | Noted as an edge case to *handle gracefully* (`CT-2.3.5`) but not to *solve generally* in v1 |
| **SaaS/multi-user deployment, billing, onboarding flows** | Startup-pitch track (`CT-5.3.*`) is materials only, not a shipped product | Only if the team pursues the startup angle post-project |
| **Formal patent filing** | Patent landscape check (`CT-0.3.10`) is in scope; filing is not | Decision point after the differentiation write-up, likely post-v1 |

---

## 5. Explicit Non-Goals (won't revisit, not just "later")

- CausalTrace does not attempt to *prevent* failures (no runtime guardrails
  or interception during live production traffic) — it diagnoses failures
  after the fact.
- CausalTrace does not train or fine-tune foundation models; all LLM usage is
  inference-only (corrected-output generation, explanation generation).
- CausalTrace does not replace existing observability tools (LangSmith,
  Langfuse, etc.) — it's a complementary root-cause layer on top of trace
  data, not a logging/tracing replacement.

---

## 6. Open Questions to Resolve Before `CT-0.4.2`

- Exact correctness-check definition per golden/failure test case (needed
  before blame scoring can be implemented) — feeds `CT-2.1.4`.
- Final choice of LLM provider(s) for corrected-output and explanation
  generation (`CT-0.2.8`) — affects cost estimate in §3.8.
- Whether the public-benchmark or self-built path (or both) is used for
  evaluation (`CT-4.2.1`) — affects Phase 4 timeline risk.

---

## 7. Sign-off

- [ ] Reviewed by all 4 team members
- [ ] Reviewed against Section A of the project brief for consistency
- [ ] Status in `CausalTrace_Project_Schedule.md` updated: `CT-0.4.1` → `[x]`, `Status: Done`
