// Chat page view model (CT-5.6.3): the user asks the pipeline a question,
// judges the answer, and CausalTrace finds which agent caused a wrong one.
// Pure: chat.test.js. ChatPage only renders what this returns.
import { failureLabel } from './format.js'

// Pipeline order, used only for the "running" animation before the trace
// exists; once the run is back the flow bar shows the real recorded nodes.
export const PIPELINE_STAGES = ['planner', 'retriever', 'tool_caller', 'critic', 'executor']

export const INJECTABLE = ['stale_retrieval', 'hallucinated_tool_arg', 'schema_mismatch', 'context_truncation']

// Each injection only bites on a query that reaches the hooked agent
// (api/services.py INJECTION_KWARGS); say which.
const INJECTION_HINTS = {
  stale_retrieval: 'return-eligibility questions, e.g. “Can I return order #1055, headphones bought 20 days ago?”',
  hallucinated_tool_arg: 'order-status questions, e.g. “Where’s my order #1042?”',
  schema_mismatch: 'refund requests, e.g. “Refund order #1042, I already confirmed eligibility.”',
  context_truncation: 'return-eligibility questions, e.g. “Can I return order #1042, a blender bought 10 days ago?”',
}
export const injectionHint = (type) => (type ? INJECTION_HINTS[type] ?? null : null)

// Turn ids: unique within the tab and across reloads (turns restored from
// sessionStorage keep theirs). Outside components, so render stays pure.
let turnCounter = 0
export function newTurnId(now = Date.now()) {
  turnCounter += 1
  return `t${now.toString(36)}-${turnCounter}`
}

export const FEEDBACK_PREFIX = 'user-feedback-'
export const isFeedbackCase = (name) => typeof name === 'string' && name.startsWith(FEEDBACK_PREFIX)

// GET /test-cases items -> suggestion chips; golden cases first, then injected.
export function presetChips(testCases) {
  return [...(testCases ?? [])]
    .filter((c) => !isFeedbackCase(c.name))
    .sort((a, b) => (a.failure_type ? 1 : 0) - (b.failure_type ? 1 : 0) || a.name.localeCompare(b.name))
    .map((c) => ({
      name: c.name,
      query: c.query,
      failureType: c.failure_type ?? null,
      tag: c.failure_type ? failureLabel(c.failure_type) : 'golden',
    }))
}

// The request body for POST /runs from what the user picked.
export function runRequest({ query, preset, failureType, useLlm }) {
  if (preset) return { test_case_name: preset.name, use_llm: Boolean(useLlm) }
  const body = { query: (query ?? '').trim(), use_llm: Boolean(useLlm) }
  if (failureType) body.injected_failure_type = failureType
  return body
}

// The text shown in the assistant bubble.
export function answerOf(run) {
  if (!run) return null
  const out = run.final_output ?? {}
  if (typeof out.response_text === 'string' && out.response_text) return out.response_text
  if (out.confirmation) return `Refund confirmation: ${JSON.stringify(out.confirmation)}`
  if (out.error) return out.error
  return '(no answer)'
}

// Validates the "what should it have said?" form -> POST /runs/{id}/feedback body.
export function feedbackRequest({ verdict, expected, match = 'exact' }) {
  if (verdict === 'correct') return { body: { verdict: 'correct' }, error: null }
  const text = (expected ?? '').trim()
  if (!text) return { body: null, error: 'Type what the answer should have been.' }
  if (text.length > 500) return { body: null, error: 'Keep the expected answer under 500 characters.' }
  return { body: { verdict: 'wrong', expected_answer: text, match: match === 'contains' ? 'contains' : 'exact' }, error: null }
}

// Where one chat turn is, which decides what its bubble offers next.
//   running   pipeline call in flight
//   error     the run could not be created
//   judge     answer shown, correctness unknown -> 👍 / 👎
//   correcting  the user is typing the expected answer
//   correct   is_correct === true (nothing to attribute)
//   wrong     is_correct === false -> "Find root cause"
//   replaying replay in flight
//   replayed  blame available
export function turnPhase(turn) {
  if (turn.busy === 'run') return 'running'
  if (!turn.run) return 'error'
  if (turn.busy === 'replay') return 'replaying'
  if (turn.batch) return 'replayed'
  if (turn.correcting) return 'correcting' // also when changing earlier feedback
  if (turn.run.is_correct === true) return 'correct'
  if (turn.run.is_correct === false) return 'wrong'
  return 'judge'
}

// Top blamed agents of a replay batch, highest first (for the chat summary).
export function topBlame(batch, limit = 3) {
  return [...(batch?.nodes ?? [])]
    .filter((n) => (n.blame ?? 0) > 0)
    .sort((a, b) => b.blame - a.blame)
    .slice(0, limit)
    .map((n) => ({ role: n.agent_role, blame: n.blame, failureType: n.predicted_failure_type ?? null }))
}

// ---- persistence across client-side navigation / reloads -----------------
// The chat lives in sessionStorage so going to the run page and back keeps
// it. Storage can be missing or throw (private mode, tests): then it is
// simply not kept.
const STORAGE_KEY = 'causaltrace.chat.v1'
export const MAX_TURNS = 30

// A turn restored from storage can't still be waiting on a request.
export function restoreTurns(raw) {
  let parsed
  try {
    parsed = JSON.parse(raw ?? '[]')
  } catch {
    return []
  }
  if (!Array.isArray(parsed)) return []
  return parsed
    .filter((t) => t && typeof t === 'object' && typeof t.id === 'string' && typeof t.query === 'string')
    .slice(-MAX_TURNS)
    .map((t) => {
      const wasRunning = t.busy === 'run' && !t.run
      return {
        ...t,
        busy: null,
        error: wasRunning ? 'Interrupted: the page was reloaded before the answer came back.' : t.error ?? null,
      }
    })
}

export function loadTurns(storage = globalThis.sessionStorage) {
  try {
    return restoreTurns(storage?.getItem(STORAGE_KEY))
  } catch {
    return []
  }
}

export function saveTurns(turns, storage = globalThis.sessionStorage) {
  try {
    storage?.setItem(STORAGE_KEY, JSON.stringify(turns.slice(-MAX_TURNS)))
  } catch {
    // not kept; the chat still works
  }
}
