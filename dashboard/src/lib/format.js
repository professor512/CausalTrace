// Display formatting shared by all screens (pure; format.test.js).

export function formatDuration(ms) {
  if (ms === null || ms === undefined || !Number.isFinite(Number(ms))) return '—'
  const v = Number(ms)
  if (v < 1) return '< 1 ms' // the toy pipeline often finishes within a millisecond
  if (v < 1000) return `${Math.round(v)} ms`
  if (v < 60_000) return `${(v / 1000).toFixed(1)} s`
  const min = Math.floor(v / 60_000)
  const sec = Math.round((v % 60_000) / 1000)
  return sec ? `${min} min ${sec} s` : `${min} min`
}

// "2026-12-06 20:11:05" in the viewer's time zone (or `timeZone`).
export function formatTimestamp(iso, { timeZone } = {}) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  return new Intl.DateTimeFormat('sv-SE', {
    timeZone,
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit',
    hour12: false,
  }).format(d)
}

export function shortId(id) {
  return id ? String(id).slice(0, 8) : '—'
}

export function formatPercent(fraction, digits = 0) {
  if (fraction === null || fraction === undefined || !Number.isFinite(Number(fraction))) return '—'
  const pct = 100 * Number(fraction)
  // CT-4.5.2: with many agents a small non-zero share rounded to "0%" while its
  // box took the first blame color; say "<1%" so the text and the color agree.
  const floor = 10 ** -digits
  if (pct > 0 && Number(pct.toFixed(digits)) === 0) return `<${floor.toFixed(digits)}%`
  return `${pct.toFixed(digits)}%`
}

// Run correctness -> pill tone + label (status colors never carry meaning alone).
export function correctness(isCorrect) {
  if (isCorrect === true) return { tone: 'success', icon: '✓', label: 'Correct answer' }
  if (isCorrect === false) return { tone: 'danger', icon: '✕', label: 'Wrong answer' }
  return { tone: 'neutral', icon: '○', label: 'Not checked' }
}

export function runStatus(status) {
  switch (status) {
    case 'completed':
      return { tone: 'neutral', icon: '●', label: 'Completed' }
    case 'running':
      return { tone: 'info', icon: '◐', label: 'Running' }
    case 'pending':
      return { tone: 'info', icon: '○', label: 'Pending' }
    case 'failed':
      return { tone: 'danger', icon: '!', label: 'Pipeline error' }
    default:
      return { tone: 'neutral', icon: '?', label: status || 'Unknown' }
  }
}

// Failure-type labels, as in classifier/taxonomy.py titles.
const FAILURE_LABELS = {
  hallucinated_tool_arg: 'Hallucinated tool argument',
  schema_mismatch: 'Schema mismatch',
  stale_retrieval: 'Stale retrieval',
  context_truncation: 'Context truncation',
  other: 'Other',
}
export function failureLabel(type) {
  if (!type) return '—'
  return FAILURE_LABELS[type] ?? type
}

// "Showing 26–29 of 29"
export function rangeLabel(offset, count, total) {
  if (!total || !count) return `0 of ${total || 0}`
  return `${offset + 1}–${offset + count} of ${total}`
}

// Test-case column: seed case name, "chat feedback" for a run judged on the
// chat page (its case is user-feedback-<run_id>, CT-5.6.1), else "ad hoc".
export function testCaseLabel(name) {
  if (!name) return 'ad hoc'
  if (name.startsWith('user-feedback-')) return 'chat feedback'
  return name
}
