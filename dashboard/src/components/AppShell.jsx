import Link from '../router/Link.jsx'
import { paths } from '../routes.js'
import ApiStatus from './ApiStatus.jsx'

function Mark() {
  // three agents, the middle one blamed
  return (
    <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden="true">
      <circle cx="4" cy="11" r="3" fill="#dcdcdc" />
      <circle cx="11" cy="11" r="3.5" fill="#9b1c22" />
      <circle cx="18" cy="11" r="3" fill="#dcdcdc" />
    </svg>
  )
}

export default function AppShell({ section, children }) {
  return (
    <div className="ct-shell">
      <header className="ct-header">
        <div className="ct-header__inner">
          <Link to={paths.runs()} className="ct-brand">
            <Mark />
            CausalTrace
          </Link>
          <nav className="ct-nav" aria-label="Main">
            <Link to={paths.runs()} aria-current={section === 'runs' ? 'page' : undefined}>
              Runs
            </Link>
            <Link to={paths.chat()} aria-current={section === 'chat' ? 'page' : undefined}>
              Try it
            </Link>
          </nav>
          <div className="ct-header__end">
            <ApiStatus />
          </div>
        </div>
      </header>
      <main className="ct-main">{children}</main>
    </div>
  )
}
