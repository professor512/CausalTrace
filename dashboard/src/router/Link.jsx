import { navigate } from './history.js'
import { isModifiedClick } from './match.js'

// An <a> that navigates client-side; cmd/ctrl/middle-click still open a new tab.
export default function Link({ to, replace = false, onClick, children, ...rest }) {
  function handleClick(event) {
    if (onClick) onClick(event)
    if (isModifiedClick(event) || rest.target === '_blank') return
    event.preventDefault()
    navigate(to, { replace })
  }
  return (
    <a href={to} onClick={handleClick} {...rest}>
      {children}
    </a>
  )
}
