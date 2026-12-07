// Trace-list state <-> URL query string <-> GET /runs parameters (CT-3.4.3).
//
// The list's filters, sort and page live in the URL (?outcome=wrong&sort=duration_ms...)
// so a filtered view can be bookmarked or shared and the back button undoes
// a filter change. Pure functions: runQuery.test.js.
//
//   parseListQuery(location.search)  -> state (unknown/invalid values -> defaults)
//   toListSearch(state)              -> "?outcome=wrong&page=2" (defaults omitted)
//   toApiParams(state)               -> { is_correct: false, started_from: ISO, ... }

export const PAGE_SIZE = 25

export const OUTCOMES = ['all', 'wrong', 'correct']
export const RUN_STATUSES = ['all', 'completed', 'failed', 'running', 'pending']
export const FAILURE_TYPES = [
  'all', 'hallucinated_tool_arg', 'schema_mismatch', 'stale_retrieval', 'context_truncation', 'other',
]
export const SORT_FIELDS = ['started_at', 'duration_ms']
export const ORDERS = ['desc', 'asc']

export const DEFAULT_LIST_STATE = Object.freeze({
  outcome: 'all',
  status: 'all',
  failure: 'all',
  from: '', // YYYY-MM-DD, local day, inclusive
  to: '', // YYYY-MM-DD, local day, inclusive
  sort: 'started_at',
  order: 'desc',
  page: 1,
})

const DATE = /^\d{4}-\d{2}-\d{2}$/

function validDate(value) {
  if (!DATE.test(value || '')) return ''
  const [y, m, d] = value.split('-').map(Number)
  const dt = new Date(y, m - 1, d)
  return dt.getFullYear() === y && dt.getMonth() === m - 1 && dt.getDate() === d ? value : ''
}

function oneOf(value, allowed, fallback) {
  return allowed.includes(value) ? value : fallback
}

export function parseListQuery(search) {
  const q = new URLSearchParams(search || '')
  const page = Number.parseInt(q.get('page') || '1', 10)
  const state = {
    outcome: oneOf(q.get('outcome'), OUTCOMES, 'all'),
    status: oneOf(q.get('status'), RUN_STATUSES, 'all'),
    failure: oneOf(q.get('failure'), FAILURE_TYPES, 'all'),
    from: validDate(q.get('from')),
    to: validDate(q.get('to')),
    sort: oneOf(q.get('sort'), SORT_FIELDS, 'started_at'),
    order: oneOf(q.get('order'), ORDERS, 'desc'),
    page: Number.isFinite(page) && page >= 1 ? page : 1,
  }
  if (state.from && state.to && state.from > state.to) state.to = '' // inverted range: drop the end
  return state
}

export function toListSearch(state) {
  const q = new URLSearchParams()
  for (const key of Object.keys(DEFAULT_LIST_STATE)) {
    const value = state[key] ?? DEFAULT_LIST_STATE[key]
    if (value !== DEFAULT_LIST_STATE[key] && value !== '') q.set(key, String(value))
  }
  const s = q.toString()
  return s ? `?${s}` : ''
}

// Start of a local calendar day as an ISO instant (UTC).
function localDayStart(ymd, addDays = 0) {
  const [y, m, d] = ymd.split('-').map(Number)
  return new Date(y, m - 1, d + addDays).toISOString()
}

export function toApiParams(state, pageSize = PAGE_SIZE) {
  const s = { ...DEFAULT_LIST_STATE, ...state }
  const params = {
    sort: s.sort,
    order: s.order,
    limit: pageSize,
    offset: (Math.max(1, s.page) - 1) * pageSize,
  }
  if (s.outcome !== 'all') params.is_correct = s.outcome === 'correct'
  if (s.status !== 'all') params.status = s.status
  if (s.failure !== 'all') params.injected_failure_type = s.failure
  if (s.from) params.started_from = localDayStart(s.from)
  if (s.to) params.started_to = localDayStart(s.to, 1) // inclusive end day -> exclusive next midnight
  return params
}

// A filter change goes back to page 1; sorting/paging keep the filters.
export function withFilter(state, changes) {
  return { ...state, ...changes, page: 1 }
}

// Clicking a column header: same column flips the order; a new column starts
// newest/longest first.
export function toggleSort(state, field) {
  if (state.sort === field) return { ...state, order: state.order === 'desc' ? 'asc' : 'desc', page: 1 }
  return { ...state, sort: field, order: 'desc', page: 1 }
}

export function activeFilterCount(state) {
  return ['outcome', 'status', 'failure', 'from', 'to'].filter(
    (k) => state[k] !== DEFAULT_LIST_STATE[k] && state[k] !== '',
  ).length
}

export function pageCount(total, pageSize = PAGE_SIZE) {
  return Math.max(1, Math.ceil((total || 0) / pageSize))
}
