import { useRequest } from '../api/useRequest.js'
import Card from '../components/Card.jsx'
import { ErrorState, Loading } from '../components/States.jsx'
import { roleLabel } from '../lib/flow.js'
import { shortId } from '../lib/format.js'
import Link from '../router/Link.jsx'
import { paths } from '../routes.js'

// Screen 3 stub (CT-3.5.4). The real agent drill-down (inputs, outputs,
// corrected output, diff) is CT-4.1; for now it shows the recorded input and
// output of the agent.
export default function AgentPage({ runId, role }) {
  const { data: run, error, loading } = useRequest(`run:${runId}`, (api, opts) => api.getRun(runId, opts))
  const node = run?.nodes.find((n) => n.agent_role === role)

  return (
    <>
      <div className="ct-page-header">
        <Link to={paths.run(runId)} className="ct-small">
          ← Run {shortId(runId)}
        </Link>
        <h1>{roleLabel(role)}</h1>
        <p className="ct-muted">Agent drill-down: the full inputs, outputs and corrected output view arrives in CT-4.1.</p>
      </div>
      {loading && !run && (
        <Card>
          <Loading label="Loading agent" />
        </Card>
      )}
      {error && (
        <Card>
          <ErrorState error={error} title="Could not load this run" />
        </Card>
      )}
      {run && !node && (
        <Card>
          <p>
            The {roleLabel(role)} did not run in this trace.
          </p>
        </Card>
      )}
      {node && (
        <>
          <Card title="Input">
            <pre className="ct-json">{JSON.stringify(node.input, null, 2)}</pre>
          </Card>
          <Card title="Output">
            <pre className="ct-json">{JSON.stringify(node.output, null, 2)}</pre>
          </Card>
        </>
      )}
    </>
  )
}
