import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  blameText, jsonLines, marksFromDiff, parseAgentSearch, parseRunSearch, showValue, statusInfo, toSearch,
} from './drilldown.js'

test('jsonLines renders objects line by line with keys, depth and commas', () => {
  const lines = jsonLines({ a: 1, b: { c: 'x' } })
  assert.deepEqual(lines.map((l) => [l.depth, l.key, l.text, l.comma]), [
    [0, null, '{', false],
    [1, 'a', '1', true],
    [1, 'b', '{', false],
    [2, 'c', '"x"', false],
    [1, null, '}', false],
    [0, null, '}', false],
  ])
  assert.deepEqual(lines.map((l) => l.path), ['', 'a', 'b', 'b.c', 'b', ''])
})

test('jsonLines marks diff paths, and everything inside a marked object', () => {
  const marks = marksFromDiff([
    { path: 'args.order_id', kind: 'changed' },
    { path: 'confirmation', kind: 'added' },
  ])
  const lines = jsonLines({ args: { order_id: '1099', x: 1 }, confirmation: { id: 'C1' }, other: null }, marks)
  const mark = (path) => lines.filter((l) => l.path === path).map((l) => l.mark)
  assert.deepEqual(mark('args.order_id'), ['changed'])
  assert.deepEqual(mark('args.x'), [null])
  assert.deepEqual(mark('confirmation.id'), ['added'])
  assert.deepEqual(mark('confirmation'), ['added', 'added'])
  assert.deepEqual(mark('other'), [null])
})

test('jsonLines keeps short arrays inline and splits long ones', () => {
  assert.equal(jsonLines({ k: ['a', 'b'] })[1].text, '["a","b"]')
  const long = jsonLines({ k: ['x'.repeat(40), 'y'.repeat(40)] })
  assert.deepEqual(long.slice(1, 5).map((l) => l.text), ['[', `"${'x'.repeat(40)}"`, `"${'y'.repeat(40)}"`, ']'])
  assert.equal(jsonLines(null)[0].text, 'null')
  assert.equal(jsonLines({})[0].text, '{}')
})

test('URL state for Screen 2 <-> Screen 3', () => {
  assert.deepEqual(parseAgentSearch('?batch=b1'), { batch: 'b1' })
  assert.deepEqual(parseAgentSearch(''), { batch: null })
  assert.deepEqual(parseRunSearch('?agent=retriever&x=1'), { agent: 'retriever' })
  assert.deepEqual(parseRunSearch('?agent=%20'), { agent: null })
  assert.equal(toSearch({ batch: 'b1', none: null }), '?batch=b1')
  assert.equal(toSearch({}), '')
})

test('labels', () => {
  assert.equal(statusInfo('blamed').label, 'Blamed')
  assert.equal(statusInfo('mystery').label, 'mystery')
  assert.equal(blameText(1), '100%')
  assert.equal(blameText(null), 'not replayed')
  assert.equal(showValue('a'), "'a'")
  assert.equal(showValue(null), 'null')
  assert.equal(showValue({ a: 1 }), '{"a":1}')
  assert.equal(showValue('x'.repeat(100), 10), `'${'x'.repeat(8)}…`)
})
