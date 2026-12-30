import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { test } from 'node:test'
import type { CadEntity, Vec2 } from '../src/autocad/types.ts'

const require = createRequire(import.meta.url)
const jiti = require('jiti')(import.meta.url)
const { runBlockify } = jiti('../src/autocad/blockify.ts')

type Move = (p: Vec2) => Vec2

const NONE = new Set<string>()
// Three joined lines that cannot be turned onto their own mirror image.
const HOOK: [Vec2, Vec2][] = [
  [{ x: 0, y: 0 }, { x: 4, y: 0 }],
  [{ x: 0, y: 0 }, { x: 0, y: 2 }],
  [{ x: 0, y: 2 }, { x: 1, y: 2 }],
]

function line(id: string, a: Vec2, b: Vec2, layerId = '0'): CadEntity {
  return {
    id, type: 'line', layerId, color: 'ByLayer', linetype: 'ByLayer', lineweight: 0, transparency: 0,
    material: 'ByLayer', thickness: 0, x: a.x, y: a.y, x2: b.x, y2: b.y,
  } as CadEntity
}

function hook(name: string, move: Move, layerId = '0'): CadEntity[] {
  return HOOK.map(([a, b], i) => line(`${name}${i}`, move(a), move(b), layerId))
}

const shift = (dx: number, dy = 0): Move => (p) => ({ x: p.x + dx, y: p.y + dy })

function assertUnchanged(entities: CadEntity[], locked = NONE) {
  const res = runBlockify(entities, locked)
  assert.equal(res.blocksCreated, 0)
  assert.equal(res.instancesReplaced, 0)
  assert.deepEqual(res.newBlocks, {})
  assert.deepEqual(res.entities, entities)
  assert.equal(res.entitiesAfter, entities.length)
}

test('blockify: an empty document stays empty', () => {
  assertUnchanged([])
})

test('blockify: geometry on locked layers is left alone', () => {
  const a = hook('a', shift(0), 'L1')
  const b = hook('b', shift(20), 'L2')
  assertUnchanged([...a, ...b], new Set(['L1', 'L2']))
  // One free copy has nothing to pair with.
  assertUnchanged([...a, ...b], new Set(['L1']))
  assert.equal(runBlockify([...a, ...b], NONE).blocksCreated, 1)
})

test('blockify: small floating noise still matches, larger differences do not', () => {
  const nudged = (d: number) => {
    const copy = hook('b', shift(20))
    copy[2] = { ...copy[2], x2: copy[2].x2! + d }
    return [...hook('a', shift(0)), ...copy]
  }
  for (const noise of [1e-9, -1e-9, 0.01]) {
    const res = runBlockify(nudged(noise), NONE)
    assert.equal(res.blocksCreated, 1, `noise ${noise}`)
    assert.equal(res.instancesReplaced, 2, `noise ${noise}`)
  }
  assertUnchanged(nudged(0.2))
})

test('blockify: rotated and moved copies become inserts of one block', () => {
  const turned: Move = (p) => ({ x: 20 - p.y, y: 5 + p.x })
  const flipped: Move = (p) => ({ x: 40 - p.x, y: 9 - p.y })
  const res = runBlockify([...hook('a', shift(0)), ...hook('b', turned), ...hook('c', flipped)], NONE)

  assert.equal(res.blocksCreated, 1)
  assert.equal(res.instancesReplaced, 3)
  assert.equal(res.entitiesBefore, 9)
  assert.equal(res.entitiesAfter, 3)
  const [name] = Object.keys(res.newBlocks)
  assert.ok(res.entities.every((e: CadEntity) => e.type === 'block' && e.blockName === name))
  // Each insert has to put the block back exactly where its lines were.
  const near = (v: number | undefined, want: number) => assert.ok(Math.abs(v! - want) < 1e-9, `${v} is not ${want}`)
  const want = [
    { x: 2, y: 1, rot: 0 },
    { x: 19, y: 7, rot: Math.PI / 2 },
    { x: 38, y: 8, rot: Math.PI },
  ]
  res.entities.forEach((e: CadEntity, i: number) => {
    near(e.x, want[i].x)
    near(e.y, want[i].y)
    near(Math.cos(e.rotation!), Math.cos(want[i].rot))
    near(Math.sin(e.rotation!), Math.sin(want[i].rot))
  })
})

test('blockify: a mirrored copy is not merged, because an insert cannot mirror', () => {
  const mirrored: Move = (p) => ({ x: 20 - p.x, y: p.y })
  assertUnchanged([...hook('a', shift(0)), ...hook('b', mirrored)])

  // A shape that equals its mirror image is merged as usual.
  const vee = (name: string, dx: number) => [
    line(`${name}0`, { x: dx, y: 0 }, { x: dx + 2, y: 3 }),
    line(`${name}1`, { x: dx + 2, y: 3 }, { x: dx + 4, y: 0 }),
  ]
  assert.equal(runBlockify([...vee('a', 0), ...vee('b', 20)], NONE).instancesReplaced, 2)
})

test('blockify: the same shape in another size is not merged', () => {
  const doubled: Move = (p) => ({ x: 20 + 2 * p.x, y: 2 * p.y })
  assertUnchanged([...hook('a', shift(0)), ...hook('b', doubled)])
})
