import { correctness, failureLabel, formatDuration, formatTimestamp, runStatus, shortId, testCaseLabel } from '../lib/format.js'
import { navigate } from '../router/history.js'
import Link from '../router/Link.jsx'
import { isModifiedClick } from '../router/match.js'
import { paths } from '../routes.js'
import Pill from './Pill.jsx'

const ARIA_SORT = { asc: 'ascending', desc: 'descending' }

function SortHeader({ field, label, sort, order, onSort, numeric = false }) {
  const active = sort === field
  return (
    <th scope="col" aria-sort={active ? ARIA_SORT[order] : 'none'} className={numeric ? 'ct-num' : undefined}>
      <button type="button" className="ct-sort" onClick={() => onSort(field)}>
        {label}
        <span className="ct-sort__icon" aria-hidden="true">
          {active ? (order === 'asc' ? '▲' : '▼') : '↕'}
        </span>
      </button>
    </th>
  )
}

// Screen 1 table (CT-3.4.1). The whole row opens the run (CT-3.4.2); the run
// id is a real link too, for keyboard users and cmd/ctrl-click.
export default function RunsTable({ runs, sort, order, onSort, busy = false }) {
  function openRow(event, runId) {
    if (event.target.closest('a, button')) return // the link handles itself
    const to = paths.run(runId)
    if (isModifiedClick(event)) window.open(to, '_blank', 'noopener')
    else navigate(to)
  }

  return (
    <div className="ct-table-wrap">
      <table className="ct-table" aria-busy={busy ? 'true' : undefined}>
        <caption className="ct-visually-hidden">Pipeline runs. Select a row to open its trace.</caption>
        <thead>
          <tr>
            <th scope="col">Run</th>
            <th scope="col">Test case</th>
            <th scope="col">Outcome</th>
            <th scope="col">Status</th>
            <th scope="col">Injected failure</th>
            <SortHeader field="started_at" label="Started" sort={sort} order={order} onSort={onSort} />
            <SortHeader field="duration_ms" label="Duration" sort={sort} order={order} onSort={onSort} numeric />
            <th scope="col">Created by</th>
          </tr>
        </thead>
        <tbody>
          {runs.map((run) => {
            const c = correctness(run.is_correct)
            const st = runStatus(run.status)
            return (
              <tr key={run.run_id} className="ct-table__row" onClick={(e) => openRow(e, run.run_id)}>
                <td>
                  <Link to={paths.run(run.run_id)} className="ct-mono" title={run.run_id}>
                    {shortId(run.run_id)}
                  </Link>
                </td>
                <td>{run.test_case_name ? testCaseLabel(run.test_case_name) : <span className="ct-muted">ad hoc</span>}</td>
                <td>
                  <Pill tone={c.tone} icon={c.icon}>
                    {c.label}
                  </Pill>
                </td>
                <td>
                  <Pill tone={st.tone} icon={st.icon}>
                    {st.label}
                  </Pill>
                </td>
                <td className={run.injected_failure_type ? undefined : 'ct-muted'}>
                  {failureLabel(run.injected_failure_type)}
                </td>
                <td className="ct-nowrap">{formatTimestamp(run.started_at)}</td>
                <td className="ct-num">{formatDuration(run.duration_ms)}</td>
                <td className="ct-muted">{run.created_by}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
