import assert from 'node:assert/strict'
import { test } from 'node:test'
import { ROUTES, paths } from '../routes.js'
import { buildPath, isModifiedClick, matchPath, resolve } from './match.js'

test('matches static and parameter segments', () => {
  assert.deepEqual(matchPath('/', '/'), {})
  assert.deepEqual(matchPath('/runs/:runId', '/runs/abc'), { runId: 'abc' })
  assert.deepEqual(matchPath('/runs/:runId', '/runs/abc/'), { runId: 'abc' }) // trailing slash
  assert.equal(matchPath('/runs/:runId', '/runs'), null)
  assert.equal(matchPath('/runs/:runId', '/runs/a/b'), null)
  assert.equal(matchPath('/runs/:runId', '/other/abc'), null)
  assert.equal(matchPath('/', '/runs'), null)
})

test('decodes parameters and rejects malformed escapes', () => {
  assert.deepEqual(matchPath('/runs/:runId', '/runs/a%20b'), { runId: 'a b' })
  assert.equal(matchPath('/runs/:runId', '/runs/%E0%A4%A'), null)
})

test('resolve picks the first matching route', () => {
  assert.equal(resolve(ROUTES, '/').route.name, 'runs')
  const m = resolve(ROUTES, '/runs/8b958fd0-c428-4023-8258-97c27a129697')
  assert.equal(m.route.name, 'run')
  assert.equal(m.params.runId, '8b958fd0-c428-4023-8258-97c27a129697')
  assert.equal(resolve(ROUTES, '/nope'), null)
  const a = resolve(ROUTES, '/runs/r1/agents/tool_caller')
  assert.equal(a.route.name, 'agent')
  assert.deepEqual(a.params, { runId: 'r1', role: 'tool_caller' })
  assert.equal(paths.agent('r1', 'critic'), '/runs/r1/agents/critic')
})

test('buildPath encodes and requires every parameter', () => {
  assert.equal(buildPath('/runs/:runId', { runId: 'a b/c' }), '/runs/a%20b%2Fc')
  assert.throws(() => buildPath('/runs/:runId', {}), /missing parameter "runId"/)
  assert.equal(paths.runs(), '/')
  assert.equal(paths.run('x1'), '/runs/x1')
  // round trip
  assert.deepEqual(matchPath('/runs/:runId', paths.run('a b/c')), { runId: 'a b/c' })
})

test('modified clicks are left to the browser', () => {
  const base = { defaultPrevented: false, button: 0, metaKey: false, altKey: false, ctrlKey: false, shiftKey: false }
  assert.equal(isModifiedClick(base), false)
  for (const k of ['metaKey', 'altKey', 'ctrlKey', 'shiftKey', 'defaultPrevented']) {
    assert.equal(isModifiedClick({ ...base, [k]: true }), true, k)
  }
  assert.equal(isModifiedClick({ ...base, button: 1 }), true)
})
