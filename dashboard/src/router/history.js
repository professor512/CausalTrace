// Browser-history bindings for the router (CT-3.3.1).
//
//   const { pathname, search } = useLocation()   // re-renders on navigation
//   navigate('/runs/123')                        // pushState + notify
//   navigate('/', { replace: true })
//
// useSyncExternalStore subscribes to `popstate` (back/forward) and to our
// own NAVIGATE_EVENT (pushState doesn't fire popstate).
import { useSyncExternalStore } from 'react'

export const NAVIGATE_EVENT = 'ct:navigate'

function subscribe(onChange) {
  window.addEventListener('popstate', onChange)
  window.addEventListener(NAVIGATE_EVENT, onChange)
  return () => {
    window.removeEventListener('popstate', onChange)
    window.removeEventListener(NAVIGATE_EVENT, onChange)
  }
}

function snapshot() {
  return window.location.pathname + window.location.search
}

export function useLocation() {
  const href = useSyncExternalStore(subscribe, snapshot, () => '/')
  const q = href.indexOf('?')
  return q === -1
    ? { pathname: href, search: '' }
    : { pathname: href.slice(0, q), search: href.slice(q) }
}

export function navigate(to, { replace = false } = {}) {
  if (to === snapshot()) return
  if (replace) window.history.replaceState(null, '', to)
  else window.history.pushState(null, '', to)
  window.dispatchEvent(new Event(NAVIGATE_EVENT))
  window.scrollTo(0, 0)
}
