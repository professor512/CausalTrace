import { formatPercent } from '../lib/format.js'

// The flow bar's data as a table (accessibility / exact values).
export default function BlameTable({ nodes }) {
  return (
    <details className="ct-details">
      <summary>Show as table</summary>
      <div className="ct-table-wrap ct-table-wrap--flush">
        <table className="ct-table">
          <thead>
            <tr>
              <th scope="col">Agent</th>
              <th scope="col" className="ct-num">Blame</th>
              <th scope="col" className="ct-num">Fixed the answer</th>
              <th scope="col">Failure type</th>
              <th scope="col" className="ct-num">Confidence</th>
            </tr>
          </thead>
          <tbody>
            {nodes.map((n) => (
              <tr key={n.id}>
                <th scope="row">
                  {n.label}
                  {n.isRoot ? ' (root cause)' : ''}
                </th>
                <td className="ct-num">{n.blameText}</td>
                <td className="ct-num">
                  {n.tested ? (n.correctionFailed ? 'correction failed' : `${n.fixes} of ${n.validTrials}`) : '—'}
                </td>
                <td>{n.failureTypeLabel ?? '—'}</td>
                <td className="ct-num">{n.confidence === null ? '—' : formatPercent(n.confidence)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  )
}
