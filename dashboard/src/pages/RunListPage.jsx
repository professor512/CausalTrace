import { useRequest } from '../api/useRequest.js'
import Card from '../components/Card.jsx'
import Pill from '../components/Pill.jsx'
import { ErrorState, Loading } from '../components/States.jsx'
import { correctness, formatTimestamp, shortId } from '../lib/format.js'
import Link from '../router/Link.jsx'
import { paths } from '../routes.js'

// Screen 1 placeholder (CT-3.3): proves routing + API wiring. The real trace
// list (table, filters, sorting) is CT-3.4.
export default function RunListPage() {
  const { data, error, loading, reload } = useRequest('runs:latest', (api, opts) =>
    api.listRuns({ limit: 5 }, opts),
  )

  return (
    <>
      <div className="ct-page-header">
        <h1>Runs</h1>
        <p className="ct-muted">Pipeline runs captured by the instrumentation layer.</p>
      </div>
      <Card title="Stored runs">
        {loading && !data && <Loading lines={2} label="Loading runs" />}
        {error && <ErrorState error={error} title="Could not load runs" onRetry={reload} />}
        {data && (
          <>
            <div className="ct-row" style={{ alignItems: 'baseline' }}>
              <span className="ct-hero-number">{data.total}</span>
              <span className="ct-muted">run{data.total === 1 ? '' : 's'} in the database</span>
            </div>
            {data.items.length > 0 ? (
              <ul className="ct-stack" style={{ listStyle: 'none', padding: 0, margin: 0 }} aria-label="Latest runs">
                {data.items.map((run) => {
                  const c = correctness(run.is_correct)
                  return (
                    <li key={run.run_id} className="ct-row">
                      <Link to={paths.run(run.run_id)} className="ct-mono">
                        {shortId(run.run_id)}
                      </Link>
                      <span className="ct-muted ct-small">{formatTimestamp(run.started_at)}</span>
                      <Pill tone={c.tone} icon={c.icon}>
                        {c.label}
                      </Pill>
                    </li>
                  )
                })}
              </ul>
            ) : (
              <p className="ct-muted">
                No runs yet. Create one with <code>python scripts/replay_run.py --new-run injected-stale-retrieval-1</code>.
              </p>
            )}
          </>
        )}
        <p className="ct-muted ct-small">The full trace list with filters and sorting arrives in CT-3.4.</p>
      </Card>
    </>
  )
}
