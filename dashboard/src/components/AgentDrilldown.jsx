// Screen 3 sections (CT-4.1). They render GET /runs/{id}/agents/{role}
// (drilldown/view.py) as it is; nothing here computes evidence.
import { blameText, marksFromDiff, showValue, STEP_INFO } from '../lib/drilldown.js'
import { LOW_CONFIDENCE, roleLabel } from '../lib/flow.js'
import { failureLabel, formatPercent } from '../lib/format.js'
import Link from '../router/Link.jsx'
import { blameColor, blameInk } from '../theme/tokens.js'
import Card from './Card.jsx'
import JsonView from './JsonView.jsx'
import Pill from './Pill.jsx'

// ---- navigation between the run's agents (4.1.7) -----------------------------
export function AgentTabs({ agents, current, hrefFor }) {
  return (
    <nav className="ct-agent-tabs" aria-label="Agents in this run">
      {agents.map((a) => {
        const blamed = a.blame !== null && a.blame !== undefined
        return (
          <Link key={a.node_id} to={hrefFor(a.role)} className="ct-agent-tab"
            aria-current={a.role === current ? 'page' : undefined}>
            <span className="ct-agent-tab__swatch" aria-hidden="true"
              style={{ background: blameColor(blamed ? a.blame : 0), color: blameInk(blamed ? a.blame : 0) }} />
            <span>{roleLabel(a.role)}</span>
            <span className="ct-muted ct-small">{blameText(a.blame)}{a.is_root ? ' · root cause' : ''}</span>
          </Link>
        )
      })}
    </nav>
  )
}

// ---- 4.1.4 why ----------------------------------------------------------------
function Evidence({ items }) {
  return (
    <ul className="ct-chips" aria-label="Evidence">
      {items.map((e, i) => (
        <li key={i} className="ct-chip" title={`recorded at ${e.source}`}>
          <span className="ct-chip__label">{e.label}</span> <code>{showValue(e.value, 48)}</code>
          <span className="ct-visually-hidden"> (recorded at {e.source})</span>
        </li>
      ))}
    </ul>
  )
}

export function MechanismCard({ data, children }) {
  const m = data.mechanism
  return (
    <Card aria-labelledby="mechanism-title">
      <div className="ct-row">
        <Pill tone="danger" icon="✕">
          Why the wrong output was picked
        </Pill>
        {m.failure_type && (
          <FailurePill type={m.failure_type.name} confidence={data.blame?.failure_type_confidence}
            title={`${m.failure_type.title}: ${m.failure_type.definition}`} />
        )}
      </div>
      <h2 id="mechanism-title">{m.title}</h2>
      <p className="ct-explanation">{m.summary}</p>
      <ol className="ct-points">
        {m.points.map((p, i) => (
          <li key={i}>
            <p>{p.text}</p>
            <Evidence items={p.evidence} />
          </li>
        ))}
      </ol>
      {m.harness && (
        <div className="ct-callout ct-callout--warning" role="note">
          <strong>⚑ Injected fault.</strong> {m.harness.text}
        </div>
      )}
      <p className="ct-muted ct-small">
        Built from recorded values only (the trace, the corrected output and the replay); no LLM involved.
      </p>
      {children}
    </Card>
  )
}

// ---- 4.1.2 actual vs corrected ------------------------------------------------
export function OutputCompare({ data }) {
  const marks = marksFromDiff(data.diff)
  const upstream = data.comparison === 'upstream_repaired'
  const others = (data.replay?.root_causes ?? []).filter((r) => r !== data.agent.role).map(roleLabel)
  return (
    <Card title="Output: actual vs corrected">
      {upstream && (
        <p className="ct-muted">
          Joint cause: corrected alone this agent changes nothing, so both sides show it after {others.join(' and ')}{' '}
          {others.length === 1 ? 'was' : 'were'} already corrected (the joint repair). The differences are this
          agent&apos;s own.
        </p>
      )}
      <div className="ct-compare">
        <section className="ct-compare__side ct-compare__side--actual" aria-label="Actual output">
          <h3>
            <span aria-hidden="true">✕ </span>Actual output{upstream ? ' (upstream corrected)' : ''}
          </h3>
          <JsonView value={data.compared_output} marks={marks} label="Actual output" />
        </section>
        <section className="ct-compare__side ct-compare__side--corrected" aria-label="Corrected output">
          <h3>
            <span aria-hidden="true">✓ </span>Corrected output
          </h3>
          <JsonView value={data.corrected_output} marks={marks} label="Corrected output" />
        </section>
      </div>
      <ChangeTable changes={data.diff} caption={`${data.diff.length} field(s) differ`} />
    </Card>
  )
}

const KIND_LABEL = { changed: 'value', type: 'type', added: 'added', removed: 'removed' }

export function ChangeTable({ changes, caption, beforeLabel = 'Actual', afterLabel = 'Corrected' }) {
  if (!changes?.length) return null
  return (
    <div className="ct-table-wrap ct-table-wrap--flush">
      <table className="ct-table ct-table--compact">
        <caption className="ct-muted ct-small">{caption}</caption>
        <thead>
          <tr>
            <th scope="col">Field</th>
            <th scope="col">Change</th>
            <th scope="col">{beforeLabel}</th>
            <th scope="col">{afterLabel}</th>
          </tr>
        </thead>
        <tbody>
          {changes.map((c) => (
            <tr key={c.path}>
              <th scope="row"><code>{c.path}</code></th>
              <td>{KIND_LABEL[c.kind] ?? c.kind}</td>
              <td className="ct-cell--before"><code>{showValue(c.actual)}</code></td>
              <td className="ct-cell--after"><code>{showValue(c.corrected)}</code></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

// ---- 4.1.1 input ----------------------------------------------------------------
export function InputCard({ agent }) {
  const marks = new Map(agent.harness_fields.map((h) => [h.field, 'harness']))
  return (
    <Card title="Input">
      <p className="ct-muted ct-small">Exactly what the {roleLabel(agent.role)} received, as recorded.</p>
      {agent.harness_fields.length > 0 && (
        <div className="ct-callout ct-callout--warning" role="note">
          <strong>⚑ Test-harness settings</strong> ({agent.harness_fields.map((h) => h.field).join(', ')}): set by
          the test harness to inject this run&apos;s fault, not produced by the pipeline. Highlighted below.
        </div>
      )}
      <JsonView value={agent.input} marks={marks} label={`${roleLabel(agent.role)} input`} />
    </Card>
  )
}

export function OutputCard({ agent }) {
  return (
    <Card title="Output">
      <JsonView value={agent.output} label={`${roleLabel(agent.role)} output`} />
    </Card>
  )
}

// ---- 4.1.3 metadata ---------------------------------------------------------------
function cell(value) {
  if (value === true) return 'yes'
  if (value === false) return 'no'
  if (Array.isArray(value)) return value.length ? value.join(', ') : '—'
  if (value === null || value === undefined || value === '') return '—'
  return typeof value === 'object' ? JSON.stringify(value) : String(value)
}

export function MetadataCard({ metadata }) {
  return (
    <Card title="Details">
      <dl className="ct-kv">
        {metadata.facts.map((f) => (
          <div key={f.label} className="ct-kv__row">
            <dt>{f.label}</dt>
            <dd>
              {cell(f.value)}
              {f.hint && <span className="ct-muted ct-small"> · {f.hint}</span>}
            </dd>
          </div>
        ))}
      </dl>
      {metadata.table && (
        <div className="ct-table-wrap ct-table-wrap--flush">
          <table className="ct-table ct-table--compact">
            <caption className="ct-muted ct-small">{metadata.table.title}</caption>
            <thead>
              <tr>
                {metadata.table.columns.map((c) => (
                  <th key={c} scope="col">{c.replace(/_/g, ' ')}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {metadata.table.rows.map((r, i) => (
                <tr key={i} className={r.returned ? 'ct-row--current' : undefined}>
                  {metadata.table.columns.map((c) => (
                    <td key={c}>{c === 'returned' ? (r.returned ? '◀ returned' : '') : cell(r[c])}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}

// ---- 4.1.5 downstream effect -------------------------------------------------------
function Answer({ text, correct }) {
  const ok = correct === true
  return (
    <div className={`ct-answer ct-answer--${correct === null || correct === undefined ? 'unknown' : ok ? 'ok' : 'bad'}`}>
      <Pill tone={correct === null || correct === undefined ? 'neutral' : ok ? 'success' : 'danger'}
        icon={correct === null || correct === undefined ? '?' : ok ? '✓' : '✕'}>
        {correct === null || correct === undefined ? 'Not checked' : ok ? 'Correct' : 'Wrong'}
      </Pill>
      <span>{text ? `“${text}”` : <span className="ct-muted">no text answer recorded</span>}</span>
    </div>
  )
}

export function PropagationPanel({ data }) {
  const p = data.propagation
  const role = roleLabel(data.agent.role)
  return (
    <section className="ct-panel" aria-labelledby="propagation-title">
      <h3 id="propagation-title">Downstream effect of correcting the {role}</h3>
      {!p.available && <p className="ct-muted">{p.reason}</p>}
      {p.available && (
        <ol className="ct-timeline">
          <li className="ct-timeline__item ct-timeline__item--origin">
            <div className="ct-row">
              <strong>{role}</strong>
              <Pill tone="success" icon="✓">corrected</Pill>
            </div>
            <p className="ct-muted ct-small">{data.diff.length} field(s) replaced with the corrected output.</p>
          </li>
          {p.steps.map((s) => {
            const info = STEP_INFO[s.status] ?? { tone: 'neutral', icon: '?', label: s.status }
            return (
              <li key={s.role} className={`ct-timeline__item ct-timeline__item--${s.status}`}>
                <div className="ct-row">
                  <strong>{roleLabel(s.role)}</strong>
                  <Pill tone={info.tone} icon={info.icon}>{info.label}</Pill>
                  {s.n_changes > s.changes.length && (
                    <span className="ct-muted ct-small">showing {s.changes.length} of {s.n_changes} changes</span>
                  )}
                </div>
                {s.changes.length > 0 ? (
                  <ChangeTable changes={s.changes} caption={`What changes in the ${roleLabel(s.role)}'s output`}
                    beforeLabel="Original run" afterLabel="With the fix" />
                ) : (
                  <p className="ct-muted ct-small">{s.summary}</p>
                )}
              </li>
            )
          })}
        </ol>
      )}
      <div className="ct-final">
        <div>
          <h4>Final answer (original run)</h4>
          <Answer text={p.final.before} correct={p.final.correct_before} />
        </div>
        <span className="ct-final__arrow" aria-hidden="true">→</span>
        <div>
          <h4>With this correction{data.correction_source === 'joint' ? ' and the joint repair' : ''}</h4>
          <Answer text={p.final.after} correct={p.final.correct_after} />
        </div>
      </div>
    </section>
  )
}

// ---- 4.1.6 suggested fix ---------------------------------------------------------------
export function FixPanel({ data }) {
  const f = data.fix
  const tone = f.verified.status === 'fixes' ? 'success' : f.verified.status === 'joint' ? 'warning' : 'neutral'
  return (
    <section className="ct-panel" aria-labelledby="fix-title">
      <h3 id="fix-title">Suggested fix for the {roleLabel(data.agent.role)}</h3>
      <div className={`ct-callout ct-callout--${tone}`}>
        <strong>{tone === 'success' ? '✓ Verified by replay.' : tone === 'warning' ? '◐ Part of a joint fix.' : 'Not enough alone.'}</strong>{' '}
        {f.verified.text}
      </div>
      <h4>1. The correction</h4>
      <ChangeTable changes={f.patch} caption="Make the agent produce these values" beforeLabel="Now" afterLabel="Should be" />
      <h4>2. Prevent it</h4>
      <ol className="ct-points">
        {f.steps.map((s, i) => (
          <li key={i}>{s.text}</li>
        ))}
      </ol>
      {f.note && (
        <div className="ct-callout ct-callout--warning" role="note">
          <strong>⚑</strong> {f.note}
        </div>
      )}
      <p className="ct-muted ct-small">Suggested by a fixed {f.basis}, from the evidence above; no LLM involved.</p>
    </section>
  )
}

// The classifier's tag. Below LOW_CONFIDENCE it is marked uncertain, as on
// Screen 2: the mechanism card above is evidence, the tag is a prediction.
export function FailurePill({ type, confidence, title }) {
  if (!type) return null
  const known = confidence !== null && confidence !== undefined
  const uncertain = known && confidence < LOW_CONFIDENCE
  return (
    <Pill tone={uncertain ? 'warning' : 'info'} icon={uncertain ? '?' : '⚑'}
      title={title ?? (known ? `classifier confidence ${formatPercent(confidence)}` : undefined)}>
      {failureLabel(type)}
      {known ? ` · ${formatPercent(confidence)}` : ''}
      {uncertain ? ' (uncertain)' : ''}
    </Pill>
  )
}
