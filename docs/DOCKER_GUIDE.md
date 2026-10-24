# CausalTrace — Docker Guide

How Docker is used in this project: what each piece is, how the pieces connect, the commands you'll use day to day, and the problems we've already hit (so you don't hit them again).

**Related tasks:** `CT-0.2.6` (Docker skeleton, done) · `CT-1.3.1` (schema, done) · `CT-1.3.6` (persistence check, done) · `CT-1.4.*` (real API in the container, done) · `CT-3.6.1` / `CT-3.6.2` (full-stack packaging, Phase 3)

---

## 1. The 60-second mental model

- **Image** — a frozen, read-only template (e.g. "Postgres 16 on Alpine Linux"). Like a class.
- **Container** — a running instance of an image. Like an object. Disposable: delete it and its internal files are gone.
- **Volume** — storage managed by Docker that lives *outside* any container, so data survives when containers are deleted.
- **Network** — a private virtual LAN Docker creates so containers can talk to each other by name.
- **Docker Compose** — a tool that reads one YAML file (`docker-compose.yml`) and starts/stops a whole set of containers, volumes, and networks together.
- **Docker Desktop** — the Windows app that runs the Docker engine (via WSL2). **It must be running** or every `docker` command fails.

We use Docker so that every teammate gets the *same* Postgres version and the same API runtime with one command, instead of each person installing and configuring them by hand.

---

## 2. What exists today

```
CausalTrace/
├── docker-compose.yml          # defines the stack (postgres + api)
├── docker-compose.override.yml # LOCAL ONLY, gitignored (see §7)
├── .env                        # LOCAL ONLY, gitignored — real values
├── .env.example                # committed template for .env
├── .dockerignore               # files NOT sent to the api image build (repo root)
├── requirements.txt            # the ONE runtime dependency list (used by the api image too)
├── agents/                     # toy pipeline (imported by the API)
├── instrumentation/            # Trace / DAG code (imported by the API)
└── api/
    ├── Dockerfile              # recipe for the api image (build context = repo root)
    ├── main.py                 # FastAPI app: GET /health + /runs router
    ├── auth.py                 # X-API-Key auth (CT-1.4.6)
    ├── deps.py                 # DB session dependency
    ├── schemas.py              # request/response models
    ├── services.py             # runs the pipeline under a Trace
    ├── routes/runs.py          # POST /runs, GET /runs, GET /runs/{id}
    ├── config/llm_client.py    # Gemini client (needs GEMINI_API_KEY)
    └── db/
        ├── schema.sql          # runs / nodes / edges tables (CT-1.3.1)
        ├── verify_schema.sql   # constraint smoke test (CT-1.3.1)
        ├── models.py, persistence.py, session.py
```

Two services are defined. The **dashboard (frontend) is not containerised yet** — that arrives with `CT-3.6.1`.

| Service | Image / build | Container name | Host port | Purpose today |
|---|---|---|---|---|
| `postgres` | `postgres:16-alpine` (pulled from Docker Hub) | `causaltrace-postgres` | `5432` (we use `5433` locally, see §7) | Trace storage |
| `api` | built from `api/Dockerfile`, context = repo root | `causaltrace-api` | `8000` | FastAPI: `/health` (open), `/runs*` (API key required) |

---

## 3. `docker-compose.yml`, piece by piece

### `postgres` service

| Key | What it does |
|---|---|
| `image: postgres:16-alpine` | Use the official Postgres 16 image (Alpine = small). Downloaded once, then cached. |
| `container_name` | Fixed name so commands like `docker exec causaltrace-postgres ...` are predictable. **Side effect:** two containers can't share the name (see §10, "name already in use"). |
| `restart: unless-stopped` | Container restarts after a crash or a reboot, unless you stopped it yourself. |
| `environment: POSTGRES_USER / PASSWORD / DB` | On the *first* start with an empty data directory, Postgres creates this user, password, and database. Values come from `.env` if set, otherwise the defaults after `:-` (all `causaltrace`). |
| `ports: "5432:5432"` | `host_port:container_port`. Makes the container's Postgres reachable from Windows at `localhost:<host_port>`. |
| `volumes: postgres_data:/var/lib/postgresql/data` | Stores the database files in a named volume so data survives container deletion. |
| `healthcheck` | Runs `pg_isready` every 5 s. Status becomes `healthy` once Postgres accepts connections (up to 5 failed retries allowed). |

### `api` service

| Key | What it does |
|---|---|
| `build: context: ., dockerfile: api/Dockerfile` | Build the image from `api/Dockerfile`. **The build context is the repo root**, so the build can see `agents/`, `instrumentation/`, `api/` and the root `requirements.txt`. (Before CT-1.4 the context was `./api`, which hid everything outside `api/`.) |
| `environment: DATABASE_URL` | Connection string the app uses: `postgresql+psycopg2://USER:PASSWORD@postgres:5432/DB`. The host is **`postgres`** (the service name), not `localhost`. The `+psycopg2` driver suffix is what SQLAlchemy expects. |
| `environment: API_KEYS` | Passed from your `.env`. Format `name:key,name2:key2`. If empty/unset, protected endpoints return **503** (fail-closed). See §6. |
| `environment: GEMINI_API_KEY` | Passed from your `.env`. Only needed for `"use_llm": true` requests. Empty is fine otherwise. |
| `ports: "8000:8000"` | API reachable at `http://localhost:8000`. |
| `volumes: ./api:/app/api`, `./agents:/app/agents`, `./instrumentation:/app/instrumentation` | **Bind mounts**: your local folders appear live inside the container. Edit code on Windows, uvicorn's `--reload` restarts the API. Only these three folders are mounted — see the "when to rebuild" table in §4. |
| `depends_on: postgres: condition: service_healthy` | Docker won't start `api` until Postgres is `healthy`. Prevents "database not ready" crashes at boot. |

### Top-level `volumes: postgres_data:`

Declares the named volume. Docker stores it on its own VM disk. It is **not** a folder in the repo.

### Known nit

`version: "3.9"` at the top is obsolete in Compose v2 and prints a warning on every command. It's harmless. Removing the line is a safe cleanup for a separate `chore/` PR.

---

## 4. `api/Dockerfile`, line by line

```dockerfile
FROM python:3.11-slim          # start from a small official Python 3.11 image
WORKDIR /app                   # all following commands run in /app inside the image

COPY requirements.txt .        # copy ONLY the dependency list first (root requirements.txt)...
RUN pip install --no-cache-dir -r requirements.txt   # ...and install it

COPY . .                       # now copy the repo (minus .dockerignore entries) into /app

EXPOSE 8000                    # documentation only; real publishing is in compose
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
```

- **Why copy `requirements.txt` first?** Docker caches each step. If dependencies haven't changed, rebuilds skip the slow `pip install`.
- **`api.main:app`** (not `main:app`): the app is a package inside the repo now, so imports like `from api.db.models import ...` resolve from `/app`.
- **`--host 0.0.0.0`** is required. The default (`127.0.0.1`) would only listen *inside* the container, unreachable from Windows.
- **`--reload`** restarts uvicorn when mounted files change.

### When do I need to rebuild?

| You changed... | Do this |
|---|---|
| Code inside `api/`, `agents/`, `instrumentation/` | Nothing. Bind mount + `--reload` picks it up. |
| `requirements.txt` or `api/Dockerfile` | `docker-compose up -d --build api` |
| Any other root-level file the API imports (new top-level package, etc.) | `docker-compose up -d --build api` (it isn't bind-mounted) |
| `.env` (e.g. `API_KEYS`) | `docker-compose up -d api` — **not** `restart` (see §6) |
| `docker-compose.yml` | `docker-compose up -d` (recreates what changed) |

The root `.dockerignore` keeps `.git`, `venv/`, `.env*` (except `.env.example`), `__pycache__/`, `dashboard/node_modules/` and `data/` **out of the image**. Secrets must never get baked into an image.

---

## 5. How the pieces connect (runtime picture)

```
 Windows host
 ├─ browser / curl ──► localhost:8000 ──────────┐
 ├─ psql / scripts ──► localhost:5433 ─────┐    │
 │                                          │    │
 │  Docker private network (created by compose)  │
 │   ┌───────────────────────────┐   ┌──────────▼────────┐
 │   │ postgres  (port 5432)     │◄──┤ api  (port 8000)  │
 │   │  data → volume            │   │ DATABASE_URL →    │
 │   │        postgres_data      │   │ postgres:5432     │
 │   └───────────────────────────┘   └───────────────────┘
```

Key rule: **two different addresses for the same database.**

| Who is connecting | Host | Port |
|---|---|---|
| Another container (the `api`) | `postgres` | `5432` |
| Something on your Windows machine (scripts, DB GUI, `psycopg2` in your venv, `pytest`) | `127.0.0.1` | `5433` locally (`5432` if you have no native Postgres) |
| `docker exec ... psql` | n/a (runs *inside* the container, uses a local socket) | n/a |

---

## 6. The API container: auth, env vars, and gotchas

### Environment variables the `api` container reads

| Variable | Source | Purpose |
|---|---|---|
| `DATABASE_URL` | set in `docker-compose.yml` | Where Postgres is (`postgres:5432` on the internal network) |
| `API_KEYS` | your `.env` | `name:key` pairs, comma-separated. The *name* is stored as `Run.created_by`; clients send the *key* in an `X-API-Key` header |
| `GEMINI_API_KEY` | your `.env` | LLM calls (`use_llm: true`). Get it from Google AI Studio. Optional for everything else |

### How auth behaves

- `/health` is open. Everything under `/runs` requires `X-API-Key`.
- **Fail-closed:** if `API_KEYS` is empty or missing, protected endpoints return **503**, never "open".
- Wrong or missing key returns **401**.
- You invent `API_KEYS` yourself (it isn't issued by anyone). Generate a good one with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. The key is the part **after** the colon.
- `.env.example` holds a placeholder (`dev:dev-secret-change-me`). Never put a real key in any committed file.

### Gotchas

1. **`docker-compose restart` does NOT re-read `.env`.** Environment variables are fixed when the container is created. After editing `.env`, run `docker-compose up -d api` so it is recreated.
2. **Two ways to reach the same code.** Bind mounts only cover `api/`, `agents/` and `instrumentation/`. `scripts/`, `tests/` and `docs/` are not inside the container (you run those from your venv).
3. **The schema is not auto-applied.** Postgres only runs `/docker-entrypoint-initdb.d/*` scripts when the data volume is **empty**, so auto-init would silently do nothing for anyone with an existing volume. For now, apply `api/db/schema.sql` manually (§8; it is idempotent, so re-running is safe). The permanent approach (init script, `SQLAlchemy create_all`, or Alembic) must be decided before `CT-3.6.2` (zero-manual-step fresh-machine test).
4. **Credentials only apply on first init.** Changing `POSTGRES_PASSWORD` in `.env` later does **not** change an existing database. You'd need to wipe the volume (§8) or change it inside Postgres.
5. **Python version drift:** Docker image is 3.11, CI is 3.11, local venv is 3.12 (`setup_env.sh`). Keep this in mind if something works locally but not in the container.
6. **CORS is not configured.** The dashboard (Vite on `localhost:5173`) will be blocked by the browser when it calls the API. Add CORS middleware when `CT-3.3.3` starts.
7. **`POST /runs` is synchronous.** Fine for the toy pipeline; it will block longer with `use_llm`.

> Resolved in CT-1.4: the api container can now see `agents/` and `instrumentation/`; it uses the full root `requirements.txt`; and `GEMINI_API_KEY` is passed through.

---

## 7. Local-only setup on a machine with a native Postgres

If Windows already has a native PostgreSQL service on port 5432, then `localhost:5432` goes to *that* server, not the container. Symptom: `password authentication failed for user "causaltrace"` from Python even though everything inside Docker works.

Check who owns the port:

```powershell
Get-Process -Id (Get-NetTCPConnection -LocalPort 5432 -State Listen).OwningProcess | Select Id, ProcessName
```

If it prints `postgres` (not `com.docker.backend`), use a **local override**. Create `docker-compose.override.yml` in the repo root. It is gitignored, so it never affects teammates:

```yaml
services:
  postgres:
    ports: !override
      - "5433:5432"
```

Compose merges it over `docker-compose.yml` automatically. `!override` replaces the port list instead of appending (needs Compose ≥ 2.24). Then recreate:

```powershell
docker-compose up -d postgres
```

From Python use `host="127.0.0.1", port=5433` (and `DATABASE_URL=...@127.0.0.1:5433/...` in your local `.env` for `pytest` and scripts). The `api` container is unaffected (it uses `postgres:5432` on the internal network).

---

## 8. Everyday commands (PowerShell)

Always make sure **Docker Desktop is running** first (`docker info` should print server info, not an error).

### Start / stop

```powershell
docker-compose up -d postgres        # start only Postgres (enough for DB work and pytest)
docker-compose up -d                 # start everything (postgres + api)
docker-compose up -d --build api     # rebuild the api image (after requirements/Dockerfile changes)
docker-compose up -d api             # recreate api (after editing .env)
docker-compose stop                  # stop containers, keep them and the data
docker-compose down                  # remove containers + network, KEEP data volume
docker-compose down -v               # remove containers + network + DATA VOLUME (wipes the DB!)
```

### Inspect

```powershell
docker ps                                        # running containers
docker ps -a                                     # including stopped ones
docker ps --filter name=causaltrace              # both project containers; look for (healthy)
docker logs causaltrace-postgres                 # Postgres logs
docker logs --tail 50 causaltrace-api            # last 50 API log lines (first stop when /health fails)
docker logs -f causaltrace-api                   # follow API logs live
docker exec causaltrace-api python -c "import api.main; print('import ok')"   # does the app import?
docker volume ls | Select-String causaltrace     # list the project's volumes
```

### Work with the database

```powershell
# interactive psql shell inside the container
docker exec -it causaltrace-postgres psql -U causaltrace -d causaltrace

# one-off command
docker exec -it causaltrace-postgres psql -U causaltrace -d causaltrace -c "\dt"

# apply the schema (idempotent; "already exists, skipping" notices are normal)
# PowerShell has no `<` redirect, so pipe it in
Get-Content api\db\schema.sql | docker exec -i causaltrace-postgres psql -U causaltrace -d causaltrace -v ON_ERROR_STOP=1
```

Handy `psql` commands once inside: `\dt` (tables), `\d nodes` (describe a table), `\di` (indexes), `\q` (quit).

### Call the API

Set the header once per PowerShell window. Use the key from your `.env` (the part **after** the colon in `API_KEYS`). Put statements on **separate lines** or separate them with `;` — pasting two statements on one line without a separator is a parser error.

```powershell
$h = @{ "X-API-Key" = "<your key>" }

Invoke-RestMethod http://localhost:8000/health                       # open, no key
Invoke-RestMethod "http://localhost:8000/runs" -Headers $h           # list runs

$run = Invoke-RestMethod -Method Post http://localhost:8000/runs -Headers $h -ContentType "application/json" `
  -Body '{"query":"Can I return order #1055, headphones bought 20 days ago?","injected_failure_type":"stale_retrieval"}'
$run.final_output.response_text                                      # "Yes, eligible for return" (wrong on purpose)

Invoke-RestMethod "http://localhost:8000/runs/$($run.run_id)" -Headers $h
```

`Invoke-RestMethod` hides the response body on errors. To see what the API actually said:

```powershell
try { Invoke-RestMethod http://localhost:8000/runs } catch { $_.ErrorDetails.Message }
```

Easier alternative: open `http://localhost:8000/docs`, click **Authorize**, paste the key, and use **Try it out**.

### Reset the database to a clean slate

```powershell
docker-compose down -v
docker-compose up -d postgres
# wait for (healthy), then re-apply the schema:
Get-Content api\db\schema.sql | docker exec -i causaltrace-postgres psql -U causaltrace -d causaltrace -v ON_ERROR_STOP=1
```

Wipe tables only, keep the container and volume:

```powershell
docker exec -it causaltrace-postgres psql -U causaltrace -d causaltrace -c "DROP TABLE IF EXISTS edges, nodes, runs CASCADE;"
```

---

## 9. Verifying things

### 9.1 Schema (CT-1.3.1)

1. Apply the schema (command above); run it twice to confirm it's idempotent.
2. Check structure: `\d nodes` and `\d edges`.
3. Constraint smoke test: pipe `api\db\verify_schema.sql` into `psql`. Expect **five** `ERROR:` lines (bad `agent_role`, duplicate `sequence_index`, dangling edge, self-loop, non-array `tool_calls`) and `nodes_left = 0 | edges_left = 0` at the end. The script ends in `ROLLBACK`, so nothing is left behind.
4. Real-data check: insert real `Trace.to_dict()` output from golden-1 (4 nodes / 3 edges), golden-2 (5 / 4), and a schema-mismatch run (4 / 3) from Python; all accepted, then rolled back.

### 9.2 Persistence survives a restart (CT-1.3.6 / CT-1.4)

```powershell
# create a run through the API, note it
$run = Invoke-RestMethod -Method Post http://localhost:8000/runs -Headers $h -ContentType "application/json" -Body '{"query":"Where is my order #1042?"}'

docker-compose down                          # removes containers, KEEPS the volume
docker-compose up -d                         # wait ~10 s for the api to start
Invoke-RestMethod "http://localhost:8000/runs/$($run.run_id)" -Headers $h   # still there

docker-compose down -v                       # deletes the volume
docker-compose up -d
# tables are gone: re-apply the schema (§8), then GET /runs is empty
```

The CLI route also works: `python scripts\demo_persist.py save|list|load <run_id>`.

### 9.3 The API test suite (CT-1.4.5)

```powershell
pytest tests/test_api.py -v -rs
```

Auth and validation tests need no database. The DB-backed tests need Postgres up and `DATABASE_URL` pointing at it from your host (§7); otherwise they are **skipped** (not failed). `-rs` prints why. A green run with skips is not a full pass.

---

## 10. Problems we've actually hit, and fixes

| Symptom | Cause | Fix |
|---|---|---|
| `failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine` | Docker Desktop isn't running | Start Docker Desktop, wait for "Engine running", check `docker info`. If it hangs: `wsl --update`, restart. Check it's in *Linux containers* mode. |
| `Conflict. The container name "/causaltrace-api" (or `-postgres`) is already in use` | A leftover container from an earlier run still owns the fixed `container_name` | `docker rm -f causaltrace-api`, then `docker-compose up -d --build api`. The data volume is separate and survives. |
| `/health` gives "connection was closed unexpectedly" | You're talking to an old/stub api container, or the new one crashed on startup | `docker ps -a --filter name=causaltrace`, `docker logs --tail 50 causaltrace-api`; if it's the old container, `docker rm -f causaltrace-api` and rebuild |
| api container exits or restarts; log shows `ModuleNotFoundError` | Image built from stale requirements, or a package isn't mounted/copied | `docker-compose build --no-cache api`, then `docker-compose up -d api`. Confirm `api/__init__.py` and `instrumentation/__init__.py` exist |
| `/runs` returns **401** `Invalid API key` | The header doesn't match `API_KEYS` in `.env` | Check `Select-String -Path .env -Pattern API_KEYS`; the key is the part **after** the colon |
| `/runs` returns **503** `API authentication is not configured` | `API_KEYS` empty, or the container was created before you set it | Set it in `.env`, then `docker-compose up -d api` (`restart` is not enough) |
| `/runs` returns **500** mentioning a connection or a missing table | Schema not applied, or wrong `DATABASE_URL` | Re-apply the schema (§8); check `docker logs causaltrace-api` |
| `Unexpected token 'Invoke-RestMethod' in expression or statement` | Two PowerShell statements pasted on one line | Put them on separate lines or join with `;` |
| `password authentication failed for user "causaltrace"` from Python, but `docker exec psql` works | A native Windows Postgres owns `localhost:5432` | §7: map the container to `5433` via a local override; connect to `127.0.0.1:5433` |
| `psql < file.sql` doesn't work in PowerShell | PowerShell has no `<` input redirection | Use `Get-Content file.sql \| docker exec -i ...` |
| DB-backed tests all show `skipped` | Postgres not reachable from your host | Start Postgres, check `DATABASE_URL` in local `.env` (port 5433 if you use the override), run `pytest -rs` |
| `the attribute 'version' is obsolete` warning | Compose v2 ignores `version:` | Harmless. Delete the line in a future `chore/` PR |
| Changed password in `.env` but login still uses the old one | Credentials are only applied when the data dir is first initialised | `docker-compose down -v` (wipes data) and start again |
| Container shows `starting`, not `healthy` | Postgres still initialising | Wait ~10 s. If it never turns healthy, read `docker logs causaltrace-postgres` |

---

## 11. What's done and what's next

| Task | Status | Notes |
|---|---|---|
| `CT-0.2.6` Docker + compose skeleton | Done | postgres + api |
| `CT-1.3.1` Postgres schema | Done | `api/db/schema.sql`, applied manually |
| `CT-1.3.2`–`1.3.5` Models, persistence, round trip | Done | |
| `CT-1.3.6` Persistence survives restart | Done | verified via volume |
| `CT-1.4.1`–`1.4.6` Real API endpoints, auth, tests | Done | Build context moved to repo root; `API_KEYS` + `GEMINI_API_KEY` passed through |
| `CT-1.5.*` Phase 1 wrap-up | Next | Onboarding doc, schema review, milestone demo |
| Schema auto-init | Open | Must be solved before `CT-3.6.2` |
| `CT-3.6.1` / `CT-3.6.2` Full stack (`postgres` + `api` + `frontend`) in one `docker-compose up` | Phase 3 | Add a `frontend` service; fresh-machine test with zero manual steps; add CORS |

---

## 12. Rules of thumb

- **Never commit `.env`** (it's gitignored; `.env.example` is the template with placeholders). Never copy secrets into an image or paste real keys into chats and docs.
- **Edited `.env`? Use `docker-compose up -d api`**, not `restart`.
- **Don't edit `docker-compose.yml` for machine-specific problems.** Use `docker-compose.override.yml` (gitignored).
- **`down` keeps data, `down -v` deletes it.** Think before adding `-v`.
- **Containers are disposable, volumes are not.** Anything that must survive goes in a volume.
- **Inside Docker use service names (`postgres`); from Windows use `127.0.0.1` + the published port.**
- **If `/health` fails, run `docker logs --tail 50 causaltrace-api` before anything else.**
- **If a Docker command fails mysteriously, check Docker Desktop is running first.**
