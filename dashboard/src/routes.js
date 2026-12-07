// The dashboard's routes (CT-3.3.1), in match order. Screens:
//   /              Screen 1, trace list (CT-3.4)
//   /runs/:runId   Screen 2, trace detail / flow bar (CT-3.5)
//   /runs/:runId/agents/:role   Screen 3, agent drill-down (stub in CT-3.5.4, real in CT-4.1)
import { buildPath } from './router/match.js'

export const ROUTES = [
  { name: 'runs', path: '/' },
  { name: 'run', path: '/runs/:runId' },
  { name: 'agent', path: '/runs/:runId/agents/:role' },
]

export const paths = {
  runs: () => '/',
  run: (runId) => buildPath('/runs/:runId', { runId }),
  agent: (runId, role) => buildPath('/runs/:runId/agents/:role', { runId, role }),
}
