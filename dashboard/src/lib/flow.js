// View model for Screen 2 (CT-3.5): joins a run's trace nodes with its
// replay batch (blame, failure types) and describes the verdict. Pure:
// flow.test.js. Components only render what this returns.
import { blameColor, blameInk } from '../theme/tokens.js'
import { failureLabel, formatPercent } from './format.js'

// Classifier tags below this confidence are shown as uncertain
// (docs/CausalTrace_Failure_Classifier.md §9).
export const LOW_CONFIDENCE = 0.8

export const roleLabel = (role) => (role ? role.replace(/_/g, ' ') : '—')

// trace nodes (+ optional batch) -> one entry per node, pipeline order
export function flowNodes(traceNodes, batch) {
  const byId = new Map((batch?.nodes ?? []).map((n) => [n.node_id, n]))
  const roots = new Set(batch?.root_causes ?? [])
  return [...(traceNodes ?? [])]
    .sort((a, b) => a.sequence_index - b.sequence_index)
    .map((n) => {
      const b = byId.get(n.node_id)
      const blame = b ? b.blame : null
      const type = b?.predicted_failure_type ?? null
      const confidence = b?.failure_type_confidence ?? null
      return {
        id: n.node_id,
        role: n.agent_role,
        label: roleLabel(n.agent_role),
        sequence: n.sequence_index,
        tested: Boolean(b),
        blame,
        blameText: blame === null ? 'not replayed' : formatPercent(blame),
        fill: blame === null ? blameColor(0) : blameColor(blame),
        ink: blame === null ? blameInk(0) : blameInk(blame),
        isRoot: roots.has(n.agent_role),
        isPrimary: batch?.primary_root_cause === n.agent_role,
        rank: b?.rank ?? null,
        fixes: b?.fixes ?? null,
        validTrials: b?.valid_trials ?? null,
        outcomeAfter: b?.outcome_after_intervention ?? null,
        correctionFailed: Boolean(b?.correction_failed),
        failureType: type,
        failureTypeLabel: type ? failureLabel(type) : null,
        confidence,
        uncertain: type !== null && confidence !== null && confidence < LOW_CONFIDENCE,
        replayedAnswer: b?.replayed_final_output?.response_text ?? null,
      }
    })
}

// trace edges -> layout edges (by node id)
export function flowEdges(traceEdges) {
  return (traceEdges ?? []).map((e) => ({ source: e.source_node_id, target: e.target_node_id }))
}

// One-line description of a flow node for tooltips / screen readers.
export function describeNode(n) {
  if (!n.tested) return `${n.label}: not replayed yet`
  const parts = [`${n.label}: ${n.blameText} of the blame`]
  if (n.validTrials) parts.push(`correcting it alone fixed the answer in ${n.fixes} of ${n.validTrials} trials`)
  if (n.correctionFailed) parts.push('its correction failed')
  if (n.failureTypeLabel) {
    parts.push(`classified as ${n.failureTypeLabel} (${formatPercent(n.confidence)} confidence${n.uncertain ? ', uncertain' : ''})`)
  }
  if (n.isRoot) parts.push(n.isPrimary ? 'root cause' : 'also a root cause')
  return parts.join('; ')
}

// What the root-cause card leads with, per verdict.
export function verdictSummary(batch, nodes = []) {
  if (!batch) {
    return {
      kind: 'none', tone: 'neutral', icon: '○', title: 'Not replayed yet',
      text: 'Replay with fix to correct each agent in turn and find which one caused the failure.',
    }
  }
  const roots = (batch.root_causes ?? []).map(roleLabel)
  switch (batch.verdict) {
    case 'root_cause':
      return {
        kind: 'root', tone: 'danger', icon: '✕',
        title: roots.length > 1 ? `Root causes: ${roots.join(', ')}` : `Root cause: ${roots[0]}`,
        text: roots.length > 1
          ? 'Correcting any one of these agents alone makes the final answer correct.'
          : `Correcting only the ${roots[0]} makes the final answer correct.`,
      }
    case 'joint_cause':
      return {
        kind: 'root', tone: 'danger', icon: '✕', title: `Joint cause: ${roots.join(' + ')}`,
        text: 'No single correction fixes the answer, but correcting these agents together does.',
      }
    case 'not_failed':
      return {
        kind: 'ok', tone: 'success', icon: '✓', title: 'The final answer was correct',
        text: 'There is no failure to attribute.',
      }
    case 'inconclusive':
      return {
        kind: 'unknown', tone: 'warning', icon: '!', title: 'Inconclusive',
        text: `Corrections could not be completed for enough agents (${nodes.filter((n) => n.correctionFailed).length} failed). Try the other corrector or more trials.`,
      }
    default: // unattributed
      return {
        kind: 'unknown', tone: 'warning', icon: '!', title: 'No root cause found',
        text: 'The final answer was wrong, but no correction fixed it. The failure may lie outside the tested agents.',
      }
  }
}

// The latest explanation that belongs to this exact replay batch.
export function explanationFor(explanations, batchId) {
  if (!batchId) return null
  return (explanations ?? []).find((e) => e.replay_batch_id === batchId) ?? null
}
