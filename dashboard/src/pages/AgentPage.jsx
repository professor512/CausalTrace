import { useState } from 'react'
import { useRequest } from '../api/useRequest.js'
import {
  AgentTabs, FailurePill, FixPanel, InputCard, MechanismCard, MetadataCard, OutputCard, OutputCompare,
  PropagationPanel,
} from '../components/AgentDrilldown.jsx'
import Card from '../components/Card.jsx'
import Pill from '../components/Pill.jsx'
import { ErrorState, Loading } from '../components/States.jsx'
import { blameText, parseAgentSearch, statusInfo } from '../lib/drilldown.js'
import { roleLabel } from '../lib/flow.js'
import { correctness, formatTimestamp, shortId, testCaseLabel } from '../lib/format.js'
import { useLocation } from '../router/history.js'
import Link from '../router/Link.jsx'
import { paths } from '../routes.js'

// Screen 3: agent drill-down (CT-4.1). One request, GET /runs/{id}/agents/{role},
// returns everything; the batch comes from ?batch= (the one Screen 2 showed) or
// defaults to the run's newest replay.
export default function AgentPage({ runId, role }) {
  const { search } = useLocation()
  const { batch } = parseAgentSearch(search)
  const q = useRequest(`agent:${runId}:${role}:${batch ?? 'latest'}`, (api, opts) =>
    api.getAgent(runId, role, { replay_batch_id: batch ?? undefined }, opts),
  )
  const data = q.data
  const [open, setOpen] = useState({ propagation: false, fix: false })
  const toggle = (k) => setOpen((o) => ({ ...o, [k]: !o[k] }))
  const back = paths.run(runId, { agent: role })

  return (
    <>
      <div className="ct-page-header">
        <Link to={back} className="ct-small">
          ← Run {shortId(runId)}
        </Link>
        <div className="ct-row">
          <h1>{roleLabel(role)}</h1>
          {data && <StatusPills data={data} />}
        </div>
      </div>

      {q.loading && !data && (
        <Card>
          <Loading label="Loading agent" />
        </Card>
      )}
      {q.error && (
        <Card>
          <ErrorState error={q.error}
            title={q.error.kind === 'not_found' ? `No ${roleLabel(role)} in this run` : 'Could not load this agent'}
            onRetry={q.error.kind === 'not_found' ? undefined : q.reload} />
          {q.error.kind === 'not_found' && <Link to={back}>Back to the run</Link>}
        </Card>
      )}

      {data && (
        <>
          <AgentTabs agents={data.agents} current={role} hrefFor={(r) => paths.agent(runId, r, { batch })} />
          <Summary data={data} back={back} />

          {data.mechanism && (
            <MechanismCard data={data}>
              <div className="ct-row">
                {data.propagation && (
                  <button type="button" className="ct-button" aria-expanded={open.propagation}
                    aria-controls="ct-propagation" onClick={() => toggle('propagation')}>
                    {open.propagation ? '▾' : '▸'} Trace downstream effect
                  </button>
                )}
                {data.fix && (
                  <button type="button" className="ct-button" aria-expanded={open.fix} aria-controls="ct-fix"
                    onClick={() => toggle('fix')}>
                    {open.fix ? '▾' : '▸'} Suggest a fix
                  </button>
                )}
              </div>
              {open.propagation && data.propagation && (
                <div id="ct-propagation"><PropagationPanel data={data} /></div>
              )}
              {open.fix && data.fix && (
                <div id="ct-fix"><FixPanel data={data} /></div>
              )}
            </MechanismCard>
          )}

          {!data.mechanism && data.propagation && (
            <Card title="Downstream effect">
              <PropagationPanel data={data} />
            </Card>
          )}

          <InputCard agent={data.agent} />
          {data.corrected_output ? <OutputCompare data={data} /> : <OutputCard agent={data.agent} />}
          <MetadataCard metadata={data.agent.metadata} />
        </>
      )}
    </>
  )
}

function StatusPills({ data }) {
  const s = statusInfo(data.status)
  return (
    <>
      {data.blame?.is_root && <Pill tone="danger" icon="◎">Root cause</Pill>}
      <Pill tone={s.tone} icon={s.icon}>
        {s.label}
        {data.blame ? ` · ${blameText(data.blame.blame)} blame` : ''}
      </Pill>
      <FailurePill type={data.blame?.predicted_failure_type} confidence={data.blame?.failure_type_confidence} />
    </>
  )
}

function Summary({ data, back }) {
  const c = correctness(data.run.is_correct)
  return (
    <Card>
      <p>{data.status_text}</p>
      <dl className="ct-kv">
        <dt>Run</dt>
        <dd>
          <Pill tone={c.tone} icon={c.icon}>{c.label}</Pill> {testCaseLabel(data.run.test_case_name)}
          {data.run.final_answer && <span className="ct-muted"> · “{data.run.final_answer}”</span>}
        </dd>
        <dt>Replay</dt>
        <dd>
          {data.replay
            ? `${formatTimestamp(data.replay.started_at)} · ${data.replay.corrector} corrector · verdict ${data.replay.verdict.replace(/_/g, ' ')}`
            : 'none yet'}
          {!data.replay && (
            <>
              {' · '}
              <Link to={back}>Replay it from the run page</Link>
            </>
          )}
        </dd>
      </dl>
    </Card>
  )
}
