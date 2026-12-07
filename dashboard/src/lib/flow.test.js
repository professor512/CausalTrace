import assert from 'node:assert/strict'
import { test } from 'node:test'
import { describeNode, explanationFor, flowEdges, flowNodes, LOW_CONFIDENCE, roleLabel, verdictSummary } from './flow.js'

const trace = ['planner', 'retriever', 'tool_caller', 'critic', 'executor'].map((r, i) => ({
  node_id: `n${i}`, agent_role: r, sequence_index: i,
}))
const batch = (over = {}) => ({
  replay_batch_id: 'b1', verdict: 'root_cause', primary_root_cause: 'retriever', root_causes: ['retriever'],
  nodes: trace.map((n) => ({
    node_id: n.node_id, agent_role: n.agent_role, blame: n.agent_role === 'retriever' ? 1 : 0,
    rank: n.agent_role === 'retriever' ? 1 : null, fixes: n.agent_role === 'retriever' ? 1 : 0, valid_trials: 1,
    outcome_after_intervention: n.agent_role === 'retriever', correction_failed: false,
    predicted_failure_type: n.agent_role === 'retriever' ? 'stale_retrieval' : null,
    failure_type_confidence: n.agent_role === 'retriever' ? 0.99 : null,
    replayed_final_output: { response_text: n.agent_role === 'retriever' ? 'No, outside the return window' : 'Yes' },
  })),
  ...over,
})

test('joins blame onto trace nodes in pipeline order', () => {
  const nodes = flowNodes([...trace].reverse(), batch())
  assert.deepEqual(nodes.map((n) => n.role), ['planner', 'retriever', 'tool_caller', 'critic', 'executor'])
  const r = nodes[1]
  assert.equal(r.blame, 1)
  assert.equal(r.blameText, '100%')
  assert.equal(r.fill, '#9b1c22')
  assert.equal(r.ink, '#ffffff')
  assert.ok(r.isRoot && r.isPrimary)
  assert.equal(r.failureTypeLabel, 'Stale retrieval')
  assert.equal(r.uncertain, false)
  assert.equal(r.replayedAnswer, 'No, outside the return window')
  assert.equal(nodes[0].fill, '#dcdcdc')
  assert.equal(nodes[0].isRoot, false)
  assert.equal(nodes[2].label, 'tool caller')
})

test('without a replay batch every node is gray and untested', () => {
  const nodes = flowNodes(trace, null)
  assert.ok(nodes.every((n) => !n.tested && n.blame === null && n.blameText === 'not replayed' && n.fill === '#dcdcdc'))
})

test('low-confidence tags are marked uncertain', () => {
  const b = batch()
  b.nodes[1].failure_type_confidence = LOW_CONFIDENCE - 0.01
  assert.equal(flowNodes(trace, b)[1].uncertain, true)
})

test('edges map trace edge ids', () => {
  assert.deepEqual(flowEdges([{ source_node_id: 'n0', target_node_id: 'n1' }]), [{ source: 'n0', target: 'n1' }])
  assert.deepEqual(flowEdges(undefined), [])
})

test('node descriptions for tooltips and screen readers', () => {
  const [p, r] = flowNodes(trace, batch())
  assert.match(describeNode(r), /retriever: 100% of the blame; .*1 of 1 trials; classified as Stale retrieval \(99% confidence\); root cause/)
  assert.match(describeNode(p), /planner: 0% of the blame/)
  assert.equal(describeNode(flowNodes(trace, null)[0]), 'planner: not replayed yet')
})

test('verdict summaries', () => {
  assert.equal(verdictSummary(null).kind, 'none')
  assert.equal(verdictSummary(batch()).title, 'Root cause: retriever')
  assert.equal(verdictSummary(batch({ root_causes: ['retriever', 'critic'] })).title, 'Root causes: retriever, critic')
  assert.equal(verdictSummary(batch({ verdict: 'joint_cause', root_causes: ['retriever', 'critic'] })).title,
    'Joint cause: retriever + critic')
  assert.equal(verdictSummary(batch({ verdict: 'not_failed', root_causes: [] })).tone, 'success')
  assert.equal(verdictSummary(batch({ verdict: 'unattributed', root_causes: [] })).title, 'No root cause found')
  assert.equal(verdictSummary(batch({ verdict: 'inconclusive', root_causes: [] })).kind, 'unknown')
  for (const v of ['root_cause', 'joint_cause', 'not_failed', 'inconclusive', 'unattributed']) {
    const s = verdictSummary(batch({ verdict: v }))
    assert.ok(s.icon && s.title && s.text && s.tone, v)
  }
})

test('only an explanation of this exact batch is used', () => {
  const ex = [{ explanation_id: 'e2', replay_batch_id: 'old' }, { explanation_id: 'e1', replay_batch_id: 'b1' }]
  assert.equal(explanationFor(ex, 'b1').explanation_id, 'e1')
  assert.equal(explanationFor(ex, 'b9'), null)
  assert.equal(explanationFor(ex, null), null)
  assert.equal(roleLabel('tool_caller'), 'tool caller')
})
