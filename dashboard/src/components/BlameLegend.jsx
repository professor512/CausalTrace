import { BLAME_STEPS } from '../theme/tokens.js'

// Key for the blame color scale (gray = no blame -> dark red = all of it).
export default function BlameLegend() {
  return (
    <div className="ct-blame-legend" role="list" aria-label="Blame color scale">
      {BLAME_STEPS.map((step) => (
        <span
          key={step.max}
          role="listitem"
          className="ct-blame-chip"
          style={{ background: step.fill, color: step.ink }}
        >
          {step.label}
        </span>
      ))}
    </div>
  )
}
