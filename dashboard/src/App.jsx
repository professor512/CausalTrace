import AppShell from './components/AppShell.jsx'
import NotFoundPage from './pages/NotFoundPage.jsx'
import RunDetailPage from './pages/RunDetailPage.jsx'
import RunListPage from './pages/RunListPage.jsx'
import { useLocation } from './router/history.js'
import { resolve } from './router/match.js'
import { ROUTES } from './routes.js'

export default function App() {
  const { pathname } = useLocation()
  const match = resolve(ROUTES, pathname)

  let page
  if (match?.route.name === 'runs') page = <RunListPage />
  else if (match?.route.name === 'run') page = <RunDetailPage key={match.params.runId} runId={match.params.runId} />
  else page = <NotFoundPage pathname={pathname} />

  return <AppShell section={match?.route.name === 'run' ? 'runs' : match?.route.name}>{page}</AppShell>
}
