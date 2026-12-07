// Mutations from a button (CT-3.5.5): replay, explain.
//
//   const replay = useAction((api, body) => api.replayRun(runId, body))
//   <button disabled={replay.busy} onClick={() => replay.run({ corrector: 'reference' })}>
//   replay.error  // ApiError of the last attempt, or null
//
// `run` resolves to the result (undefined on failure) so the caller can
// refresh what depends on it. State changes only happen in the event
// handler / promise callbacks.
import { useCallback, useEffect, useRef, useState } from 'react'
import { useApi } from './context.js'

export function useAction(action) {
  const api = useApi()
  const actionRef = useRef(action)
  const [state, setState] = useState({ busy: false, error: null, data: null })

  useEffect(() => {
    actionRef.current = action
  })

  const run = useCallback(
    async (...args) => {
      setState({ busy: true, error: null, data: null })
      try {
        const data = await actionRef.current(api, ...args)
        setState({ busy: false, error: null, data })
        return data
      } catch (error) {
        setState({ busy: false, error, data: null })
        return undefined
      }
    },
    [api],
  )
  const reset = useCallback(() => setState({ busy: false, error: null, data: null }), [])
  return { ...state, run, reset }
}
