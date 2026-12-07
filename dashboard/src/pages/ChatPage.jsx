import { useEffect, useMemo, useRef, useState } from 'react'
import { useApi } from '../api/context.js'
import { useRequest } from '../api/useRequest.js'
import BlameLegend from '../components/BlameLegend.jsx'
import Card from '../components/Card.jsx'
import FlowBar from '../components/FlowBar.jsx'
import Pill from '../components/Pill.jsx'
import { ErrorState } from '../components/States.jsx'
import {
  answerOf, feedbackRequest, injectionHint, INJECTABLE, isFeedbackCase, loadTurns, PIPELINE_STAGES, presetChips,
  runRequest, saveTurns, topBlame, turnPhase,
} from '../lib/chat.js'
import { flowEdges, flowNodes, roleLabel, verdictSummary } from '../lib/flow.js'
import { correctness, failureLabel, formatPercent } from '../lib/format.js'
import { navigate } from '../router/history.js'
import Link from '../router/Link.jsx'
import { paths } from '../routes.js'

const CORRECTORS = [
  { value: 'reference', label: 'Reference corrector (instant)' },
  { value: 'llm', label: 'LLM corrector (minutes, needs GEMINI_API_KEY)' },
]

// Chat playground (CT-5.6.3): ask the pipeline a question like a chatbot,
// judge the answer, and let CausalTrace find which agent caused a wrong one.
// Each turn is a real run (POST /runs) that also appears on the trace list.
export default function ChatPage() {
  const api = useApi()
  const [turns, setTurns] = useState(() => loadTurns())
  const [draft, setDraft] = useState('')
  const [failureType, setFailureType] = useState('')
  const [useLlm, setUseLlm] = useState(false)
  const seq = useRef(0)
  const endRef = useRef(null)

  const presetsQ = useRequest('test-cases', (a, opts) => a.listTestCases({}, opts))
  const chips = useMemo(() => presetChips(presetsQ.data?.items), [presetsQ.data])
  const busy = turns.some((t) => t.busy === 'run')

  useEffect(() => saveTurns(turns), [turns])
  useEffect(() => {
    endRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'end' })
  }, [turns.length])

  const update = (id, patch) =>
    setTurns((ts) => ts.map((t) => (t.id === id ? { ...t, ...(typeof patch === 'function' ? patch(t) : patch) } : t)))

  async function send({ preset = null } = {}) {
    const body = runRequest({ query: draft, preset, failureType, useLlm })
    if (!preset && !body.query) return
    seq.current += 1
    const id = `t${Date.now()}-${seq.current}`
    const turn = {
      id, query: preset ? preset.query : body.query, preset: preset?.name ?? null,
      failureType: preset ? preset.failureType : body.injected_failure_type ?? null, useLlm,
      busy: 'run', run: null, error: null, errorRunId: null, batch: null, explanation: null,
      correcting: false, feedbackError: null, corrector: 'reference', replayError: null,
    }
    setTurns((ts) => [...ts, turn])
    if (!preset) setDraft('')
    try {
      const run = await api.createRun(body)
      update(id, { busy: null, run })
    } catch (err) {
      update(id, { busy: null, error: err.message, errorRunId: err.detail?.run_id ?? null })
    }
  }

  async function judge(turn, verdict, form = {}) {
    const { body, error } = feedbackRequest({ verdict, ...form })
    if (error) return update(turn.id, { feedbackError: error })
    update(turn.id, { busy: 'feedback', feedbackError: null })
    try {
      const run = await api.giveFeedback(turn.run.run_id, body)
      update(turn.id, { busy: null, run, correcting: false })
    } catch (err) {
      update(turn.id, { busy: null, feedbackError: err.message })
    }
  }

  async function findRootCause(turn) {
    const runId = turn.run.run_id
    update(turn.id, { busy: 'replay', replayError: null })
    try {
      const batch = await api.replayRun(runId, { corrector: turn.corrector })
      // grounded template explanation: offline and instant; best effort
      let explanation = null
      try {
        explanation = await api.explainRun(runId, { generator: 'template', replay_batch_id: batch.replay_batch_id })
      } catch {
        explanation = null
      }
      update(turn.id, { busy: null, batch, explanation })
    } catch (err) {
      update(turn.id, { busy: null, replayError: err.message })
    }
  }

  function onKeyDown(event) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      if (!busy) send()
    }
  }

  const hint = injectionHint(failureType)

  return (
    <>
      <div className="ct-page-bar">
        <div className="ct-page-header">
          <h1>Try it</h1>
          <p className="ct-muted">
            Ask the support pipeline a question. If the answer is wrong, CausalTrace replays the run with one agent
            corrected at a time and shows which agent caused it.
          </p>
        </div>
        {turns.length > 0 && (
          <button type="button" className="ct-button" disabled={turns.some((t) => t.busy)} onClick={() => setTurns([])}>
            Clear chat
          </button>
        )}
      </div>

      <Card>
        <div className="ct-chat" aria-live="polite">
          {turns.length === 0 && (
            <div className="ct-state">
              <strong>Start a conversation</strong>
              <p className="ct-muted">
                Type a question below, or pick a stored scenario. Scenarios marked with a failure type have a fault
                injected into one agent, so you can watch CausalTrace find it.
              </p>
            </div>
          )}
          {turns.map((t) => (
            <Turn key={t.id} turn={t} onJudge={judge} onReplay={findRootCause}
              onCorrector={(value) => update(t.id, { corrector: value })}
              onCorrecting={(value) => update(t.id, { correcting: value, feedbackError: null })} />
          ))}
          <div ref={endRef} />
        </div>
      </Card>

      <Card title="Ask">
        {chips.length > 0 && (
          <div className="ct-stack">
            <span className="ct-field__label">Stored scenarios</span>
            <ul className="ct-chips">
              {chips.map((c) => (
                <li key={c.name}>
                  <button type="button" className="ct-chip ct-chip--button" disabled={busy} title={c.name}
                    onClick={() => send({ preset: c })}>
                    <span>{c.query}</span>
                    <span className="ct-chip__label">{c.tag}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        {presetsQ.error && <p className="ct-muted ct-small">Stored scenarios unavailable: {presetsQ.error.message}</p>}

        <form className="ct-composer" onSubmit={(e) => { e.preventDefault(); send() }}>
          <label className="ct-visually-hidden" htmlFor="chat-input">Your question</label>
          <textarea id="chat-input" className="ct-textarea" rows={2} value={draft} maxLength={500}
            placeholder="e.g. Can I return order #1055, headphones bought 20 days ago?"
            onChange={(e) => setDraft(e.target.value)} onKeyDown={onKeyDown} />
          <div className="ct-row" style={{ justifyContent: 'space-between' }}>
            <div className="ct-row">
              <label className="ct-field">
                <span className="ct-field__label">Inject a failure</span>
                <select className="ct-input" value={failureType} onChange={(e) => setFailureType(e.target.value)}>
                  <option value="">None</option>
                  {INJECTABLE.map((f) => (
                    <option key={f} value={f}>{failureLabel(f)}</option>
                  ))}
                </select>
              </label>
              <label className="ct-row ct-small">
                <input type="checkbox" checked={useLlm} onChange={(e) => setUseLlm(e.target.checked)} />
                Use LLM agents (needs GEMINI_API_KEY)
              </label>
            </div>
            <button type="submit" className="ct-button ct-button--primary" disabled={busy || !draft.trim()}>
              {busy ? 'Running…' : 'Send'}
            </button>
          </div>
          {hint && <p className="ct-muted ct-small">This failure only shows up on {hint}</p>}
        </form>
      </Card>
    </>
  )
}

function Turn({ turn, onJudge, onReplay, onCorrector, onCorrecting }) {
  const phase = turnPhase(turn)
  return (
    <div className="ct-stack">
      <div className="ct-msg ct-msg--user">
        <div className="ct-bubble ct-bubble--user">{turn.query}</div>
        <div className="ct-row ct-small ct-muted">
          {turn.preset && <span>scenario {turn.preset}</span>}
          {turn.failureType && <Pill tone="warning" icon="⚑">Injected: {failureLabel(turn.failureType)}</Pill>}
          {turn.useLlm && <span>LLM agents</span>}
        </div>
      </div>

      <div className="ct-msg">
        {phase === 'running' && <PipelineProgress />}
        {phase === 'error' && (
          <div className="ct-bubble ct-bubble--bot">
            <ErrorState error={{ message: turn.error ?? 'The run failed' }} title="The pipeline could not answer" />
            {turn.errorRunId && <Link to={paths.run(turn.errorRunId)}>Open the failed run →</Link>}
          </div>
        )}
        {turn.run && <Answer turn={turn} phase={phase} onJudge={onJudge} onReplay={onReplay}
          onCorrector={onCorrector} onCorrecting={onCorrecting} />}
      </div>
    </div>
  )
}

// Stages light up in pipeline order while POST /runs is in flight. The call
// is synchronous, so this is pacing, not live progress; the real recorded
// flow replaces it as soon as the run comes back.
function PipelineProgress() {
  const [step, setStep] = useState(0)
  useEffect(() => {
    const timer = setInterval(() => setStep((s) => s + 1), 450)
    return () => clearInterval(timer)
  }, [])
  const active = Math.min(step, PIPELINE_STAGES.length - 1)
  return (
    <div className="ct-bubble ct-bubble--bot" role="status">
      <ol className="ct-stages" aria-label="Running the pipeline">
        {PIPELINE_STAGES.map((role, i) => (
          <li key={role} className={`ct-stage${i < active ? ' ct-stage--done' : i === active ? ' ct-stage--active' : ''}`}>
            {i < active ? '✓ ' : ''}{roleLabel(role)}
          </li>
        ))}
      </ol>
    </div>
  )
}

function Answer({ turn, phase, onJudge, onReplay, onCorrector, onCorrecting }) {
  const { run, batch } = turn
  const nodes = useMemo(() => flowNodes(run.nodes, batch), [run, batch])
  const edges = useMemo(() => flowEdges(run.edges), [run])
  const c = correctness(run.is_correct)
  const feedbackRun = run.test_case_id === null || isFeedbackCase(run.test_case_name)
  const openAgent = (nodeId) => {
    const node = nodes.find((n) => n.id === nodeId)
    if (node) navigate(paths.agent(run.run_id, node.role, { batch: batch?.replay_batch_id }))
  }

  return (
    <div className="ct-bubble ct-bubble--bot ct-stack">
      <p className="ct-chat__answer">{answerOf(run)}</p>
      <div className="ct-row ct-small">
        <Pill tone={c.tone} icon={c.icon}>{c.label}</Pill>
        <Link to={paths.run(run.run_id)}>Open full trace →</Link>
      </div>

      {nodes.length > 0 && (
        <div className={turn.busy === 'replay' ? 'ct-flow-wrap ct-flow-wrap--busy' : 'ct-flow-wrap'}
          aria-busy={turn.busy === 'replay' ? 'true' : undefined}>
          <FlowBar nodes={nodes} edges={edges} selectedId={null} onSelect={openAgent} />
        </div>
      )}

      {phase === 'judge' && (
        <div className="ct-row">
          <span>Was this answer right?</span>
          <button type="button" className="ct-button" disabled={Boolean(turn.busy)} onClick={() => onJudge(turn, 'correct')}>
            👍 Yes
          </button>
          <button type="button" className="ct-button" disabled={Boolean(turn.busy)} onClick={() => onCorrecting(true)}>
            👎 No
          </button>
        </div>
      )}

      {phase === 'correcting' && (
        <ExpectedForm busy={turn.busy === 'feedback'} onCancel={() => onCorrecting(false)}
          onSubmit={(form) => onJudge(turn, 'wrong', form)} />
      )}
      {turn.feedbackError && <p className="ct-small" role="alert">{turn.feedbackError}</p>}

      {phase === 'correct' && (
        <div className="ct-row ct-small">
          <span className="ct-muted">The answer is correct, so there is no failure to attribute.</span>
          {feedbackRun && (
            <button type="button" className="ct-button" onClick={() => onCorrecting(true)}>Actually, it’s wrong</button>
          )}
        </div>
      )}

      {(phase === 'wrong' || phase === 'replaying') && (
        <div className="ct-stack">
          <div className="ct-row">
            <label className="ct-visually-hidden" htmlFor={`corrector-${turn.id}`}>Corrector</label>
            <select id={`corrector-${turn.id}`} className="ct-input" value={turn.corrector}
              disabled={phase === 'replaying'} onChange={(e) => onCorrector(e.target.value)}>
              {CORRECTORS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
            <button type="button" className="ct-button ct-button--primary" disabled={phase === 'replaying'}
              onClick={() => onReplay(turn)}>
              {phase === 'replaying' ? 'Replaying…' : '◎ Find root cause'}
            </button>
          </div>
          {phase === 'replaying' && (
            <p className="ct-muted ct-small" role="status">
              Correcting each agent in turn and replaying the rest of the pipeline in the sandbox
              {turn.corrector === 'llm' ? '; the LLM corrector can take a few minutes' : ''}…
            </p>
          )}
        </div>
      )}
      {turn.replayError && <ErrorState error={{ message: turn.replayError }} title="Replay failed" />}

      {phase === 'replayed' && <Verdict turn={turn} nodes={nodes} />}
    </div>
  )
}

function ExpectedForm({ busy, onSubmit, onCancel }) {
  const [expected, setExpected] = useState('')
  const [match, setMatch] = useState('exact')
  return (
    <form className="ct-stack" onSubmit={(e) => { e.preventDefault(); onSubmit({ expected, match }) }}>
      <label className="ct-field">
        <span className="ct-field__label">What should the answer have been?</span>
        <input className="ct-input" value={expected} maxLength={500} autoFocus
          placeholder="e.g. No, outside the return window" onChange={(e) => setExpected(e.target.value)} />
      </label>
      <div className="ct-row">
        <div className="ct-segmented" role="group" aria-label="How to compare">
          <button type="button" aria-pressed={match === 'exact'} onClick={() => setMatch('exact')}>Exact answer</button>
          <button type="button" aria-pressed={match === 'contains'} onClick={() => setMatch('contains')}>
            Answer contains this
          </button>
        </div>
        <button type="submit" className="ct-button ct-button--primary" disabled={busy || !expected.trim()}>
          {busy ? 'Saving…' : 'Save'}
        </button>
        <button type="button" className="ct-button" disabled={busy} onClick={onCancel}>Cancel</button>
      </div>
    </form>
  )
}

function Verdict({ turn, nodes }) {
  const { run, batch, explanation } = turn
  const summary = verdictSummary(batch, nodes)
  const top = topBlame(batch)
  const primary = batch.primary_root_cause
  return (
    <div className="ct-stack">
      <div className="ct-row">
        <Pill tone={summary.tone} icon={summary.icon}>{summary.title}</Pill>
      </div>
      <p>{summary.text}</p>
      {top.length > 0 && (
        <ul className="ct-chips">
          {top.map((b) => (
            <li key={b.role} className="ct-chip">
              <strong>{roleLabel(b.role)}</strong> {formatPercent(b.blame)}
              {b.failureType && <span className="ct-chip__label">{failureLabel(b.failureType)}</span>}
            </li>
          ))}
        </ul>
      )}
      {explanation?.text && <p className="ct-explanation">{explanation.text}</p>}
      <BlameLegend />
      <div className="ct-row">
        <Link to={paths.run(run.run_id)} className="ct-button">Full analysis →</Link>
        {primary && (
          <Link to={paths.agent(run.run_id, primary, { batch: batch.replay_batch_id })} className="ct-button">
            Inspect the {roleLabel(primary)} →
          </Link>
        )}
      </div>
    </div>
  )
}
