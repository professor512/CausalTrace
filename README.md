# CausalTrace

**A root-cause debugger for multi-agent AI systems using counterfactual replay.**

> "Datadog, but for figuring out why your AI agents fail."

CausalTrace instruments multi-agent LLM pipelines, replays failed runs with
counterfactual interventions on individual agent outputs, and uses the
resulting causal evidence to pinpoint *which agent* caused a failure, *why*,
and *how* the bad output propagated downstream — with a plain-language,
causally-grounded explanation instead of a wall of raw logs.

## Status

🚧 Early development (Phase 0 — Setup & Planning). See
[`docs/CausalTrace_Project_Schedule.md`](./docs/CausalTrace_Project_Schedule.md) for the
full task-level roadmap and progress tracker.

## Why

Debugging multi-agent AI pipelines today usually means manually reading
through raw logs across every agent hop, guessing at which step introduced
the failure. CausalTrace instead runs controlled counterfactual replays —
substituting a "corrected" output at one node at a time and re-running
everything downstream — to get direct causal evidence of blame, rather than
just correlation from log inspection.

## Architecture

CausalTrace is built as five layers:

| Layer | Responsibility |
|---|---|
| **Instrumentation** | Wraps agent calls, captures input/output/tool calls/latency, builds the run's DAG |
| **Causal Engine** | Counterfactual replay + per-node blame scoring, with a sandboxed mode that guarantees no real side effects during replay |
| **Failure Classifier** | Tags each flagged node with a failure type (hallucinated tool arg, schema mismatch, stale retrieval, context truncation, etc.) |
| **Explanation Generator** | Produces a plain-language root-cause explanation, grounded strictly in the causal test results (no raw-log hallucination) |
| **Dashboard** | Trace list → colored DAG / flow bar with root-cause card → per-agent drill-down panel |

## Tech Stack

- **Backend:** Python, FastAPI, SQLAlchemy, NetworkX (DAG modeling)
- **Storage:** PostgreSQL
- **Frontend:** React, D3.js
- **Deployment:** Docker / docker-compose

## Getting Started

> Setup instructions will be added once the environment scaffold (`CT-0.2.4`–`CT-0.2.6`) is in place.

```bash
# Clone the repo
git clone <repo-url>
cd causaltrace

# (Coming soon) docker-compose up
```

## Repository Structure

```
agents/            # Toy multi-agent pipeline (planner, retriever, tool-caller, critic, executor)
instrumentation/    # Agent-call wrapping, DAG construction
causal_engine/      # Counterfactual replay + blame scoring
classifier/          # Failure-type classifier
explain/            # Explanation generator
api/                # FastAPI application
dashboard/          # React frontend
tests/
docs/
data/
```

## Project Docs

- [Project Schedule & Progress Tracker](./docs/CausalTrace_Project_Schedule.md) — single source of truth for scope, task IDs, and status
- Architecture doc — coming in `CT-0.4.2` (`docs/architecture.md`)
- Literature review & differentiation table — coming in `CT-0.3.9` (`docs/literature-review.md`)

## Contributing

See [CONTRIBUTING.md](./CONTRIBUTING.md) for branch strategy, PR workflow, and commit conventions.

## Team

4-person team, BE/AI&DS track. Roles TBD per `CT-0.1.1`.

## License

MIT — see [LICENSE](./LICENSE).