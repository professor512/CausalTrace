# CausalTrace — System Architecture Doc

**Task:** `CT-0.4.2`
**Status:** Draft for team review → finalize before Phase 1 kickoff
**Depends on:** `CT-0.4.1` (Problem Statement & Scope, finalized)
**Feeds:** `CT-0.4.3` (trace/DAG data model), all of Phase 1–3 implementation, and later `CT-5.1.5` (paper Method section) and `CT-5.4.3` (final architecture doc)

---

## 1. Purpose of This Doc

This is the single architecture reference for how CausalTrace's five layers fit together, what each layer owns, and how data flows between them. It's written to be concrete enough that Phase 1 implementation can start directly from it, and stable enough to become the skeleton of the paper's Method section later. Scope boundaries here should match `CausalTrace_Problem_Statement_and_Scope.md` exactly — if something here contradicts that doc, the scope doc wins and this doc should be corrected.

---

## 2. System Overview

CausalTrace sits *downstream* of a running multi-agent pipeline. It does not intercept or guard live traffic (see Non-Goals in the scope doc) — it observes a completed run, then uses controlled re-execution to figure out why that run failed.

```
+---------------------------------------------------------------+
|                  Toy Multi-Agent Pipeline                     |
|   planner -> retriever -> tool-caller -> critic -> executor   |
+------------------------------+--------------------------------+
                                | wrapped calls
                                v
                    +-----------------------+
                    | 1. Instrumentation     |  captures I/O, tool calls,
                    |    Layer                |  tokens, timing -> builds DAG
                    +-----------+-------------+
                                v
                    +-----------------------+
                    |  Trace Storage          |  Postgres: runs/nodes/edges
                    |  (Postgres)             |
                    +-----------+-------------+
                                v
                    +-----------------------+
                    | 2. Causal Engine        |  counterfactual replay,
                    |  (Replay + Blame)       |  blame scoring per node
                    +-----------+-------------+
                                |
             +------------------+------------------+
             v                                     v
   +-----------------------+           +-----------------------+
   | 3. Failure Classifier   |           | 4. Explanation          |
   |  (per-node tagging)     |--results->|    Generator (LLM)      |
   +-----------+-------------+           +-----------+-------------+
               |                                     |
               +------------------+------------------+
                                  v
                       +-----------------------+
                       |  FastAPI Layer          |  exposes everything
                       |  (api/)                 |  above via REST
                       +-----------+-------------+
                                  v
                       +-----------------------+
                       | 5. Dashboard            |  3 screens: list,
                       |  (React + D3)           |  flow bar, drill-down
                       +-----------------------+
```

Data flows strictly left-to-right / top-to-bottom above — the causal engine never calls the dashboard, the classifier never calls the pipeline directly, etc. All cross-layer communication goes through Postgres (persisted state) or the FastAPI layer (request/response). This keeps layers independently testable, which matters for `CT-1.5.2`'s "team review" gate before Phase 2 starts.

---

## 3. Layer 1 — Instrumentation

**Owns:** turning raw agent calls into a persisted, structured trace.

**Responsibilities:**
- A decorator or context-manager wrapper (`CT-1.2.1`) applied to each of the 5 toy-pipeline agents, capturing per-call: input, output, tool calls, token usage, timestamp, latency (`CT-1.2.2`).
- Assigning stable node IDs and parent/child links as each call completes, incrementally building an in-memory DAG (`CT-1.2.3`).
- Handing the completed DAG to the persistence layer at the end of a run.

**Interfaces:**
- *Upstream:* the 5 toy-pipeline agent functions/classes (`agents/`).
- *Downstream:* `instrumentation/` emits a `Trace` object (in-memory NetworkX DAG) consumed by the storage layer.

**Design constraints:**
- Instrumentation must be non-invasive to agent logic — wrapping, not rewriting, so it could later attach to a real framework (LangChain/CrewAI/AutoGen) post-v1 without redesign, even though that integration itself is out of scope for v1.
- Every captured node must carry enough metadata for the causal engine to later generate a schema-constrained "corrected" substitute (i.e. capture the *expected output schema*, not just the actual output).

**Storage handoff:** Postgres schema `runs` / `nodes` / `edges` (`CT-1.3.1`), with SQLAlchemy models (`CT-1.3.2`) and a save/reload round trip (`CT-1.3.3`–`CT-1.3.5`) that must produce a structurally identical DAG.

---

## 4. Layer 2 — Causal Engine (Counterfactual Replay + Blame Scoring)

**Owns:** the core research contribution — determining *why* a trace failed, via controlled re-execution rather than pattern-matching on logs.

**Responsibilities:**
1. **Intervention** (`CT-2.1.1`–`CT-2.1.2`): given one node, generate a "corrected" substitute output via an LLM call constrained to that node's expected schema (never a free-form guess).
2. **Downstream re-execution** (`CT-2.1.3`): rerun every downstream agent using the substituted output in place of the original.
3. **Outcome comparison** (`CT-2.1.4`): apply a per-test-case correctness check to decide if the final output became correct after the intervention.
4. **Blame scoring** (`CT-2.3.*`): repeat steps 1–3 for every node in the trace, one at a time, and compute a normalized blame score per node (outcome-improvement attributable to fixing that node). *Implemented in CT-2.3 — see [`CausalTrace_Blame_Scoring.md`](CausalTrace_Blame_Scoring.md): `causal_engine/blame.py`, blame = normalized probability of sufficiency, with a joint fallback for masked multi-node faults.*
5. **Safety enforcement** (`CT-2.2.*`, high-risk item in the project): every tool call touched during replay runs in a sandboxed/mocked mode. This is architecturally non-negotiable — the replay engine must not have a code path that can invoke a real tool, not just a flag that's supposed to prevent it. Concretely: the tool-calling interface used during replay should be a *different, mock-only implementation*, not the production interface with a "safe mode" toggle, so a bug can't silently flip it off. *Implemented in CT-2.2 — see [`CausalTrace_Side_Effect_Safety.md`](CausalTrace_Side_Effect_Safety.md): `causal_engine/sandbox.py` (mock-only backend) plus an `@live_tool` runtime tripwire (`agents/tool_safety.py`).*

**Interfaces:**
- *Upstream:* reads a stored trace from Postgres by `run_id`.
- *Downstream:* writes replay results (per-node blame scores, corrected outputs) back to Postgres, linked to the original run (`CT-2.4.2`); exposed via `POST /runs/{id}/replay`.
- *Consumers:* Failure Classifier and Explanation Generator both read the causal engine's output — never the raw trace directly (see §5, §6).

**Design constraints:**
- One-node-at-a-time only for v1 (multi-node/combinatorial intervention is explicitly deferred — see scope doc §4). The engine should be written so this is a clean extension point later, not a rewrite.
- Must handle edge cases gracefully: no node fixes the outcome, multiple nodes each partially fix it, ties (`CT-2.3.5`).

---

## 5. Layer 3 — Failure Classifier

**Owns:** tagging *what kind* of failure occurred at a node, on top of the causal engine's *which* node.

**Responsibilities:**
- Fixed taxonomy: hallucinated tool argument, schema mismatch, stale retrieval, context truncation, + "other" (`CT-3.1.1`).
- Feature engineering from causal-engine output: blame score, output-diff features, node type (`CT-3.1.3`) — the classifier's inputs are derived from Layer 2's results, not raw trace data, to keep it decoupled from instrumentation-layer changes.
- Baseline model: gradient boosting / LightGBM (`CT-3.1.4`), trained on synthetic labeled runs expanded from the four seed scenarios (`CT-3.1.2`).
- GNN variant is an optional comparison (`CT-3.1.6`), not a v1 dependency.

**Interfaces:**
- *Upstream:* consumes causal-engine replay/blame output for a given run.
- *Downstream:* writes a predicted failure-type tag per node back into the run's stored results (`CT-3.1.7`); this tag becomes an input to the Explanation Generator.

---

## 6. Layer 4 — Explanation Generator

**Owns:** turning quantified causal-test results into a plain-language explanation a human can read — without inventing anything the causal test didn't establish.

**Responsibilities:**
- Prompt template that takes **only** causal-test outputs as input: blame scores, before/after outcome, failure type. Never raw logs, never the agent's own reasoning trace (`CT-3.2.1`). This is the architectural embodiment of scope-doc principle 4 ("explanations must be grounded, never invented").
- LLM call (small model, per `CT-0.2.8` provider decision) producing the explanation (`CT-3.2.2`).
- Guardrails (second-highest risk item): the explanation must reference only fields present in the causal-test result — enforced structurally (e.g. requiring the prompt/response to cite specific field names) rather than trusted to model behavior alone, plus a human-eval pass reading 10–15 explanations for unsupported claims (`CT-3.2.3`–`CT-3.2.4`).

**Interfaces:**
- *Upstream:* consumes Layer 2 (blame scores, before/after outcome) and Layer 3 (failure type) output for a run.
- *Downstream:* `POST /runs/{id}/explain` (`CT-3.2.5`); result is stored and surfaced on Dashboard Screen 2's "root cause" card.

---

## 7. API Layer (connective tissue, not one of the 5 conceptual layers but load-bearing)

FastAPI app (`api/`) is the only way the dashboard talks to everything above. Endpoints, per the scope doc:

| Endpoint | Purpose | Backing layer(s) |
|---|---|---|
| `GET /health` | liveness check | — |
| `POST /runs` | trigger a pipeline run (optional injected failure type), store trace | Instrumentation + Storage |
| `GET /runs` | list runs, status/timestamp/duration | Storage |
| `GET /runs/{id}` | full trace/DAG for one run | Storage |
| `POST /runs/{id}/replay` | run counterfactual replay, return blame scores | Causal Engine |
| `POST /runs/{id}/explain` | generate root-cause explanation | Classifier + Explanation Generator |

Minimal token/API-key auth applies to all endpoints from Phase 1 (`CT-1.4.6`) — not production-grade, but present from the start rather than bolted on later.

---

## 8. Layer 5 — Dashboard

**Owns:** the human-facing view into everything the other four layers produced. Three screens, per scope doc §3.6:

1. **Screen 1 — Trace list** (`CT-3.4.*`): table of runs (status/timestamp/duration), filter/sort, row click → Screen 2.
2. **Screen 2 — Trace detail / flow bar** (`CT-3.5.*`): left-to-right DAG (D3.js), nodes colored/labeled by blame score (red = high blame, gray = low), root-cause explanation card, "View inputs" (→ Screen 3) and "Replay with fix" (live `POST /runs/{id}/replay` call) actions.
3. **Screen 3 — Agent drill-down** (`CT-4.1.*`, Phase 4): flagged agent's exact input, actual-vs-corrected output side by side (red/danger vs. green/success), supporting metadata, "why the wrong output was picked" card, "trace downstream effect" and "suggest a fix" actions.

**Interfaces:** talks only to the FastAPI layer via an axios client (`CT-3.3.3`) — no direct DB or engine access. This keeps the dashboard swappable/testable independently and matches how `CT-3.6.1`'s docker-compose packaging expects to wire the three services (postgres, api, frontend) together.

---

## 9. Cross-Layer Design Principles

These come directly from the scope doc and should be treated as architectural constraints, not just intentions:

1. **Layers communicate through persisted state or the API, never directly.** No layer imports another layer's internals.
2. **Safety is structural, not a flag.** The sandboxed tool-call path (Layer 2) and the grounding constraint (Layer 4) must be enforced by what code path is reachable, not by a setting that could be left off by mistake.
3. **Everything downstream of the causal engine is derived, and traceable back to it.** Classifier tags and explanations should always be attributable to a specific replay result — this matters for both the human-eval pass and for the paper's Results section later.
4. **v1 topology is fixed (5-node sequential DAG).** Don't generalize the data model or engine to arbitrary graphs yet (see scope doc §4) — note extension points, don't build them.

---

## 10. Open Items Before This Doc Is Final

- [ ] Confirm this matches Section A (A.5–A.8) of the project brief — architecture layers should map 1:1 to what's listed there.
- [ ] `CT-0.4.3` (trace/DAG data model — nodes, edges, attributes) should be drafted next, informed by §3 and §5's node metadata requirements above.
- [ ] LLM provider decision (`CT-0.2.8`) affects both Layer 2 (corrected-output generation) and Layer 4 (explanation generation) — flag if different providers are used for each.
- [ ] Team review sign-off (mirrors `CT-0.4.1`'s sign-off section) before Phase 1 work starts.

---

## Sign-off

- [ ] Reviewed by all 4 team members
- [ ] Reviewed against Section A (A.5–A.8) of the project brief for consistency
- [ ] Status in `CausalTrace_Project_Schedule.md` updated: `CT-0.4.2` → `[x]`, `Status: Done`
