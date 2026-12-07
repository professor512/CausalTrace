import { FAILURE_TYPES, RUN_STATUSES, activeFilterCount, DEFAULT_LIST_STATE, withFilter } from '../lib/runQuery.js'
import { failureLabel, runStatus } from '../lib/format.js'

const OUTCOME_OPTIONS = [
  { value: 'all', label: 'All' },
  { value: 'wrong', label: '✕ Wrong' },
  { value: 'correct', label: '✓ Correct' },
]

// Trace-list filters (CT-3.4.3), one row above the table.
export default function FilterBar({ state, onChange }) {
  const set = (changes) => onChange(withFilter(state, changes))
  const active = activeFilterCount(state)

  return (
    <div className="ct-filters" role="search" aria-label="Filter runs">
      <div className="ct-field">
        <span className="ct-field__label" id="f-outcome">
          Outcome
        </span>
        <div className="ct-segmented" role="group" aria-labelledby="f-outcome">
          {OUTCOME_OPTIONS.map((o) => (
            <button
              key={o.value}
              type="button"
              aria-pressed={state.outcome === o.value}
              onClick={() => set({ outcome: o.value })}
            >
              {o.label}
            </button>
          ))}
        </div>
      </div>

      <div className="ct-field">
        <label className="ct-field__label" htmlFor="f-status">
          Status
        </label>
        <select id="f-status" className="ct-input" value={state.status} onChange={(e) => set({ status: e.target.value })}>
          {RUN_STATUSES.map((s) => (
            <option key={s} value={s}>
              {s === 'all' ? 'Any status' : runStatus(s).label}
            </option>
          ))}
        </select>
      </div>

      <div className="ct-field">
        <label className="ct-field__label" htmlFor="f-failure">
          Injected failure
        </label>
        <select id="f-failure" className="ct-input" value={state.failure} onChange={(e) => set({ failure: e.target.value })}>
          {FAILURE_TYPES.map((t) => (
            <option key={t} value={t}>
              {t === 'all' ? 'Any' : failureLabel(t)}
            </option>
          ))}
        </select>
      </div>

      <div className="ct-field">
        <label className="ct-field__label" htmlFor="f-from">
          From
        </label>
        <input
          id="f-from"
          className="ct-input"
          type="date"
          value={state.from}
          max={state.to || undefined}
          onChange={(e) => set({ from: e.target.value })}
        />
      </div>
      <div className="ct-field">
        <label className="ct-field__label" htmlFor="f-to">
          To
        </label>
        <input
          id="f-to"
          className="ct-input"
          type="date"
          value={state.to}
          min={state.from || undefined}
          onChange={(e) => set({ to: e.target.value })}
        />
      </div>

      {active > 0 && (
        <button
          type="button"
          className="ct-button ct-filters__clear"
          onClick={() => onChange({ ...DEFAULT_LIST_STATE, sort: state.sort, order: state.order })}
        >
          Clear filters ({active})
        </button>
      )}
    </div>
  )
}
