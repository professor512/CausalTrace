// Data fetching for screens (CT-3.3.3).
//
//   const { data, error, loading, reload } = useRequest(
//     `run:${runId}`,                                   // cache key; null = don't fetch
//     (api, { signal }) => api.getRun(runId, { signal }),
//   )
//
// Re-fetches when the key changes; aborts the in-flight request when the key
// changes or the component unmounts; `reload()` fetches again. While a reload
// is in flight, `data` keeps the previous result (no flash of empty UI).
// Errors are ApiError (src/api/client.js); cancellations are swallowed.
//
// State is only set from the promise callbacks, never synchronously inside
// the effect, and `loading` is derived (state.key !== current request key).
import { useCallback, useEffect, useRef, useState } from 'react'
import { useApi } from './context.js'

export function useRequest(key, fetcher) {
  const api = useApi()
  const [state, setState] = useState({ key: null, base: null, data: undefined, error: null })
  const [nonce, setNonce] = useState(0)
  const fetcherRef = useRef(fetcher)

  useEffect(() => {
    fetcherRef.current = fetcher
  })

  const requestKey = key === null || key === undefined ? null : `${key}#${nonce}`

  useEffect(() => {
    if (requestKey === null) return undefined
    const controller = new AbortController()
    let live = true
    Promise.resolve()
      .then(() => fetcherRef.current(api, { signal: controller.signal }))
      .then(
        (data) => {
          if (live) setState({ key: requestKey, base: key, data, error: null })
        },
        (error) => {
          if (live && error?.kind !== 'cancelled') {
            setState({ key: requestKey, base: key, data: undefined, error })
          }
        },
      )
    return () => {
      live = false
      controller.abort()
    }
  }, [api, key, requestKey])

  const reload = useCallback(() => setNonce((n) => n + 1), [])
  const settled = state.key === requestKey
  const sameResource = state.base === key
  return {
    data: sameResource ? state.data : undefined,
    error: settled ? state.error : null,
    loading: requestKey !== null && !settled,
    reload,
  }
}
