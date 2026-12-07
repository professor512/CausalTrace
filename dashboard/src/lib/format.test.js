import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  correctness, failureLabel, formatDuration, formatPercent, formatTimestamp, rangeLabel, runStatus, shortId,
} from './format.js'

test('durations', () => {
  assert.equal(formatDuration(null), '—')
  assert.equal(formatDuration(850), '850 ms')
  assert.equal(formatDuration(0), '< 1 ms')
  assert.equal(formatDuration(0.4), '< 1 ms')
  assert.equal(formatDuration(1234), '1.2 s')
  assert.equal(formatDuration(120_000), '2 min')
  assert.equal(formatDuration(125_400), '2 min 5 s')
})

test('timestamps in a given zone', () => {
  assert.equal(formatTimestamp('2026-12-06T14:41:05Z', { timeZone: 'Asia/Calcutta' }), '2026-12-06 20:11:05')
  assert.equal(formatTimestamp('2026-12-06T14:41:05Z', { timeZone: 'UTC' }), '2026-12-06 14:41:05')
  assert.equal(formatTimestamp(null), '—')
  assert.equal(formatTimestamp('not a date'), '—')
})

test('ids and percentages', () => {
  assert.equal(shortId('8b958fd0-c428-4023-8258-97c27a129697'), '8b958fd0')
  assert.equal(shortId(null), '—')
  assert.equal(formatPercent(1), '100%')
  assert.equal(formatPercent(0.615, 1), '61.5%')
  assert.equal(formatPercent(undefined), '—')
  assert.equal(formatPercent(0), '0%')
  assert.equal(formatPercent(0.003), '<1%')
  assert.equal(formatPercent(0.0003, 1), '<0.1%')
  assert.equal(formatPercent(0.006), '1%')
})

test('status never relies on color alone', () => {
  for (const v of [true, false, null]) {
    const c = correctness(v)
    assert.ok(c.icon && c.label && c.tone)
  }
  assert.equal(correctness(false).tone, 'danger')
  assert.equal(correctness(true).tone, 'success')
  for (const s of ['completed', 'running', 'pending', 'failed', 'weird', undefined]) {
    const r = runStatus(s)
    assert.ok(r.icon && r.label && r.tone, String(s))
  }
})

test('failure labels and range labels', () => {
  assert.equal(failureLabel('stale_retrieval'), 'Stale retrieval')
  assert.equal(failureLabel('hallucinated_tool_arg'), 'Hallucinated tool argument')
  assert.equal(failureLabel(null), '—')
  assert.equal(failureLabel('new_type'), 'new_type')
  assert.equal(rangeLabel(0, 25, 29), '1–25 of 29')
  assert.equal(rangeLabel(25, 4, 29), '26–29 of 29')
  assert.equal(rangeLabel(0, 0, 0), '0 of 0')
})

test('test case labels', async () => {
  const { testCaseLabel } = await import('./format.js')
  assert.equal(testCaseLabel(null), 'ad hoc')
  assert.equal(testCaseLabel('golden-2'), 'golden-2')
  assert.equal(testCaseLabel('user-feedback-1234'), 'chat feedback')
})
