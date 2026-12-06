// The dashboard's routes (CT-3.3.1), in match order. Screens:
//   /              Screen 1, trace list (CT-3.4)
//   /runs/:runId   Screen 2, trace detail / flow bar (CT-3.5)
import { buildPath } from './router/match.js'

export const ROUTES = [
  { name: 'runs', path: '/' },
  { name: 'run', path: '/runs/:runId' },
]

export const paths = {
  runs: () => '/',
  run: (runId) => buildPath('/runs/:runId', { runId }),
}
