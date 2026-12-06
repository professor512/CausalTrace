// Path matching for the dashboard's router (CT-3.3.1).
//
// Pure functions, no React, no browser APIs, so they are unit-tested with
// `node --test` (match.test.js). Patterns use `:name` segments:
//
//   matchPath('/runs/:runId', '/runs/8b95...')  -> { runId: '8b95...' }
//   buildPath('/runs/:runId', { runId: 'a b' }) -> '/runs/a%20b'
//
// A dependency-free router is enough for the dashboard's handful of screens
// (`/`, `/runs/:id`, later `/runs/:id/agents/:role`), and keeps package-lock.json
// unchanged. Swapping in react-router later only touches src/router/.

const PARAM = /^:([A-Za-z_][A-Za-z0-9_]*)$/

function segments(path) {
  return path.split('/').filter(Boolean)
}

export function matchPath(pattern, pathname) {
  const want = segments(pattern)
  const have = segments(pathname)
  if (want.length !== have.length) return null
  const params = {}
  for (let i = 0; i < want.length; i += 1) {
    const m = PARAM.exec(want[i])
    if (m) {
      let value
      try {
        value = decodeURIComponent(have[i])
      } catch {
        return null // malformed escape: not a match
      }
      params[m[1]] = value
    } else if (want[i] !== have[i]) {
      return null
    }
  }
  return params
}

// routes: [{ name, path }] in priority order -> { route, params } or null
export function resolve(routes, pathname) {
  for (const route of routes) {
    const params = matchPath(route.path, pathname)
    if (params) return { route, params }
  }
  return null
}

export function buildPath(pattern, params = {}) {
  const parts = segments(pattern).map((seg) => {
    const m = PARAM.exec(seg)
    if (!m) return seg
    const value = params[m[1]]
    if (value === undefined || value === null || value === '') {
      throw new Error(`buildPath: missing parameter "${m[1]}" for ${pattern}`)
    }
    return encodeURIComponent(String(value))
  })
  return '/' + parts.join('/')
}

// true for clicks the browser should handle itself (new tab, download, ...)
export function isModifiedClick(event) {
  return Boolean(
    event.defaultPrevented ||
      event.button !== 0 ||
      event.metaKey ||
      event.altKey ||
      event.ctrlKey ||
      event.shiftKey,
  )
}
