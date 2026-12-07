// Screen 3 helpers (CT-4.1): pure, tested in drilldown.test.js.
import { formatPercent } from './format.js'

// GET /runs/{id}/agents/{role} `status` -> pill
export const STATUS_INFO = {
  not_replayed: { tone: 'neutral', icon: '○', label: 'Not replayed yet' },
  not_tested: { tone: 'neutral', icon: '○', label: 'Not in this replay' },
  correction_failed: { tone: 'warning', icon: '!', label: 'Correction failed' },
  unchanged: { tone: 'success', icon: '✓', label: 'Nothing to correct' },
  blamed: { tone: 'danger', icon: '✕', label: 'Blamed' },
  changed_not_blamed: { tone: 'neutral', icon: '≈', label: 'Changed, not blamed' },
}
export const statusInfo = (status) => STATUS_INFO[status] ?? { tone: 'neutral', icon: '?', label: status ?? '—' }

// propagation step status -> pill
export const STEP_INFO = {
  changed: { tone: 'warning', icon: '↻', label: 'output changes' },
  unchanged: { tone: 'neutral', icon: '=', label: 'same output' },
  skipped: { tone: 'neutral', icon: '⤼', label: 'does not run' },
  added: { tone: 'info', icon: '+', label: 'runs only in the replay' },
}

export function blameText(blame) {
  return blame === null || blame === undefined ? 'not replayed' : formatPercent(blame)
}

// ---- URL state (CT-4.1.7) --------------------------------------------------
// Screen 3 keeps the replay batch Screen 2 showed (?batch=); Screen 2 keeps the
// agent you came back from selected (?agent=).
function param(search, name) {
  const value = new URLSearchParams(search || '').get(name)
  return value && value.trim() ? value.trim() : null
}
export const parseAgentSearch = (search) => ({ batch: param(search, 'batch') })
export const parseRunSearch = (search) => ({ agent: param(search, 'agent') })
export function toSearch(params) {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params ?? {})) if (v) q.set(k, v)
  const s = q.toString()
  return s ? `?${s}` : ''
}

// ---- JSON with highlighted paths --------------------------------------------
// Paths use the backend's diff notation: object keys joined by '.', arrays
// compared as whole values (drilldown/diff.py).
export function marksFromDiff(diff) {
  return new Map((diff ?? []).map((d) => [d.path, d.kind]))
}

// value -> lines to render: { depth, key, text, path, mark, comma }.
// A mark on a path covers everything inside it. Short arrays stay on one line.
export function jsonLines(value, marks = new Map(), { inlineWidth = 72 } = {}) {
  const lines = []
  const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v)

  function walk(v, key, path, depth, comma, inherited) {
    const mark = marks.get(path) ?? inherited ?? null
    if (isObject(v) && Object.keys(v).length > 0) {
      const keys = Object.keys(v)
      lines.push({ depth, key, text: '{', path, mark, comma: false })
      keys.forEach((k, i) => walk(v[k], k, path ? `${path}.${k}` : k, depth + 1, i < keys.length - 1, mark))
      lines.push({ depth, key: null, text: '}', path, mark, comma })
      return
    }
    if (Array.isArray(v) && v.length > 0) {
      const inline = JSON.stringify(v)
      if (inline.length <= inlineWidth) {
        lines.push({ depth, key, text: inline, path, mark, comma })
        return
      }
      lines.push({ depth, key, text: '[', path, mark, comma: false })
      v.forEach((item, i) => {
        lines.push({ depth: depth + 1, key: null, text: JSON.stringify(item), path, mark, comma: i < v.length - 1 })
      })
      lines.push({ depth, key: null, text: ']', path, mark, comma })
      return
    }
    lines.push({ depth, key, text: JSON.stringify(v === undefined ? null : v), path, mark, comma })
  }
  walk(value, null, '', 0, false, null)
  return lines
}

// One-line display of a recorded value (evidence chips, change rows).
export function showValue(value, max = 60) {
  if (value === null || value === undefined) return 'null'
  const text = typeof value === 'string' ? `'${value}'` : JSON.stringify(value)
  return text.length > max ? `${text.slice(0, max - 1)}…` : text
}
