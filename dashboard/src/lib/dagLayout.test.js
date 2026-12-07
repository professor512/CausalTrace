import assert from 'node:assert/strict'
import { test } from 'node:test'
import { DEFAULT_GEOMETRY as G, layoutDag, MIN_RENDER_SCALE, minRenderWidth } from './dagLayout.js'

const chain = (ids) => ({
  nodes: ids.map((id, i) => ({ id, sequence: i })),
  edges: ids.slice(1).map((id, i) => ({ source: ids[i], target: id })),
})

test('a chain lays out left to right in one row', () => {
  const { nodes, edges } = chain(['p', 'r', 't', 'c', 'e'])
  const l = layoutDag(nodes, edges)
  assert.deepEqual(l.nodes.map((n) => n.layer), [0, 1, 2, 3, 4])
  assert.ok(l.nodes.every((n) => n.row === 0 && n.y === l.nodes[0].y))
  for (let i = 1; i < 5; i += 1) assert.equal(l.nodes[i].x - l.nodes[i - 1].x, G.nodeWidth + G.gapX)
  assert.equal(l.width, 2 * G.padX + 5 * G.nodeWidth + 4 * G.gapX)
  assert.equal(l.height, G.padTop + G.nodeHeight + G.padBottom)
  // edges go from the right edge of the source to the left edge of the target, mid-height
  assert.deepEqual(l.edges[0].from, [l.nodes[0].x + G.nodeWidth, l.nodes[0].y + G.nodeHeight / 2])
  assert.deepEqual(l.edges[0].to, [l.nodes[1].x, l.nodes[1].y + G.nodeHeight / 2])
})

test('skipped stages just shorten the chain', () => {
  const { nodes, edges } = chain(['p', 't', 'c', 'e'])
  assert.equal(layoutDag(nodes, edges).nodes.length, 4)
})

test('input order does not matter; sequence does', () => {
  const { nodes, edges } = chain(['a', 'b', 'c'])
  const l = layoutDag([...nodes].reverse(), [...edges].reverse())
  assert.deepEqual(l.nodes.map((n) => n.id), ['a', 'b', 'c'])
  assert.deepEqual(l.nodes.map((n) => n.layer), [0, 1, 2])
})

test('fan-out and fan-in: longest-path layers, rows centred', () => {
  const nodes = ['a', 'b', 'c', 'd'].map((id, i) => ({ id, sequence: i }))
  const edges = [{ source: 'a', target: 'b' }, { source: 'a', target: 'c' }, { source: 'b', target: 'd' }, { source: 'c', target: 'd' }]
  const l = layoutDag(nodes, edges)
  const by = Object.fromEntries(l.nodes.map((n) => [n.id, n]))
  assert.deepEqual([by.a.layer, by.b.layer, by.c.layer, by.d.layer], [0, 1, 1, 2])
  assert.deepEqual([by.b.row, by.c.row], [0, 1])
  assert.equal(by.b.x, by.c.x)
  // single nodes are centred against the two-row column
  assert.equal(by.a.y + G.nodeHeight / 2, (by.b.y + by.c.y + G.nodeHeight) / 2)
  assert.equal(l.height, G.padTop + 2 * G.nodeHeight + G.gapY + G.padBottom)
})

test('a skip edge pushes the target to the longest path', () => {
  const nodes = ['a', 'b', 'c'].map((id, i) => ({ id, sequence: i }))
  const l = layoutDag(nodes, [{ source: 'a', target: 'c' }, { source: 'a', target: 'b' }, { source: 'b', target: 'c' }])
  assert.deepEqual(l.nodes.map((n) => n.layer), [0, 1, 2])
})

test('unknown endpoints and self-loops are ignored; cycles keep every node', () => {
  const nodes = ['a', 'b', 'c'].map((id, i) => ({ id, sequence: i }))
  const l = layoutDag(nodes, [{ source: 'a', target: 'zz' }, { source: 'a', target: 'a' }, { source: 'b', target: 'c' }, { source: 'c', target: 'b' }])
  assert.equal(l.edges.length, 2)
  assert.equal(l.nodes.length, 3)
  assert.equal(new Set(l.nodes.map((n) => `${n.layer}:${n.row}`)).size, 3) // no overlaps
})

test('empty graph', () => {
  const l = layoutDag([], [])
  assert.deepEqual(l.nodes, [])
  assert.ok(l.width > 0 && l.height > 0)
})

// ---- CT-4.5.2: 10+ node DAGs ----------------------------------------------
function chainOf(n) {
  const nodes = Array.from({ length: n }, (_, i) => ({ id: `n${i}`, sequence: i }))
  const edges = nodes.slice(1).map((nd, i) => ({ source: `n${i}`, target: nd.id }))
  return { nodes, edges }
}

// fan-out / fan-in "diamonds": a -> (k parallel) -> b -> (k parallel) -> c ...
function diamonds(stages, k) {
  const nodes = []
  const edges = []
  let seq = 0
  let prev = 'j0'
  nodes.push({ id: prev, sequence: seq++ })
  for (let s = 1; s <= stages; s += 1) {
    const join = `j${s}`
    for (let i = 0; i < k; i += 1) {
      const id = `s${s}p${i}`
      nodes.push({ id, sequence: seq++ })
      edges.push({ source: prev, target: id }, { source: id, target: join })
    }
    nodes.push({ id: join, sequence: seq++ })
    prev = join
  }
  return { nodes, edges }
}

function assertSaneLayout(l, nodes) {
  assert.equal(l.nodes.length, nodes.length)
  assert.equal(new Set(l.nodes.map((n) => `${n.x}:${n.y}`)).size, nodes.length) // no two boxes overlap
  for (const e of l.edges) assert.ok(e.to[0] > e.from[0], 'every edge points right')
  for (const n of l.nodes) {
    assert.ok(n.x >= 0 && n.x + l.box.width <= l.width)
    assert.ok(n.y >= 0 && n.y + l.box.height <= l.height)
  }
}

for (const n of [10, 25, 50, 200]) {
  test(`a ${n}-node chain lays out in one row, quickly`, () => {
    const { nodes, edges } = chainOf(n)
    const t0 = performance.now()
    const l = layoutDag(nodes, edges)
    const ms = performance.now() - t0
    assertSaneLayout(l, nodes)
    assert.deepEqual(l.nodes.map((x) => x.layer), nodes.map((_, i) => i))
    assert.ok(ms < 50, `${ms.toFixed(1)} ms`)
  })
}

test('fan-out / fan-in DAGs of 10 to 300+ nodes', () => {
  for (const [stages, k] of [[3, 2], [5, 4], [20, 15]]) {
    const { nodes, edges } = diamonds(stages, k)
    const t0 = performance.now()
    const l = layoutDag(nodes, edges)
    const ms = performance.now() - t0
    assertSaneLayout(l, nodes)
    assert.equal(Math.max(...l.nodes.map((x) => x.layer)), 2 * stages)
    assert.equal(Math.max(...l.nodes.map((x) => x.row)), k - 1)
    assert.ok(ms < 50, `${nodes.length} nodes: ${ms.toFixed(1)} ms`)
  }
})

test('a long DAG is never drawn below the minimum scale (it scrolls instead)', () => {
  const five = layoutDag(...Object.values(chainOf(5)))
  const twenty = layoutDag(...Object.values(chainOf(20)))
  assert.equal(minRenderWidth(twenty), Math.round(twenty.width * MIN_RENDER_SCALE))
  assert.ok(minRenderWidth(five) < 1000) // today's 5-agent runs still fit a laptop card unscrolled
})
