import { linkHorizontal } from 'd3'
import { useId, useMemo } from 'react'
import { layoutDag, minRenderWidth } from '../lib/dagLayout.js'
import { describeNode } from '../lib/flow.js'
import { INK } from '../theme/tokens.js'

const link = linkHorizontal()

// Screen 2 flow bar (CT-3.5.1 / 3.5.2): the run's agents left to right, each
// filled by its blame on the validated gray -> red scale, with the blame % in
// the box (color never carries the value alone), a ring + label on root
// causes, and the predicted failure type underneath. React renders the SVG;
// D3 computes the edge paths from the layout. Nodes are buttons: click or
// Enter/Space selects one.
export default function FlowBar({ nodes, edges, selectedId, onSelect }) {
  const arrowId = useId().replace(/:/g, '')
  const layout = useMemo(
    () => layoutDag(nodes.map((n) => ({ id: n.id, sequence: n.sequence })), edges),
    [nodes, edges],
  )
  const byId = new Map(nodes.map((n) => [n.id, n]))
  const { width: w, height: h } = layout.box

  function onKey(event, id) {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      onSelect(id)
    }
  }

  return (
    <svg
      className="ct-flow"
      viewBox={`0 0 ${layout.width} ${layout.height}`}
      style={{ maxWidth: layout.width, minWidth: minRenderWidth(layout) }}
      role="group"
      aria-label="Agent flow, colored by blame"
    >
      <defs>
        <marker id={arrowId} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
          <path d="M0,0 L8,4 L0,8 z" fill={INK.baseline} />
        </marker>
      </defs>
      {layout.edges.map((e) => (
        <path
          key={`${e.source}-${e.target}`}
          className="ct-flow__edge"
          d={link({ source: e.from, target: [e.to[0] - 2, e.to[1]] })}
          markerEnd={`url(#${arrowId})`}
        />
      ))}
      {layout.nodes.map((p) => {
        const n = byId.get(p.id)
        const selected = n.id === selectedId
        const description = describeNode(n)
        return (
          <g
            key={n.id}
            className="ct-flow__node"
            transform={`translate(${p.x},${p.y})`}
            role="button"
            tabIndex={0}
            aria-pressed={selected}
            aria-label={description}
            onClick={() => onSelect(n.id)}
            onKeyDown={(e) => onKey(e, n.id)}
          >
            <title>{description}</title>
            {n.isRoot && (
              <>
                <rect x={-4} y={-4} width={w + 8} height={h + 8} rx={11} className="ct-flow__ring" />
                <text x={w / 2} y={-11} className="ct-flow__root-label">
                  {n.isPrimary ? 'ROOT CAUSE' : 'ALSO ROOT CAUSE'}
                </text>
              </>
            )}
            <rect
              width={w}
              height={h}
              rx={8}
              fill={n.fill}
              className={selected ? 'ct-flow__box ct-flow__box--selected' : 'ct-flow__box'}
            />
            <text x={w / 2} y={27} fill={n.ink} className="ct-flow__role">
              {n.label}
            </text>
            <text x={w / 2} y={46} fill={n.ink} className="ct-flow__blame">
              {n.blameText}
            </text>
            {n.failureTypeLabel && (
              <text x={w / 2} y={h + 19} className="ct-flow__type">
                {n.failureTypeLabel}
                {n.uncertain ? ' (uncertain)' : ''}
              </text>
            )}
          </g>
        )
      })}
    </svg>
  )
}
