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
  return `${(100 * Number(fraction)).toFixed(digits)}%`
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
