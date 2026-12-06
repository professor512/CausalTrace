import { errorHint } from '../api/client.js'

export function Loading({ lines = 3, label = 'Loading' }) {
  return (
    <div className="ct-stack" role="status" aria-label={label}>
      {Array.from({ length: lines }, (_, i) => (
        <div key={i} className="ct-skeleton" style={{ width: `${90 - i * 20}%` }} />
      ))}
    </div>
  )
}

export function ErrorState({ error, title = 'Something went wrong', onRetry }) {
  const hint = errorHint(error)
  return (
    <div className="ct-state ct-state--error" role="alert">
      <strong>{title}</strong>
      <p>{error?.message || String(error)}</p>
      {hint && <p className="ct-muted ct-small">{hint}</p>}
      {onRetry && (
        <div>
          <button type="button" className="ct-button" onClick={onRetry}>
            Retry
          </button>
        </div>
      )}
    </div>
  )
}
