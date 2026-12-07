import { pageCount } from '../lib/runQuery.js'
import { rangeLabel } from '../lib/format.js'

export default function Pagination({ page, pageSize, total, shown, onPage }) {
  const pages = pageCount(total, pageSize)
  return (
    <nav className="ct-pagination" aria-label="Pages">
      <span className="ct-muted ct-small">{rangeLabel((page - 1) * pageSize, shown, total)}</span>
      <div className="ct-row">
        <button type="button" className="ct-button" disabled={page <= 1} onClick={() => onPage(page - 1)}>
          ← Previous
        </button>
        <span className="ct-small">
          Page {Math.min(page, pages)} of {pages}
        </span>
        <button type="button" className="ct-button" disabled={page >= pages} onClick={() => onPage(page + 1)}>
          Next →
        </button>
      </div>
    </nav>
  )
}
