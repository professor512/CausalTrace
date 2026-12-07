// CausalTrace API client (CT-3.3.3).
//
//   const api = createApiClient({ baseURL: '/api', apiKey: '...' })
//   const { items, total } = await api.listRuns({ limit: 20 })
//   const batch = await api.replayRun(runId, { corrector: 'reference' })
//
// One method per backend endpoint (api/routes/runs.py + /health), returning
// the response body unchanged (snake_case, as documented in
// docs/CausalTrace_Replay_CLI_and_API.md). Every failure is thrown as an
// ApiError with a `kind` the UI can branch on and a human `message` (FastAPI's
// `detail`). Every method takes an optional `{ signal }` (AbortController)
// as its last argument.
//
// `http` can be injected (tests pass a fake); by default it is an axios
// instance with the base URL, the X-API-Key header and a timeout.
import axios from 'axios'

export const DEFAULT_TIMEOUT_MS = 30_000
// replay with the LLM corrector and LLM explanations can take minutes
export const LONG_TIMEOUT_MS = 10 * 60_000

export const ERROR_KINDS = [
  'network', 'timeout', 'cancelled', 'auth', 'not_found', 'conflict',
  'validation', 'unavailable', 'server', 'http',
]

export class ApiError extends Error {
  constructor({ message, kind, status = null, detail = null, method = null, url = null }) {
    super(message)
    this.name = 'ApiError'
    this.kind = kind
    this.status = status
    this.detail = detail
    this.method = method
    this.url = url
  }
}

function detailMessage(detail) {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    // FastAPI 422: [{ loc: [...], msg: '...' }]
    return detail
      .map((d) => {
        const loc = Array.isArray(d?.loc) ? d.loc.filter((p) => p !== 'body').join('.') : ''
        return loc ? `${loc}: ${d?.msg}` : String(d?.msg ?? d)
      })
      .join('; ')
  }
  return null
}

// 502/504 come from a proxy in front of the API (nginx in the Docker stack,
// CT-3.6.1) when the API is down or too slow, so they read as network/timeout.
const KIND_BY_STATUS = {
  401: 'auth', 403: 'auth', 404: 'not_found', 409: 'conflict', 422: 'validation',
  502: 'network', 503: 'unavailable', 504: 'timeout',
}

export function toApiError(err) {
  if (err instanceof ApiError) return err
  const method = err?.config?.method?.toUpperCase?.() ?? null
  const url = err?.config?.url ?? null
  if (err?.code === 'ERR_CANCELED' || err?.name === 'CanceledError' || err?.name === 'AbortError') {
    return new ApiError({ message: 'Request cancelled', kind: 'cancelled', method, url })
  }
  const response = err?.response
  if (!response) {
    const timedOut = err?.code === 'ECONNABORTED' || err?.code === 'ETIMEDOUT'
    return new ApiError({
      message: timedOut ? 'The API took too long to answer' : 'Cannot reach the CausalTrace API',
      kind: timedOut ? 'timeout' : 'network',
      method,
      url,
    })
  }
  const status = response.status
  const detail = response.data?.detail ?? null
  const kind = KIND_BY_STATUS[status] ?? (status >= 500 ? 'server' : 'http')
  const message = detailMessage(detail) || `Request failed with status ${status}`
  return new ApiError({ message, kind, status, detail, method, url })
}

// What to tell the user about an error, beyond its message.
export function errorHint(error) {
  switch (error?.kind) {
    case 'network':
      return 'Is the API running? From the repo root: docker compose up -d (then docker compose logs api), or uvicorn api.main:app --reload for npm run dev.'
    case 'auth':
      return 'npm run dev: set VITE_API_KEY in dashboard/.env.local to a key from API_KEYS, then restart it. Docker: DASHBOARD_API_KEY must be one of the keys in API_KEYS (docker compose up -d after editing .env).'
    case 'unavailable':
      return 'A backend dependency is unavailable: API_KEYS or GEMINI_API_KEY not configured, the Gemini key rejected or its daily quota used up, or the model overloaded. Nothing was saved; retry later, or use the reference corrector / template explanation.'
    case 'timeout':
      return 'The request ran past its time budget and nothing was saved. Try again; LLM replays can take minutes when the model is slow or rate-limited.'
    default:
      return null
  }
}

function clean(params) {
  const out = {}
  for (const [k, v] of Object.entries(params ?? {})) {
    if (v !== undefined && v !== null && v !== '') out[k] = v
  }
  return out
}

const id = (value, what) => {
  if (value === undefined || value === null || value === '') throw new Error(`${what} is required`)
  return encodeURIComponent(String(value))
}

export function createApiClient({ baseURL = '/api', apiKey = '', timeoutMs = DEFAULT_TIMEOUT_MS, http } = {}) {
  const transport =
    http ??
    axios.create({
      baseURL,
      timeout: timeoutMs,
      headers: apiKey ? { 'X-API-Key': apiKey } : {},
    })

  async function request(config, { signal } = {}) {
    try {
      const response = await transport.request({ ...config, signal })
      return response.data
    } catch (err) {
      throw toApiError(err)
    }
  }
  const get = (url, params, opts) => request({ method: 'get', url, params: clean(params) }, opts)
  const post = (url, data, opts, extra = {}) => request({ method: 'post', url, data, ...extra }, opts)
  const long = { timeout: LONG_TIMEOUT_MS }

  return {
    // GET /health (unauthenticated liveness)
    health: (opts) => get('/health', undefined, opts),

    // runs (CT-1.4)
    listRuns: (params = {}, opts) => get('/runs', params, opts), // status, injected_failure_type, limit, offset
    getRun: (runId, opts) => get(`/runs/${id(runId, 'runId')}`, undefined, opts),
    createRun: (body, opts) => post('/runs', body, opts, long),
    // user feedback on an ad-hoc run (CT-5.6.1): { verdict, expected_answer?, match? }
    giveFeedback: (runId, body, opts) => post(`/runs/${id(runId, 'runId')}/feedback`, body, opts),

    // stored scenarios for the chat page's suggestion chips (CT-5.6.2)
    listTestCases: (params = {}, opts) => get('/test-cases', params, opts),

    // replay + blame (CT-2.4) and failure types (CT-3.1)
    replayRun: (runId, body = {}, opts) => post(`/runs/${id(runId, 'runId')}/replay`, body, opts, long),
    listReplays: (runId, params = {}, opts) => get(`/runs/${id(runId, 'runId')}/replays`, params, opts),
    getReplay: (runId, batchId, opts) =>
      get(`/runs/${id(runId, 'runId')}/replays/${id(batchId, 'replayBatchId')}`, undefined, opts),

    // explanations (CT-3.2)
    explainRun: (runId, body = {}, opts) => post(`/runs/${id(runId, 'runId')}/explain`, body, opts, long),
    listExplanations: (runId, params = {}, opts) => get(`/runs/${id(runId, 'runId')}/explanations`, params, opts),
    getExplanation: (runId, explanationId, opts) =>
      get(`/runs/${id(runId, 'runId')}/explanations/${id(explanationId, 'explanationId')}`, undefined, opts),

    // agent drill-down, Screen 3 (CT-4.1); replay_batch_id defaults to the newest
    getAgent: (runId, role, params = {}, opts) =>
      get(`/runs/${id(runId, 'runId')}/agents/${id(role, 'role')}`, params, opts),
  }
}
