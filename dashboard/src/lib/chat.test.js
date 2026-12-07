import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  answerOf, feedbackRequest, injectionHint, isFeedbackCase, loadTurns, MAX_TURNS, presetChips, restoreTurns,
  newTurnId, runRequest, saveTurns, topBlame, turnPhase,
} from './chat.js'

test('preset chips: feedback cases dropped, golden first, labelled', () => {
  const chips = presetChips([
    { name: 'injected-stale-retrieval-1', query: 'Q3', failure_type: 'stale_retrieval' },
    { name: 'user-feedback-abc', query: 'x', failure_type: null },
    { name: 'golden-2', query: 'Q2', failure_type: null },
    { name: 'golden-1', query: 'Q1', failure_type: null },
  ])
  assert.deepEqual(chips.map((c) => c.name), ['golden-1', 'golden-2', 'injected-stale-retrieval-1'])
  assert.equal(chips[0].tag, 'golden')
  assert.equal(chips[2].tag, 'Stale retrieval')
  assert.equal(chips[2].failureType, 'stale_retrieval')
  assert.deepEqual(presetChips(undefined), [])
})

test('run request from a preset or free text', () => {
  assert.deepEqual(runRequest({ preset: { name: 'golden-2' }, query: 'ignored', failureType: 'stale_retrieval' }),
    { test_case_name: 'golden-2', use_llm: false })
  assert.deepEqual(runRequest({ query: '  hi  ', failureType: '' }), { query: 'hi', use_llm: false })
  assert.deepEqual(runRequest({ query: 'q', failureType: 'schema_mismatch', useLlm: true }),
    { query: 'q', use_llm: true, injected_failure_type: 'schema_mismatch' })
})

test('answer text', () => {
  assert.equal(answerOf(null), null)
  assert.equal(answerOf({ final_output: { response_text: 'Yes' } }), 'Yes')
  assert.equal(answerOf({ final_output: { response_text: '', confirmation: { id: 1 } } }), 'Refund confirmation: {"id":1}')
  assert.equal(answerOf({ final_output: { error: 'boom' } }), 'boom')
  assert.equal(answerOf({ final_output: null }), '(no answer)')
})

test('feedback request validation', () => {
  assert.deepEqual(feedbackRequest({ verdict: 'correct' }), { body: { verdict: 'correct' }, error: null })
  assert.equal(feedbackRequest({ verdict: 'wrong', expected: '   ' }).body, null)
  assert.match(feedbackRequest({ verdict: 'wrong', expected: 'x'.repeat(501) }).error, /500/)
  assert.deepEqual(feedbackRequest({ verdict: 'wrong', expected: ' No ', match: 'contains' }).body,
    { verdict: 'wrong', expected_answer: 'No', match: 'contains' })
  assert.equal(feedbackRequest({ verdict: 'wrong', expected: 'No', match: 'weird' }).body.match, 'exact')
})

test('turn phases', () => {
  const run = (is_correct) => ({ run_id: 'r', is_correct })
  assert.equal(turnPhase({ busy: 'run' }), 'running')
  assert.equal(turnPhase({ busy: null, run: null }), 'error')
  assert.equal(turnPhase({ run: run(null) }), 'judge')
  assert.equal(turnPhase({ run: run(null), correcting: true }), 'correcting')
  assert.equal(turnPhase({ run: run(true) }), 'correct')
  assert.equal(turnPhase({ run: run(true), correcting: true }), 'correcting')
  assert.equal(turnPhase({ run: run(false) }), 'wrong')
  assert.equal(turnPhase({ run: run(false), busy: 'replay' }), 'replaying')
  assert.equal(turnPhase({ run: run(false), batch: { verdict: 'root_cause' } }), 'replayed')
})

test('top blame', () => {
  const batch = { nodes: [
    { agent_role: 'planner', blame: 0 },
    { agent_role: 'critic', blame: 0.25 },
    { agent_role: 'retriever', blame: 0.75, predicted_failure_type: 'stale_retrieval' },
  ] }
  assert.deepEqual(topBlame(batch), [
    { role: 'retriever', blame: 0.75, failureType: 'stale_retrieval' },
    { role: 'critic', blame: 0.25, failureType: null },
  ])
  assert.deepEqual(topBlame(null), [])
})

test('injection hints', () => {
  assert.match(injectionHint('stale_retrieval'), /return/)
  assert.equal(injectionHint(''), null)
})

test('turn ids are unique, even within the same millisecond', () => {
  const a = newTurnId(1000)
  const b = newTurnId(1000)
  assert.notEqual(a, b)
  assert.match(a, /^t[0-9a-z]+-\d+$/)
})

test('feedback case names', () => {
  assert.ok(isFeedbackCase('user-feedback-1'))
  assert.ok(!isFeedbackCase('golden-1'))
  assert.ok(!isFeedbackCase(null))
})

test('restore turns: bad input, in-flight turns, cap', () => {
  assert.deepEqual(restoreTurns('nope'), [])
  assert.deepEqual(restoreTurns('{"a":1}'), [])
  assert.deepEqual(restoreTurns(null), [])
  const [running, replaying] = restoreTurns(JSON.stringify([
    { id: 'a', query: 'q', busy: 'run', run: null },
    { id: 'b', query: 'q', busy: 'replay', run: { run_id: 'r' } },
    { id: 3, query: 'bad id' },
  ]))
  assert.equal(running.busy, null)
  assert.match(running.error, /reloaded/)
  assert.equal(replaying.busy, null)
  assert.equal(replaying.error, null)
  const many = Array.from({ length: MAX_TURNS + 5 }, (_, i) => ({ id: String(i), query: 'q' }))
  assert.equal(restoreTurns(JSON.stringify(many)).length, MAX_TURNS)
})

test('save/load round trip, and storage that throws', () => {
  const mem = new Map()
  const storage = { getItem: (k) => mem.get(k) ?? null, setItem: (k, v) => mem.set(k, v) }
  saveTurns([{ id: 'a', query: 'q', run: null, busy: null, error: null }], storage)
  assert.equal(loadTurns(storage)[0].id, 'a')
  const broken = { getItem: () => { throw new Error('denied') }, setItem: () => { throw new Error('full') } }
  assert.deepEqual(loadTurns(broken), [])
  assert.doesNotThrow(() => saveTurns([], broken))
  assert.deepEqual(loadTurns(undefined), [])
})
