# CausalTrace dashboard

React 19 + Vite front end for CausalTrace. Design notes: [`docs/CausalTrace_Dashboard.md`](../docs/CausalTrace_Dashboard.md).

## Run it

**Just using it:** `docker compose up -d --build --wait` from the repo root
serves a production build at http://localhost:8080. There nginx proxies
`/api/*` and adds the key itself (`DASHBOARD_API_KEY`), so no `.env.local`
is needed ([`Dockerfile`](./Dockerfile), [`nginx/default.conf.template`](./nginx/default.conf.template),
`docs/DOCKER_GUIDE.md` §3).

**Working on it** (hot reload):

```bash
# 1. the API on http://localhost:8000 (repo root), either
docker compose up -d                     # the whole stack (the dashboard container at :8080 can stay up)
# or, with your venv: docker compose up -d postgres && uvicorn api.main:app --reload

# 2. the dashboard
cd dashboard
npm install
cp .env.example .env.local               # VITE_API_KEY = a key from API_KEYS in the root .env
                                         # (root .env.example: dev:dev-secret-change-me -> dev-secret-change-me)
npm run dev                              # http://localhost:5173
```

The dev server proxies `/api/*` to `http://localhost:8000` (strip `/api`), so
the browser talks to one origin and the API needs no CORS setup. To point the
proxy elsewhere, set `VITE_API_PROXY_TARGET` in `.env.local`.

`VITE_*` values are compiled into the browser bundle: fine for this local
tool, but don't deploy a build that contains a real key. The Docker image is
built without one (`.dockerignore` keeps `.env.local` out of the build).

## Scripts

| | |
|---|---|
| `npm run dev` | dev server with hot reload |
| `npm run build` | production build to `dist/` |
| `npm run lint` | ESLint (core + react-hooks + react-refresh) |
| `npm test` | unit tests: every `src/**/*.test.js`, Node's built-in runner |

## Layout

```
src/
  main.jsx            entry: tokens.css + base.css, <ApiProvider>, <App>
  App.jsx             picks the page for the current URL
  routes.js           route table + path builders (paths.run(id))
  router/             dependency-free router: match.js (pure), history.js (useLocation, navigate), Link.jsx
  api/                client.js (axios, one method per endpoint, ApiError), config.js,
                      ApiProvider.jsx + context.js (useApi), useRequest.js (fetch hook), useAction.js (buttons)
  theme/              tokens.css (CSS variables), tokens.js (same values for D3), base.css
  components/         AppShell, ApiStatus, Card, Pill, BlameLegend, States (Loading, ErrorState),
                      RunsTable, FilterBar, Pagination (Screen 1),
                      FlowBar, BlameTable, RootCauseCard (Screen 2),
                      AgentDrilldown (Screen 3 sections), JsonView (JSON with highlighted paths)
  pages/              RunListPage (/), RunDetailPage (/runs/:runId), AgentPage (/runs/:runId/agents/:role),
                      ChatPage (/chat, "Try it"), NotFoundPage
  lib/format.js       durations, timestamps, ids, status and failure-type labels
  lib/runQuery.js     trace-list filters/sort/page: URL <-> state <-> GET /runs params
  lib/dagLayout.js    left-to-right DAG layout for the flow bar
  lib/flow.js         Screen 2 view model: trace nodes + replay batch -> colours, labels, verdict
  lib/drilldown.js    Screen 3 helpers: JSON lines with highlights, ?batch= / ?agent= URL state, labels
  lib/chat.js         chat page view model: chips, request bodies, feedback, turn phases, sessionStorage
```
