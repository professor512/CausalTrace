import Card from '../components/Card.jsx'
import Link from '../router/Link.jsx'
import { paths } from '../routes.js'

export default function NotFoundPage({ pathname }) {
  return (
    <Card title="Page not found">
      <p>
        Nothing lives at <code>{pathname}</code>.
      </p>
      <p>
        <Link to={paths.runs()}>Back to runs</Link>
      </p>
    </Card>
  )
}
