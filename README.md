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
## Python Environment Setup

We use a plain `venv` + pinned `requirements.txt` (not Poetry) — simplest
common denominator for a 4-person team, no extra tooling to install.

**Requirements:** Python 3.12 (pinned in `.python-version`)

#### macOS / Linux
```bash
./setup_env.sh
source venv/bin/activate
```
`setup_env.sh` creates the venv and installs everything in
`requirements-dev.txt` (which pulls in `requirements.txt` too).

#### Windows (PowerShell / VS Code)
Run these directly rather than `.\setup_env.ps1` — PowerShell's script
execution policy blocks downloaded `.ps1` files on a lot of machines
(including ones with org-managed policy), and this sidesteps that entirely:
```powershell
py -3.12 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
```
If `Activate.ps1` itself gets blocked with a "not digitally signed" error,
try (in order):
```powershell
Unblock-File -Path .\venv\Scripts\Activate.ps1
# or, one-time policy fix:
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned -Force
```
If your machine has a locked-down org policy that ignores the above, skip
activation and call the venv's binaries directly instead:
```powershell
py -3.12 -m venv venv
.\venv\Scripts\python.exe -m pip install --upgrade pip
.\venv\Scripts\pip.exe install -r requirements-dev.txt
```

In VS Code: `Ctrl+Shift+P` → **Python: Select Interpreter** → pick
`.\venv\Scripts\python.exe` so the integrated terminal and IntelliSense use
the right environment automatically.

### Files
| File | Purpose |
|---|---|
| `requirements.txt` | Pinned runtime deps (fastapi, langchain, networkx, sqlalchemy, psycopg2-binary, pydantic, python-dotenv, uvicorn, scikit-learn for the failure classifier) |
| `requirements-dev.txt` | Adds pytest, pytest-cov, pytest-asyncio, ruff, httpx — testing/lint only |
| `setup_env.sh` | One-command bootstrap (macOS/Linux) |
| `setup_env.ps1` | PowerShell bootstrap — may be blocked by execution policy on some machines; the manual commands above are the reliable fallback |
| `.python-version` | Pins Python 3.12 for anyone using pyenv |

### Day to day
```bash
# activate — macOS/Linux
source venv/bin/activate
# activate — Windows PowerShell
.\venv\Scripts\Activate.ps1

# add a new dependency
pip install <package>
pip freeze | grep -i <package>   # macOS/Linux — copy the exact pin into requirements.txt
pip freeze | Select-String <package>  # Windows PowerShell equivalent

# run tests
pytest

# lint
ruff check .
```

### Updating pins later
Bump versions deliberately, not automatically — when you do, note *why* in
the decisions log (`CT-X.5`), since a dependency bump can be a source of
subtle bugs months later.

**Note on LangChain:** pinned to the 1.x line (current stable as of Aug
2026). This is a major-version jump from the 0.3.x series a lot of older
LangChain tutorials/StackOverflow answers still use — imports and chain
composition (LCEL) differ in places. If mid-project you hit friction because
most reference material targets 0.3.x, it's a reasonable call to pin back
to `langchain==0.3.30` instead — just log that decision too.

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