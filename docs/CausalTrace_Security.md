# CausalTrace — Security Pass (CT-4.5.3)

Scope: the API key auth, where secrets can leak (logs, stored reports, HTTP
responses, the dashboard bundle), and the dependencies we ship. CausalTrace is
a research prototype run locally or in Docker by the team; the threat model is
"don't leak our keys, don't serve data to anyone without a key, don't ship
known-vulnerable packages", not a hardened multi-tenant service (scope doc §4).

## 1. What was checked, and how it's enforced

| Area | Finding | Enforced by |
|---|---|---|
| **Auth on every route** | All 10 `/runs…` routes sit behind `require_api_key` (router-level dependency); only `/health` is open. Auth fails closed: no `API_KEYS` → 503, never open. Keys are compared with `secrets.compare_digest`, without an early exit. | `tests/test_security_api.py` reads the route list from the app and checks that each route returns 401 with no key, a wrong key and an empty key, and that no request reaches the database first. A new route without the dependency fails CI. |
| **Key in the dashboard bundle** | Docker: nginx adds `X-API-Key` server-side; the image build excludes `.env*` (`dashboard/.dockerignore`), so no key is compiled in. | `scripts/smoke_stack.py` check 7: the key is in none of the files the browser downloads (index.html + every asset). |
| **Key in logs** | No code logs request headers or env. Gemini error texts can echo the request URL (`?key=…`) or the key itself, and those texts reach logs, `StopRun` messages, stored replay-report `errors`, explanation `fallback_reason`s and 503 details. | `causal_engine.llm_resilience.redact()` masks `AIza…` keys and `key=`/`api_key:`/`token:` values everywhere a provider error is turned into text: PacedClient log lines and exceptions, `_short()` (corrector + explainer errors), and agent-fallback / client-config errors in `api/services.py`. Tested in `tests/test_error_handling.py`. CI also greps the container logs for the API key after the smoke test. |
| **Secrets in git** | `.env`, `.env.local` and `*.local` are git-ignored; `.env.example` holds placeholders only. | CI `security` job: gitleaks over the **whole history** (default rules, `.gitleaks.toml` allows only the documented placeholders). |
| **Vulnerable dependencies** | Runtime Python requirements and the dashboard's shipped (non-dev) npm packages. | CI `security` job: `pip-audit --strict -r requirements.txt`; `npm audit --omit=dev --audit-level=high`. |

## 2. Known limits (accepted for the prototype)

- **Dev-mode dashboard key.** With `npm run dev`, `VITE_API_KEY` from
  `dashboard/.env.local` is visible in the browser (Vite inlines `VITE_*`).
  That's expected for a developer's own machine; never put a shared key there,
  and never `vite build` with it (the Docker build can't: `.env*` is excluded).
- **One shared key for the dashboard.** Anyone who can reach the dashboard
  port can use the API through nginx. Bind ports to localhost (the compose
  default) or put the dashboard behind your own auth if you expose it.
- **No key rotation, hashing or scopes** (scope doc §4). Rotate by editing
  `API_KEYS` / `DASHBOARD_API_KEY` in `.env` and `docker compose up -d`.
- **`/docs` and `/openapi.json` are public.** They describe the endpoints but
  serve no data; every data route still needs a key.
- **No rate limiting on the API.** LLM spend is bounded by the per-request
  time budgets (CT-4.5.4) and the provider's own quotas.

## 3. If a key leaks

1. **Gemini key:** delete it in Google AI Studio → create a new one → update
   `GEMINI_API_KEY` in `.env` → `docker compose up -d`.
2. **API key:** change both `API_KEYS` and `DASHBOARD_API_KEY` in `.env` →
   `docker compose up -d`.
3. If it was committed: rotate first (the old value is in history for good),
   then remove it from the working tree. Ask before rewriting shared history.

Keys pasted into chats, issues or screenshots count as leaked.
