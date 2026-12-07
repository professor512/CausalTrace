import { useRequest } from '../api/useRequest.js'
import BlameLegend from '../components/BlameLegend.jsx'
import Card from '../components/Card.jsx'
import Pill from '../components/Pill.jsx'
import { ErrorState, Loading } from '../components/States.jsx'
import { correctness, formatDuration, formatTimestamp, runStatus } from '../lib/format.js'
import Link from '../router/Link.jsx'
import { paths } from '../routes.js'

// Screen 2 placeholder (CT-3.3): run header from GET /runs/{id}. The flow bar,
// blame coloring and root-cause card are CT-3.5.
export default function RunDetailPage({ runId }) {
  const { data: run, error, loading, reload } = useRequest(`run:${runId}`, (api, opts) =>
    api.getRun(runId, opts),
  )

  return (
    <>
      <div className="ct-page-header">
        <Link to={paths.runs()} className="ct-small">
          ← All runs
        </Link>
        <h1>
          Run <span className="ct-mono">{runId}</span>
        </h1>
      </div>

      {loading && !run && (
        <Card>
          <Loading label="Loading run" />
        </Card>
      )}
      {error && (
        <Card>
          <ErrorState
            error={error}
            title={error.kind === 'not_found' ? 'Run not found' : 'Could not load this run'}
            onRetry={error.kind === 'not_found' ? undefined : reload}
          />
        </Card>
      )}
      {run && <RunSummary run={run} />}
    </>
  )
}

function RunSummary({ run }) {
  const status = runStatus(run.status)
  const c = correctness(run.is_correct)
  const answer = run.final_output?.response_text
  return (
    <>
      <div className="ct-row">
        <Pill tone={status.tone} icon={status.icon}>
          {status.label}
        </Pill>
        <Pill tone={c.tone} icon={c.icon}>
          {c.label}
        </Pill>
        {run.injected_failure_type && (
          <Pill tone="warning" icon="⚑">
            Injected: {run.injected_failure_type}
          </Pill>
        )}
      </div>
      <Card title="Run">
        <dl className="ct-kv">
          <dt>Test case</dt>
          <dd>{run.test_case_name ?? 'ad hoc'}</dd>
          <dt>Started</dt>
          <dd>{formatTimestamp(run.started_at)}</dd>
          <dt>Duration</dt>
          <dd>{formatDuration(run.duration_ms)}</dd>
          <dt>Agents</dt>
          <dd>{run.nodes.map((n) => n.agent_role).join(' → ') || '—'}</dd>
          <dt>Created by</dt>
          <dd>{run.created_by}</dd>
          {answer && (
            <>
              <dt>Final answer</dt>
              <dd>“{answer}”</dd>
            </>
          )}
        </dl>
      </Card>
      <Card title="Flow bar">
        <p className="ct-muted">
          The agent flow bar colored by blame, and the root-cause card, arrive in CT-3.5. Blame scale:
        </p>
        <BlameLegend />
      </Card>
    </>
  )
}
