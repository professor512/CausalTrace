import { useMemo } from 'react'
import { useRequest } from '../api/useRequest.js'
import Card from '../components/Card.jsx'
import FilterBar from '../components/FilterBar.jsx'
import Pagination from '../components/Pagination.jsx'
import RunsTable from '../components/RunsTable.jsx'
import { ErrorState, Loading } from '../components/States.jsx'
import { activeFilterCount, PAGE_SIZE, pageCount, parseListQuery, toApiParams, toListSearch, toggleSort } from '../lib/runQuery.js'
import { navigate, useLocation } from '../router/history.js'
import { paths } from '../routes.js'

// Screen 1: trace list (CT-3.4). Filters, sort and page live in the URL.
export default function RunListPage() {
  const { search } = useLocation()
  const state = useMemo(() => parseListQuery(search), [search])
  const params = useMemo(() => toApiParams(state), [state])
  const { data, error, loading, reload } = useRequest(`runs:${JSON.stringify(params)}`, (api, opts) =>
    api.listRuns(params, opts),
  )

  const update = (next) => navigate(paths.runs() + toListSearch(next))
  const filtered = activeFilterCount(state) > 0
  const beyondLastPage = data && data.items.length === 0 && data.total > 0

  return (
    <>
      <div className="ct-page-bar">
        <div className="ct-page-header">
          <h1>Runs</h1>
          <p className="ct-muted">
            Pipeline runs captured by the instrumentation layer. Select one to see which agent caused its failure.
          </p>
        </div>
        <button type="button" className="ct-button" onClick={reload} disabled={loading}>
          ↻ Refresh
        </button>
      </div>

      <Card>
        <FilterBar state={state} onChange={update} />

        {error && <ErrorState error={error} title="Could not load runs" onRetry={reload} />}
        {!error && !data && <Loading lines={5} label="Loading runs" />}

        {data && data.items.length > 0 && (
          <>
            <RunsTable
              runs={data.items}
              sort={state.sort}
              order={state.order}
              onSort={(field) => update(toggleSort(state, field))}
              busy={loading}
            />
            <Pagination
              page={state.page}
              pageSize={PAGE_SIZE}
              total={data.total}
              shown={data.items.length}
              onPage={(page) => update({ ...state, page })}
            />
          </>
        )}

        {data && data.items.length === 0 && (
          <div className="ct-state" role="status">
            {beyondLastPage ? (
              <>
                <strong>No runs on page {state.page}</strong>
                <p className="ct-muted">There are {pageCount(data.total)} page(s) for these filters.</p>
                <div>
                  <button type="button" className="ct-button" onClick={() => update({ ...state, page: 1 })}>
                    Go to page 1
                  </button>
                </div>
              </>
            ) : filtered ? (
              <>
                <strong>No runs match these filters</strong>
                <div>
                  <button
                    type="button"
                    className="ct-button"
                    onClick={() => update({ ...parseListQuery(''), sort: state.sort, order: state.order })}
                  >
                    Clear filters
                  </button>
                </div>
              </>
            ) : (
              <>
                <strong>No runs yet</strong>
                <p className="ct-muted">
                  Create one with <code>python scripts/replay_run.py --new-run injected-stale-retrieval-1</code>.
                </p>
              </>
            )}
          </div>
        )}
      </Card>
    </>
  )
}
