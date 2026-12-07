import { useMemo, useState } from 'react'
import { useAction } from '../api/useAction.js'
import { useRequest } from '../api/useRequest.js'
import BlameLegend from '../components/BlameLegend.jsx'
import BlameTable from '../components/BlameTable.jsx'
import Card from '../components/Card.jsx'
import FlowBar from '../components/FlowBar.jsx'
import Pill from '../components/Pill.jsx'
import RootCauseCard from '../components/RootCauseCard.jsx'
import { ErrorState, Loading } from '../components/States.jsx'
import { describeNode, explanationFor, flowEdges, flowNodes, roleLabel, verdictSummary } from '../lib/flow.js'
import { parseRunSearch } from '../lib/drilldown.js'
import { correctness, failureLabel, formatDuration, formatTimestamp, runStatus, testCaseLabel } from '../lib/format.js'
import { useLocation } from '../router/history.js'
import Link from '../router/Link.jsx'
import { paths } from '../routes.js'

const CORRECTORS = [
  { value: 'reference', label: 'Reference corrector (instant)' },
  { value: 'llm', label: 'LLM corrector (needs GEMINI_API_KEY)' },
]

// Screen 2: trace detail (CT-3.5). Run header, flow bar colored by blame,
// root-cause card with the explanation, "Replay with fix".
export default function RunDetailPage({ runId }) {
  const runQ = useRequest(`run:${runId}`, (api, opts) => api.getRun(runId, opts))
  const replaysQ = useRequest(`replays:${runId}`, (api, opts) => api.listReplays(runId, { limit: 1 }, opts))
  const latest = replaysQ.data?.items?.[0] ?? null
  const batchQ = useRequest(latest ? `replay:${latest.replay_batch_id}` : null, (api, opts) =>
    api.getReplay(runId, latest.replay_batch_id, opts),
  )
  const explanationsQ = useRequest(`explanations:${runId}`, (api, opts) =>
    api.listExplanations(runId, { limit: 20 }, opts),
  )

  const run = runQ.data
  // a batch from the list that we haven't loaded yet counts as "loading"
  const batch = batchQ.data && batchQ.data.replay_batch_id === latest?.replay_batch_id ? batchQ.data : null
  const nodes = useMemo(() => flowNodes(run?.nodes, batch), [run, batch])
  const edges = useMemo(() => flowEdges(run?.edges), [run])
  const summary = verdictSummary(batch, nodes)
  const explanation = explanationFor(explanationsQ.data?.items, batch?.replay_batch_id)

  // ?agent=<role>: coming back from Screen 3 keeps that agent selected (CT-4.1.7)
  const { search } = useLocation()
  const { agent: fromAgent } = parseRunSearch(search)
  const [picked, setPicked] = useState(null)
  const selected =
    nodes.find((n) => n.id === picked) ??
    nodes.find((n) => n.role === fromAgent) ??
    nodes.find((n) => n.isPrimary) ??
    null
  const agentHref = (role) => paths.agent(runId, role, { batch: batch?.replay_batch_id })

  const [corrector, setCorrector] = useState('reference')
  const replay = useAction((api, body) => api.replayRun(runId, body))
  const explain = useAction((api, generator) =>
    api.explainRun(runId, { generator, replay_batch_id: batch?.replay_batch_id }),
  )

  async function replayWithFix() {
    const result = await replay.run({ corrector })
    if (result) {
      explain.reset()
      replaysQ.reload() // the new batch becomes "latest"; the flow bar recolors
    }
  }
  async function generate(generator) {
    if (await explain.run(generator)) explanationsQ.reload()
  }

  const batchLoading = latest !== null && batch === null && !batchQ.error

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

      {runQ.loading && !run && (
        <Card>
          <Loading label="Loading run" />
        </Card>
      )}
      {runQ.error && (
        <Card>
          <ErrorState
            error={runQ.error}
            title={runQ.error.kind === 'not_found' ? 'Run not found' : 'Could not load this run'}
            onRetry={runQ.error.kind === 'not_found' ? undefined : runQ.reload}
          />
        </Card>
      )}

      {run && (
        <>
          <RunHeader run={run} />

          <Card
            title="Agent flow"
            actions={
              <div className="ct-row">
                <label className="ct-visually-hidden" htmlFor="corrector">
                  Corrector
                </label>
                <select id="corrector" className="ct-input" value={corrector} disabled={replay.busy}
                  onChange={(e) => setCorrector(e.target.value)}>
                  {CORRECTORS.map((c) => (
                    <option key={c.value} value={c.value}>
                      {c.label}
                    </option>
                  ))}
                </select>
                <button type="button" className={`ct-button${batch ? '' : ' ct-button--primary'}`}
                  disabled={replay.busy} onClick={replayWithFix}>
                  {replay.busy ? 'Replaying…' : '↻ Replay with fix'}
                </button>
              </div>
            }
          >
            {replay.busy && (
              <p className="ct-muted ct-small" role="status">
                Correcting each agent in turn and replaying the rest of the pipeline in the sandbox
                {corrector === 'llm' ? '; the LLM corrector can take a few minutes' : ''}…
              </p>
            )}
            {replay.error && <ErrorState error={replay.error} title="Replay failed" />}
            {(replaysQ.error || batchQ.error) && (
              <ErrorState error={replaysQ.error || batchQ.error} title="Could not load the replay result"
                onRetry={replaysQ.reload} />
            )}

            {nodes.length === 0 ? (
              <p className="ct-muted">This run recorded no agents.</p>
            ) : (
              <div className={batchLoading || replay.busy ? 'ct-flow-wrap ct-flow-wrap--busy' : 'ct-flow-wrap'}
                aria-busy={batchLoading || replay.busy ? 'true' : undefined}>
                <FlowBar nodes={nodes} edges={edges} selectedId={selected?.id} onSelect={setPicked} />
              </div>
            )}

            <div className="ct-row" style={{ justifyContent: 'space-between' }}>
              <BlameLegend />
              <span className="ct-muted ct-small">
                {batch
                  ? `Replay ${formatTimestamp(batch.started_at)} · ${batch.corrector} corrector · ${batch.trials_per_node} trial(s) per agent`
                  : replaysQ.loading || batchLoading
                    ? 'Loading replay…'
                    : 'Not replayed yet'}
              </span>
            </div>

            {selected && (
              <div className="ct-selection" aria-live="polite">
                <span>{describeNode(selected)}.</span>
                <Link to={agentHref(selected.role)} className="ct-button">
                  Open {roleLabel(selected.role)} details →
                </Link>
              </div>
            )}

            {batch && <BlameTable nodes={nodes} hrefFor={agentHref} />}
          </Card>

          {!batchLoading && (
            <RootCauseCard
              runId={runId}
              run={run}
              batch={batch}
              summary={summary}
              nodes={nodes}
              explanation={explanation}
              explain={{ ...explain, run: generate }}
              agentHref={agentHref}
            />
          )}
        </>
      )}
    </>
  )
}

function RunHeader({ run }) {
  const status = runStatus(run.status)
  const c = correctness(run.is_correct)
  return (
    <Card>
      <div className="ct-row">
        <Pill tone={status.tone} icon={status.icon}>
          {status.label}
        </Pill>
        <Pill tone={c.tone} icon={c.icon}>
          {c.label}
        </Pill>
        {run.injected_failure_type && (
          <Pill tone="warning" icon="⚑">
            Injected: {failureLabel(run.injected_failure_type)}
          </Pill>
        )}
      </div>
      <dl className="ct-kv">
        <dt>Test case</dt>
        <dd>{testCaseLabel(run.test_case_name)}</dd>
        <dt>Started</dt>
        <dd>{formatTimestamp(run.started_at)}</dd>
        <dt>Duration</dt>
        <dd>{formatDuration(run.duration_ms)}</dd>
        {run.final_output?.response_text && (
          <>
            <dt>Final answer</dt>
            <dd>“{run.final_output.response_text}”</dd>
          </>
        )}
      </dl>
    </Card>
  )
}
