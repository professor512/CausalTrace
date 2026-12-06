import { useEffect, useState } from 'react'
import { useApi } from '../api/context.js'
import Pill from './Pill.jsx'

const POLL_MS = 30_000

// Header badge: is the FastAPI backend reachable? Polls GET /health.
export default function ApiStatus() {
  const api = useApi()
  const [status, setStatus] = useState('checking')

  useEffect(() => {
    const controller = new AbortController()
    const check = () =>
      api.health({ signal: controller.signal }).then(
        () => setStatus('up'),
        (err) => {
          if (err?.kind !== 'cancelled') setStatus('down')
        },
      )
    const first = setTimeout(check, 0)
    const timer = setInterval(check, POLL_MS)
    return () => {
      clearTimeout(first)
      clearInterval(timer)
      controller.abort()
    }
  }, [api])

  if (status === 'up') return <Pill tone="success" icon="●">API connected</Pill>
  if (status === 'down') return <Pill tone="danger" icon="●" title="GET /health failed">API unreachable</Pill>
  return <Pill tone="neutral" icon="○">Checking API</Pill>
}
