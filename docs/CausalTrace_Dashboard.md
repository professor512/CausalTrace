# CausalTrace — Dashboard (Layer 5)

**Tasks:** `CT-3.3.1` (app setup, routing) · `CT-3.3.2` (layout, design tokens) · `CT-3.3.3` (API client) · `CT-3.4.1–3` (Screen 1, trace list)
**Code:** `dashboard/` (React 19 + Vite 8) · how to run it: `dashboard/README.md`
**Tests:** `npm test` (unit), `npm run lint`; CI job "Dashboard — lint & test"

The scaffold (§1–3) is what the three screens are built on: Screen 1 trace
list (`CT-3.4`, §4, done), Screen 2 trace detail / flow bar (`CT-3.5`) and
Screen 3 agent drill-down (`CT-4.1`). Screen 2 is still a placeholder showing
the run header.

| `/`: Screen 1, trace list | `/runs/:runId`: placeholder |
|---|---|
| ![trace list](images/dashboard/trace-list.png) | ![run detail](images/dashboard/scaffold-run-detail.png) |

---

## 1. App setup and routing (CT-3.3.1)

- **Cleanup:** the Vite template demo is gone (counter, logos, template CSS).
  The title is "CausalTrace" and the favicon is the brand mark: three agents,
  the middle one blamed.
- **Routes** (`src/routes.js`), in match order:

  | Path | Screen | Today |
  |---|---|---|
  | `/` | Screen 1, trace list | the full trace list (§4) |
  | `/runs/:runId` | Screen 2, trace detail | run header from `GET /runs/{id}`, blame-scale legend |
  | anything else | not found | link back |

- **Router:** `src/router/`, about 100 lines with no dependency.

  | File | What it does |
  |---|---|
  | `match.js` | pure, unit-tested: `matchPath`, `resolve`, `buildPath`. Handles URL encoding, trailing slashes and malformed escapes. |
  | `history.js` | `useLocation()` via `useSyncExternalStore` on `popstate` plus our own navigate event; `navigate(to, {replace})` |
  | `Link.jsx` | client-side `<a>`; cmd/ctrl/middle-click still open a new tab |

  Why not react-router: adding a package means regenerating
  `package-lock.json`, and two routes don't justify a dependency. If later
  screens need nested routes or loaders, only `src/router/` and `App.jsx`
  change.
- **Run page key:** `RunDetailPage` is keyed by `runId`, so moving between
  runs resets its state.

---

## 2. Layout and design tokens (CT-3.3.2)

All tokens live in `src/theme/tokens.css` as `--ct-*` CSS custom properties.
`src/theme/tokens.js` holds the same values for JavaScript consumers, such as
D3 in the flow bar (CT-3.5); `tokens.test.js` fails if the two disagree.

### Blame scale (red / gray)

| Blame | Fill | Label ink |
|---|---|---|
| 0 | `#dcdcdc` (gray: no blame) | `#191919` |
| (0, 25 %] | `#ec9a91` | `#191919` |
| (25, 50 %] | `#e06c62` | `#191919` |
| (50, 75 %] | `#c9433a` | `#ffffff` |
| (75, 100 %] | `#9b1c22` | `#ffffff` |

- **One hue, light → dark, after a neutral "no blame" gray.** The four red
  steps were checked with the dataviz palette validator as an ordinal ramp
  on the white surface. They pass every check: lightness rises strictly,
  adjacent steps are visibly apart, the lightest step clears 2:1 against the
  surface, and the hue spread is 3°. The zero-blame gray is deliberately
  quiet; flow-bar nodes get a hairline border.
- **Quantised, not interpolated:** `blameColor(score)` always returns one of
  the validated steps, and the flow bar will always print the percentage as
  well, so colour never carries the value alone. Any blame above 0 is
  visibly red.
- **Label ink** on every step reaches at least 4.5:1, and is the
  better-contrast choice of black or white (tested).
- **Distinct from danger:** the darkest step (`#9b1c22`) is darker than the
  reserved danger red, so "100 % blame" doesn't look like an error state.

### Status (green / red)

| | text | mark (icon, dot) | background |
|---|---|---|---|
| success | `#006c10` | `#0aac23` | `#e8f6ea` |
| danger | `#b42318` | `#dc3c3d` | `#fdecec` |
| warning | `#8a5300` | `#fbb315` | `#fff5dd` |
| info | `#1b64be` | `#2370cd` | `#e8f1fc` |
| neutral | `#4d4d4d` | `#8a8a8a` | `#efefef` |

Status colours are reserved for state and are **always shown with an icon
and a text label** (`Pill`: ✓ Correct answer, ✕ Wrong answer, ● API
connected), never colour alone. Every status text colour reaches at least
4.5:1 on its background and on the white surface (tested).

### Ink, type, spacing

- **Ink:** primary `#191919`, secondary `#666666` (5.7:1), page `#f9f9f9`,
  surface `#ffffff`, accent/link `#2370cd`, hairline border
  `rgba(11,11,11,.10)`.
- **Type:** system UI stack (no web-font download) and a mono stack for
  ids. Sizes 12 / 13 / 14 (body) / 16 / 20 / 24 (page title) / 32 (hero
  number); weights 400 / 500 / 600.
- **Spacing:** 4 px scale (4–48). Radii 4 / 8 / 12 / pill; two soft shadows.
- **Layout:** sticky 56 px header (brand, nav, API status) over a centred
  1200 px content column.

**Components** (`src/components/`):

- `AppShell`, `Card`, `Pill`, `BlameLegend`;
- `ApiStatus`, which polls `GET /health` every 30 s;
- `Loading` (skeleton; respects `prefers-reduced-motion`) and `ErrorState`
  (the message, a hint, optional Retry).

Light theme only in v1.

---

## 3. API client (CT-3.3.3)

`src/api/client.js`: `createApiClient({ baseURL, apiKey, timeoutMs, http })`
returns one method per backend endpoint:

| Method | Endpoint |
|---|---|
| `health()` | `GET /health` |
| `listRuns({status, injected_failure_type, limit, offset})` | `GET /runs` |
| `getRun(runId)` | `GET /runs/{id}` |
| `createRun(body)` | `POST /runs` |
| `replayRun(runId, body)` | `POST /runs/{id}/replay` |
| `listReplays(runId, params)` · `getReplay(runId, batchId)` | `GET /runs/{id}/replays[/{batch}]` |
| `explainRun(runId, body)` | `POST /runs/{id}/explain` |
| `listExplanations(runId, params)` · `getExplanation(runId, id)` | `GET /runs/{id}/explanations[/{id}]` |

- **Response bodies are returned unchanged** (snake_case, as in
  `CausalTrace_Replay_CLI_and_API.md`).
- **IDs are URL-encoded and required.**
- **Every method takes an optional `{ signal }`** for cancellation.
- **Timeouts:** 30 s by default. `createRun`, `replayRun` and `explainRun`
  get 10 minutes, because the LLM corrector and LLM explanations can take
  that long.
- **Errors** are thrown as `ApiError` with a `kind`, plus `status`, the
  API's `detail` as `message`, `method` and `url`:

  | kind | cause |
  |---|---|
  | `network` / `timeout` / `cancelled` | no response |
  | `auth` | 401 / 403 |
  | `not_found` | 404 |
  | `conflict` | 409, e.g. explaining a run that was never replayed |
  | `validation` | 422; FastAPI's field errors flattened to one readable line |
  | `unavailable` | 503: `API_KEYS` / `GEMINI_API_KEY` missing, or the model is overloaded |
  | `server` / `http` | other status codes |

  `errorHint(error)` adds what the user should do, e.g. "set VITE_API_KEY
  …" for `auth`.

**Configuration** (`src/api/config.js`, from `dashboard/.env.local`):
`VITE_API_BASE_URL` (default `/api`) and `VITE_API_KEY` (sent as
`X-API-Key`). The Vite dev server proxies `/api` → `http://localhost:8000`
(`VITE_API_PROXY_TARGET` to change it), so the browser stays on one origin
and the FastAPI app needs no CORS middleware. Packaging the dashboard in
Docker is `CT-3.6.1`.

**In components:**

- `<ApiProvider>` supplies one client; pass `client` to inject a fake.
- `useApi()` returns it.
- `useRequest(key, (api, {signal}) => api.getRun(id, {signal}))` returns
  `{data, error, loading, reload}`:
  - re-fetches when `key` changes, and aborts the stale request on change or
    unmount;
  - keeps the previous data while reloading;
  - never sets state synchronously inside an effect, which keeps it clean
    under the React Compiler lint rules.

---

## 4. Screen 1: trace list (CT-3.4)

![filtered trace list](images/dashboard/trace-list-filtered.png)

**Table (3.4.1).** Columns:

- run (short id, a link; full id on hover);
- test case name, or "ad hoc";
- outcome (✓ Correct / ✕ Wrong / ○ Not checked);
- run status (● Completed / ! Pipeline error / …);
- injected failure;
- **started** (local time) and **duration** (right-aligned, tabular figures, "< 1 ms" for the toy pipeline);
- created by.

It shows 25 rows a page, with "26–50 of 60" and Previous / Next.

**Opening a run (3.4.2).**

- Clicking anywhere on a row opens `/runs/:runId`, client-side.
- Cmd/Ctrl-click opens it in a new tab.
- The run id is a real link, so keyboard users can Tab to it and press Enter.
- Back returns to the same filtered, sorted page.

**Filtering and sorting (3.4.3).**

Filters, in one row above the table:

- **Outcome:** All / ✕ Wrong / ✓ Correct;
- **Status:** run status;
- **Injected failure:** any of the five types;
- **From / To:** local calendar days, both inclusive;
- **Clear filters (n)**.

Clicking the **Started** or **Duration** header sorts by it: the same header
flips the order, and a new column starts descending. The header shows
▲/▼ and sets `aria-sort`; runs without a duration sort last.

**All of it is server-side and lives in the URL:**

- **Link:** `/?outcome=wrong&failure=stale_retrieval&from=2026-12-01&sort=duration_ms&order=asc&page=2`
  can be bookmarked or shared, and the back button undoes a filter change.
- **Code:** `src/lib/runQuery.js` (pure, tested) converts
  URL ⇄ state ⇄ API parameters.
- **Bad values:** invalid URL values fall back to defaults, and an inverted
  date range drops its end.
- **Page reset:** a filter change goes back to page 1.

**States:**

- skeleton rows on first load; the previous page stays visible (dimmed,
  `aria-busy`) while the next one loads;
- "No runs match these filters" with a Clear button;
- "No runs on page N" for a stale page number;
- "No runs yet" with the command to create one;
- an error with Retry and a hint;
- a **Refresh** button for runs created elsewhere.

**Backend: `GET /runs` additions** (all optional; the defaults keep the
original newest-first behaviour):

| Parameter | Meaning |
|---|---|
| `is_correct=true\|false` | outcome |
| `started_from` / `started_to` | ISO datetimes; from inclusive, to exclusive; no offset → UTC. `from >= to` → 422. The dashboard sends local midnights, with `to` = the day after the chosen end day |
| `sort=started_at\|duration_ms` | default `started_at` |
| `order=desc\|asc` | default `desc`; missing durations last, ties newest first then `run_id` |

Every item (and `GET /runs/{id}`) now carries `test_case_name`, joined from
`test_cases` (null for ad-hoc runs). Tests: `tests/test_api.py` (CT-3.4.3
section), which puts its runs in January 2001 so assertions are exact on
any database.

---

## 5. Verification

| What | How |
|---|---|
| Unit (36 tests) | `npm test`: route matching, encoding and round-trips; every client endpoint's method/URL/params/timeouts; error mapping for every kind incl. 422 flattening; token values, contrast and CSS↔JS agreement; formatting; trace-list URL ⇄ state ⇄ API params (defaults, invalid values, inclusive end day across month ends) |
| Backend | `tests/test_api.py`: invalid sort/date params → 422 (no DB); outcome filter, date range bounds, both sorts incl. missing durations, filters + sort + pagination together, `test_case_name` in list and detail (Postgres) |
| Lint | `npm run lint` (CI). Authored offline against ESLint's full core-recommended rule set; the react-hooks / react-refresh plugins run in CI |
| Browser | During development the app was bundled (React 19.2.8) and driven in headless Chromium against a mock API, with no console errors under StrictMode. Scaffold: client-side navigation without a page reload, back/forward, deep link, 404 run, unknown route, API down (status pill + hint), `X-API-Key` on every authenticated request. Trace list (60 mock runs): default order, both sorts both ways, every filter, the date range sent as local midnights with an exclusive end, page reset on filter change, back undoing a filter, deep links restoring the controls, both empty states, pagination, row click and keyboard opening Screen 2 and back returning to the same page. Screenshots above. |

Manual check against the real API: start it and the dashboard (README), then
open `/`. You should see "● API connected" and your runs; click one.

---

## 6. Open items → schedule

| Item | Where |
|---|---|
| Show each run's root cause / predicted failure type in the list (needs the latest replay batch per run in `GET /runs`) | after `CT-3.5` |
| D3 flow bar coloured with `blameColor`, root-cause card with explanation + citations, "Replay with fix" | `CT-3.5` |
| Dark theme (its own validated steps, not an automatic flip) | later |
| Docker service for the dashboard | `CT-3.6.1` |
| Component tests (would add vitest + testing-library; needs a lockfile update) | when screens have logic worth it |
