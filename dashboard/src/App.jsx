import AppShell from './components/AppShell.jsx'
import AgentPage from './pages/AgentPage.jsx'
import ChatPage from './pages/ChatPage.jsx'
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
  else if (match?.route.name === 'chat') page = <ChatPage />
  else if (match?.route.name === 'run') page = <RunDetailPage key={match.params.runId} runId={match.params.runId} />
  else if (match?.route.name === 'agent') {
    const { runId, role } = match.params
    page = <AgentPage key={`${runId}/${role}`} runId={runId} role={role} />
  }
  else page = <NotFoundPage pathname={pathname} />

  return <AppShell section={match ? (match.route.name === 'chat' ? 'chat' : 'runs') : undefined}>{page}</AppShell>
}
