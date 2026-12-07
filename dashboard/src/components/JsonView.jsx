import { jsonLines } from '../lib/drilldown.js'

// Pretty JSON with highlighted paths (CT-4.1). `marks`: Map(path -> kind),
// kind one of changed/type/added/removed/harness. Each highlighted line also
// carries a text marker (screen readers, print) so colour is never alone.
const MARKER = { changed: '~', type: '≠', added: '+', removed: '−', harness: '⚑' }

export default function JsonView({ value, marks, label }) {
  const lines = jsonLines(value, marks)
  return (
    <pre className="ct-json ct-json--lines" aria-label={label}>
      {lines.map((l, i) => (
        <div key={i} className={l.mark ? `ct-json__line ct-json__line--${l.mark}` : 'ct-json__line'}>
          <span className="ct-json__marker" aria-hidden={l.mark ? undefined : 'true'}>
            {l.mark ? MARKER[l.mark] ?? '•' : ' '}
          </span>
          {'  '.repeat(l.depth)}
          {l.key !== null && <span className="ct-json__key">{JSON.stringify(l.key)}: </span>}
          <span>{l.text}</span>
          {l.comma ? ',' : ''}
        </div>
      ))}
    </pre>
  )
}
