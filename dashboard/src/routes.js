// The dashboard's routes (CT-3.3.1), in match order. Screens:
//   /              Screen 1, trace list (CT-3.4)
//   /runs/:runId   Screen 2, trace detail / flow bar (CT-3.5)
//   /runs/:runId/agents/:role   Screen 3, agent drill-down (CT-4.1)
// Query state: Screen 2 ?agent=<role> (selected agent), Screen 3 ?batch=<id>
// (the replay batch Screen 2 showed; default: the newest).
import { toSearch } from './lib/drilldown.js'
import { buildPath } from './router/match.js'

export const ROUTES = [
  { name: 'runs', path: '/' },
  { name: 'run', path: '/runs/:runId' },
  { name: 'agent', path: '/runs/:runId/agents/:role' },
]

export const paths = {
  runs: () => '/',
  run: (runId, { agent } = {}) => buildPath('/runs/:runId', { runId }) + toSearch({ agent }),
  agent: (runId, role, { batch } = {}) =>
    buildPath('/runs/:runId/agents/:role', { runId, role }) + toSearch({ batch }),
}
