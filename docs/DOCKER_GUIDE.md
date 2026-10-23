# CausalTrace — Docker Guide

How Docker is used in this project: what each piece is, how the pieces connect, the commands you'll use day to day, and the problems we've already hit (so you don't hit them again).

**Related tasks:** `CT-0.2.6` (Docker skeleton, done) · `CT-1.3.1` (schema, done) · `CT-1.3.6` (persistence check, upcoming) · `CT-3.6.1` / `CT-3.6.2` (full-stack packaging, Phase 3)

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
└── api/
    ├── Dockerfile              # recipe for building the api image
    ├── .dockerignore           # files NOT copied into the api image
    ├── requirements.txt        # api container's deps (stub: fastapi + uvicorn)
    ├── main.py                 # stub app: GET /health only
    └── db/
        ├── schema.sql          # runs / nodes / edges tables (CT-1.3.1)
        └── verify_schema.sql   # constraint smoke test (CT-1.3.1)
```

Two services are defined. The **dashboard (frontend) is not containerised yet** — that arrives with `CT-3.6.1`.

| Service | Image / build | Container name | Host port | Purpose today |
|---|---|---|---|---|
| `postgres` | `postgres:16-alpine` (pulled from Docker Hub) | `causaltrace-postgres` | `5432` (we use `5433` locally, see §7) | Trace storage |
| `api` | built from `api/Dockerfile` | `causaltrace-api` | `8000` | FastAPI stub with `/health` |

---

## 3. `docker-compose.yml`, piece by piece

### `postgres` service

| Key | What it does |
|---|---|
| `image: postgres:16-alpine` | Use the official Postgres 16 image (Alpine = small). Downloaded once, then cached. |
| `container_name` | Fixed name so commands like `docker exec causaltrace-postgres ...` are predictable. **Side effect:** two containers can't share the name (see §8, "name already in use"). |
| `restart: unless-stopped` | Container restarts after a crash or a reboot, unless you stopped it yourself. |
| `environment: POSTGRES_USER / PASSWORD / DB` | On the *first* start with an empty data directory, Postgres creates this user, password, and database. Values come from `.env` if set, otherwise the defaults after `:-` (all `causaltrace`). |
| `ports: "5432:5432"` | `host_port:container_port`. Makes the container's Postgres reachable from Windows at `localhost:<host_port>`. |
| `volumes: postgres_data:/var/lib/postgresql/data` | Stores the database files in a named volume so data survives container deletion. |
| `healthcheck` | Runs `pg_isready` every 5 s. Status becomes `healthy` once Postgres accepts connections (up to 5 failed retries allowed). |

### `api` service

| Key | What it does |
|---|---|
| `build: context ./api, dockerfile: Dockerfile` | Build the image from `api/Dockerfile`. **The build context is `./api`**, so only files inside `api/` are visible to the build (see §6, important limitation). |
| `environment: DATABASE_URL` | Connection string the app will use: `postgresql://USER:PASSWORD@postgres:5432/DB`. Note the host is **`postgres`** (the service name), not `localhost`. |
| `ports: "8000:8000"` | API reachable at `http://localhost:8000`. |
| `volumes: ./api:/app` | **Bind mount**: your local `api/` folder appears live inside the container at `/app`. Edit code on Windows, and the container sees it instantly. |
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
COPY requirements.txt .        # copy ONLY the dependency list first...
RUN pip install --no-cache-dir -r requirements.txt   # ...and install it
COPY . .                       # now copy the rest of api/ into the image
EXPOSE 8000                    # documentation only; real publishing is in compose
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
```

- **Why copy `requirements.txt` first?** Docker caches each step. If dependencies haven't changed, rebuilds skip the slow `pip install`.
- **`--host 0.0.0.0`** is required. The default (`127.0.0.1`) would only listen *inside* the container, unreachable from Windows.
- **`--reload`** restarts uvicorn when files change. This pairs with the `./api:/app` bind mount: save a file on Windows, the API reloads. No rebuild needed for code edits.
- **When you DO need to rebuild:** only when `api/requirements.txt` or the `Dockerfile` changes: `docker-compose up -d --build api`.

`api/.dockerignore` keeps `__pycache__/`, `*.pyc`, `.venv/`, and `.env` **out of the image**. Secrets must never get baked into an image.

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
| Something on your Windows machine (scripts, DB GUI, `psycopg2` in your venv) | `127.0.0.1` | `5433` locally (`5432` if you have no native Postgres) |
| `docker exec ... psql` | n/a (runs *inside* the container, uses a local socket) | n/a |

---

## 6. Important limitations and gotchas for upcoming work

1. **The `api` container cannot see `agents/`, `instrumentation/`, etc.** The build context and the bind mount are both `./api`, so repo-root code isn't inside the container. This will matter in `CT-1.4.2` (`POST /runs` must run the pipeline). The likely fix is changing the build context to the repo root (`context: .`, `dockerfile: api/Dockerfile`) and mounting the whole repo. **This needs a deliberate decision at that task, not a quick patch.**
2. **Two requirements files.** The repo root `requirements.txt` has the full stack (sqlalchemy, psycopg2-binary, google-genai, networkx, ...). `api/requirements.txt` is a stub with only `fastapi` and `uvicorn`. The api container currently can't talk to Postgres or run the pipeline. This is fixed alongside item 1.
3. **`GEMINI_API_KEY` is not passed into the api container.** It exists only in your local `.env` for scripts like `demo_live.py`. It must be added to the `api` service's `environment:` when the API starts calling the LLM.
4. **Python version drift:** Docker image is 3.11, CI is 3.11, local venv is 3.12 (`setup_env.sh`). Keep this in mind if something works locally but not in the container.
5. **The schema is not auto-applied.** Postgres only runs `/docker-entrypoint-initdb.d/*` scripts when the data volume is **empty**, so auto-init would silently do nothing for anyone with an existing volume. For now, apply `schema.sql` manually (§9). The permanent approach (init script, `SQLAlchemy create_all`, or Alembic) gets decided in `CT-1.3.2` / `CT-1.3.6`.
6. **Credentials only apply on first init.** Changing `POSTGRES_PASSWORD` in `.env` later does **not** change an existing database. You'd need to wipe the volume (§8) or change it inside Postgres.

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

From Python use `host="127.0.0.1", port=5433`. The `api` container is unaffected (it uses `postgres:5432` on the internal network).

---

## 8. Everyday commands (PowerShell)

Always make sure **Docker Desktop is running** first (`docker info` should print server info, not an error).

### Start / stop

```powershell
docker-compose up -d postgres        # start only Postgres (enough for DB work)
docker-compose up -d                 # start everything (postgres + api)
docker-compose up -d --build api     # rebuild the api image (after requirements/Dockerfile changes)
docker-compose stop                  # stop containers, keep them and the data
docker-compose down                  # remove containers + network, KEEP data volume
docker-compose down -v               # remove containers + network + DATA VOLUME (wipes the DB!)
```

### Inspect

```powershell
docker ps                                        # running containers
docker ps -a                                     # including stopped ones
docker ps --filter name=causaltrace-postgres     # one container; look for (healthy)
docker logs causaltrace-postgres                 # Postgres logs
docker logs -f causaltrace-api                   # follow API logs live
docker volume ls | Select-String causaltrace     # list the project's volumes
```

### Work with the database

```powershell
# interactive psql shell inside the container
docker exec -it causaltrace-postgres psql -U causaltrace -d causaltrace

# one-off command
docker exec -it causaltrace-postgres psql -U causaltrace -d causaltrace -c "\dt"

# run a .sql file (PowerShell has no `<` redirect, so pipe it in)
Get-Content api\db\schema.sql | docker exec -i causaltrace-postgres psql -U causaltrace -d causaltrace -v ON_ERROR_STOP=1
```

Handy `psql` commands once inside: `\dt` (tables), `\d nodes` (describe a table), `\di` (indexes), `\q` (quit).

### Check the API

```powershell
curl http://localhost:8000/health        # → {"status":"ok","service":"causaltrace-api"}
# also: http://localhost:8000/docs  (auto-generated Swagger UI)
```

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

## 9. Verifying the schema (CT-1.3.1)

1. Apply the schema (command above); run it twice to confirm it's idempotent.
2. Check structure: `\d nodes` and `\d edges`.
3. Constraint smoke test: pipe `api\db\verify_schema.sql` into `psql`. Expect **five** `ERROR:` lines (bad `agent_role`, duplicate `sequence_index`, dangling edge, self-loop, non-array `tool_calls`) and `nodes_left = 0 | edges_left = 0` at the end. The script ends in `ROLLBACK`, so nothing is left behind.
4. Real-data check: insert real `Trace.to_dict()` output from golden-1 (4 nodes / 3 edges), golden-2 (5 / 4), and a schema-mismatch run (4 / 3) from Python; all accepted, then rolled back.

## 9a. Verifying persistence survives a restart (CT-1.3.6)

```powershell
python scripts\demo_persist.py save          # prints a run_id
python scripts\demo_persist.py load <run_id> # prints the DAG

docker-compose down                          # removes containers, KEEPS the volume
docker-compose up -d postgres                # wait for (healthy)
python scripts\demo_persist.py load <run_id> # same output: data survived

docker-compose down -v                       # deletes the volume
docker-compose up -d postgres
python scripts\demo_persist.py load <run_id> # fails: tables are gone
# re-apply the schema (§8), load again -> "NOT FOUND: no run with run_id ..."
```

---

## 10. Problems we've actually hit, and fixes

| Symptom | Cause | Fix |
|---|---|---|
| `failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine` | Docker Desktop isn't running | Start Docker Desktop, wait for "Engine running", check `docker info`. If it hangs: `wsl --update`, restart. Check it's in *Linux containers* mode. |
| `Conflict. The container name "/causaltrace-postgres" is already in use` | A leftover container from an earlier run still owns the fixed `container_name` | `docker ps -a --filter name=causaltrace-postgres`, then `docker rm -f causaltrace-postgres`, then `docker-compose up -d postgres`. The data volume is separate and survives. |
| `password authentication failed for user "causaltrace"` from Python, but `docker exec psql` works | A native Windows Postgres owns `localhost:5432` | Section 7: map the container to `5433` via a local override; connect to `127.0.0.1:5433`. |
| `psql < file.sql` doesn't work in PowerShell | PowerShell has no `<` input redirection | Use `Get-Content file.sql \| docker exec -i ...` |
| `the attribute 'version' is obsolete` warning | Compose v2 ignores `version:` | Harmless. Delete the line in a future `chore/` PR. |
| Changed password in `.env` but login still uses the old one | Credentials are only applied when the data dir is first initialised | `docker-compose down -v` (wipes data) and start again. |
| `api` exits immediately or restarts | Check `docker logs causaltrace-api`. Usually an import error or missing dependency in `api/requirements.txt`. | Fix the dependency; `docker-compose up -d --build api`. |
| Container shows `starting`, not `healthy` | Postgres still initialising | Wait ~10 s. If it never turns healthy, read `docker logs causaltrace-postgres`. |

---

## 11. What's done and what's next

| Task | Status | Notes |
|---|---|---|
| `CT-0.2.6` Docker + compose skeleton | Done | postgres + api (stub `/health`) |
| `CT-1.3.1` Postgres schema | Done | `api/db/schema.sql`, applied manually |
| `CT-1.3.2` SQLAlchemy models | Next | Maps field-for-field to the schema; decide how the schema is created (init script / `create_all` / Alembic) |
| `CT-1.3.6` Persistence survives restart | Upcoming | Verify with `docker-compose down` + `up` (data stays), contrast with `down -v` (data gone) |
| `CT-1.4.*` Real API endpoints | Upcoming | Needs the build-context and requirements changes from §6 |
| `CT-3.6.1` / `CT-3.6.2` Full stack (`postgres` + `api` + `frontend`) in one `docker-compose up` | Phase 3 | Add a `frontend` service; fresh-machine test with zero manual steps (which means schema auto-init must be solved by then) |

---

## 12. Rules of thumb

- **Never commit `.env`** (it's gitignored; `.env.example` is the template). Never copy secrets into an image.
- **Don't edit `docker-compose.yml` for machine-specific problems.** Use `docker-compose.override.yml` (gitignored).
- **`down` keeps data, `down -v` deletes it.** Think before adding `-v`.
- **Containers are disposable, volumes are not.** Anything that must survive goes in a volume.
- **Inside Docker use service names (`postgres`); from Windows use `127.0.0.1` + the published port.**
- **If a Docker command fails mysteriously, check Docker Desktop is running first.**
