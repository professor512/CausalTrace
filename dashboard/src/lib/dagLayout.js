// Left-to-right layered layout for an agent execution DAG (CT-3.5.1).
//
//   const layout = layoutDag(nodes, edges)
//   layout.nodes  -> [{ id, layer, row, x, y }]      top-left corner of each node box
//   layout.edges  -> [{ source, target, from: [x, y], to: [x, y] }]
//   layout.width, layout.height, layout.box (node size)
//
// Layer = longest path from a source node (so a node always sits right of
// everything it depends on); order within a layer = sequence_index. v1 traces
// are chains (one `sequential` edge between consecutive nodes), but skipped
// stages, fan-out and fan-in all lay out correctly. Edges to unknown nodes
// are ignored; if the graph has a cycle, the remaining nodes fall back to
// pipeline order so nothing disappears. Pure: dagLayout.test.js.

export const DEFAULT_GEOMETRY = {
  nodeWidth: 136,
  nodeHeight: 64,
  gapX: 56,
  gapY: 28,
  padTop: 28, // room for the "ROOT CAUSE" label
  padBottom: 30, // room for the failure-type label
  padX: 6,
}

// CT-4.5.2: the flow bar scales its SVG to the card's width, which made a
// long DAG unreadably small (a 20-agent chain at 30%). It never draws below
// this scale; past that, the card scrolls sideways instead.
export const MIN_RENDER_SCALE = 0.75

export const minRenderWidth = (layout) => Math.round(layout.width * MIN_RENDER_SCALE)

export function layoutDag(nodes, edges, geometry = {}) {
  const g = { ...DEFAULT_GEOMETRY, ...geometry }
  const ordered = [...nodes].sort(
    (a, b) => (a.sequence ?? 0) - (b.sequence ?? 0) || String(a.id).localeCompare(String(b.id)),
  )
  const ids = new Set(ordered.map((n) => n.id))
  const valid = edges.filter((e) => ids.has(e.source) && ids.has(e.target) && e.source !== e.target)

  const incoming = new Map(ordered.map((n) => [n.id, 0]))
  const out = new Map(ordered.map((n) => [n.id, []]))
  for (const e of valid) {
    incoming.set(e.target, incoming.get(e.target) + 1)
    out.get(e.source).push(e.target)
  }

  // Kahn's algorithm in pipeline order; layer = longest path from a source
  const layer = new Map()
  const queue = ordered.filter((n) => incoming.get(n.id) === 0).map((n) => n.id)
  for (const id of queue) layer.set(id, 0)
  const remaining = new Map(incoming)
  // index pointer, not queue.shift(): linear in nodes + edges (CT-4.5.2)
  for (let head = 0; head < queue.length; head += 1) {
    const id = queue[head]
    for (const next of out.get(id)) {
      layer.set(next, Math.max(layer.get(next) ?? 0, layer.get(id) + 1))
      remaining.set(next, remaining.get(next) - 1)
      if (remaining.get(next) === 0) queue.push(next)
    }
  }
  // nodes on a cycle: append after everything else, in pipeline order
  let maxLayer = Math.max(-1, ...layer.values())
  for (const n of ordered) {
    if (!layer.has(n.id) || remaining.get(n.id) > 0) {
      maxLayer += 1
      layer.set(n.id, maxLayer)
    }
  }

  const layers = []
  for (const n of ordered) {
    const l = layer.get(n.id)
    ;(layers[l] ??= []).push(n.id)
  }
  const columns = layers.filter(Boolean)
  const maxRows = Math.max(1, ...columns.map((c) => c.length))
  const innerHeight = maxRows * g.nodeHeight + (maxRows - 1) * g.gapY

  const pos = new Map()
  columns.forEach((column, col) => {
    const colHeight = column.length * g.nodeHeight + (column.length - 1) * g.gapY
    const offset = (innerHeight - colHeight) / 2
    column.forEach((id, row) => {
      pos.set(id, {
        id,
        layer: col,
        row,
        x: g.padX + col * (g.nodeWidth + g.gapX),
        y: g.padTop + offset + row * (g.nodeHeight + g.gapY),
      })
    })
  })

  const cols = Math.max(1, columns.length)
  return {
    nodes: ordered.map((n) => pos.get(n.id)),
    edges: valid.map((e) => {
      const s = pos.get(e.source)
      const t = pos.get(e.target)
      return {
        source: e.source,
        target: e.target,
        from: [s.x + g.nodeWidth, s.y + g.nodeHeight / 2],
        to: [t.x, t.y + g.nodeHeight / 2],
      }
    }),
    width: g.padX * 2 + cols * g.nodeWidth + (cols - 1) * g.gapX,
    height: g.padTop + innerHeight + g.padBottom,
    box: { width: g.nodeWidth, height: g.nodeHeight },
  }
}
