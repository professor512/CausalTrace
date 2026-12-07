import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  DEFAULT_LIST_STATE,
  PAGE_SIZE,
  activeFilterCount,
  pageCount,
  parseListQuery,
  toApiParams,
  toListSearch,
  toggleSort,
  withFilter,
} from './runQuery.js'

test('empty query is the default state', () => {
  assert.deepEqual(parseListQuery(''), { ...DEFAULT_LIST_STATE })
  assert.deepEqual(parseListQuery('?'), { ...DEFAULT_LIST_STATE })
})

test('valid values are read, invalid ones fall back to defaults', () => {
  const s = parseListQuery(
    '?outcome=wrong&status=completed&failure=stale_retrieval&from=2026-12-01&to=2026-12-06&sort=duration_ms&order=asc&page=3',
  )
  assert.deepEqual(s, {
    outcome: 'wrong', status: 'completed', failure: 'stale_retrieval', from: '2026-12-01',
    to: '2026-12-06', sort: 'duration_ms', order: 'asc', page: 3,
  })
  const bad = parseListQuery('?outcome=maybe&status=x&failure=y&from=2026-13-45&to=yesterday&sort=name&order=up&page=-2')
  assert.deepEqual(bad, { ...DEFAULT_LIST_STATE })
  assert.equal(parseListQuery('?page=abc').page, 1)
  assert.equal(parseListQuery('?from=2026-02-30').from, '') // not a real date
})

test('an inverted date range drops the end date', () => {
  const s = parseListQuery('?from=2026-12-06&to=2026-12-01')
  assert.equal(s.from, '2026-12-06')
  assert.equal(s.to, '')
})

test('search string omits defaults and round-trips', () => {
  assert.equal(toListSearch(DEFAULT_LIST_STATE), '')
  const state = { ...DEFAULT_LIST_STATE, outcome: 'correct', from: '2026-12-01', sort: 'duration_ms', page: 2 }
  const search = toListSearch(state)
  assert.equal(search, '?outcome=correct&from=2026-12-01&sort=duration_ms&page=2')
  assert.deepEqual(parseListQuery(search), state)
})

test('API params: defaults', () => {
  assert.deepEqual(toApiParams(DEFAULT_LIST_STATE), { sort: 'started_at', order: 'desc', limit: PAGE_SIZE, offset: 0 })
})

test('API params: filters, paging and the inclusive end day', () => {
  const p = toApiParams({
    ...DEFAULT_LIST_STATE, outcome: 'wrong', status: 'failed', failure: 'other',
    from: '2026-12-01', to: '2026-12-06', sort: 'duration_ms', order: 'asc', page: 3,
  })
  assert.equal(p.is_correct, false)
  assert.equal(p.status, 'failed')
  assert.equal(p.injected_failure_type, 'other')
  assert.equal(p.offset, 2 * PAGE_SIZE)
  assert.equal(p.sort, 'duration_ms')
  assert.equal(p.order, 'asc')
  // local midnights, independent of the machine's time zone
  assert.equal(p.started_from, new Date(2026, 11, 1).toISOString())
  assert.equal(p.started_to, new Date(2026, 11, 7).toISOString()) // day after "to"
  assert.equal(toApiParams({ ...DEFAULT_LIST_STATE, outcome: 'correct' }).is_correct, true)
  // month rollover
  assert.equal(toApiParams({ ...DEFAULT_LIST_STATE, to: '2026-12-31' }).started_to, new Date(2027, 0, 1).toISOString())
})

test('filter changes reset to page 1; sorting toggles', () => {
  const s = { ...DEFAULT_LIST_STATE, page: 4 }
  assert.equal(withFilter(s, { outcome: 'wrong' }).page, 1)
  assert.equal(withFilter(s, { outcome: 'wrong' }).outcome, 'wrong')
  const byDuration = toggleSort(s, 'duration_ms')
  assert.deepEqual([byDuration.sort, byDuration.order, byDuration.page], ['duration_ms', 'desc', 1])
  assert.equal(toggleSort(byDuration, 'duration_ms').order, 'asc')
  assert.equal(toggleSort(toggleSort(byDuration, 'duration_ms'), 'duration_ms').order, 'desc')
  assert.equal(toggleSort(DEFAULT_LIST_STATE, 'started_at').order, 'asc')
})

test('active filter count and page count', () => {
  assert.equal(activeFilterCount(DEFAULT_LIST_STATE), 0)
  assert.equal(activeFilterCount({ ...DEFAULT_LIST_STATE, outcome: 'wrong', from: '2026-12-01', sort: 'duration_ms' }), 2)
  assert.equal(pageCount(0), 1)
  assert.equal(pageCount(25), 1)
  assert.equal(pageCount(26), 2)
})
