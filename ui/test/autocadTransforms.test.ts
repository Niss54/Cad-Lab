import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { describe, it } from 'node:test'

const require = createRequire(import.meta.url)
const jiti = require('jiti')(import.meta.url)

const { createDocument, hatchFill, mirrorEntity, rotateEntity } = jiti('../src/autocad/geometry.ts')
const { exportDocToDxf, exportDocToSvg, importDxfText } = jiti('../src/autocad/dxfIO.ts')
const { computeDrawingDiff } = jiti('../src/autocad/drawingDiff.ts')

const base = { id: 'e1', layerId: '0', color: 'ByLayer', linetype: 'Continuous', lineweight: 0, transparency: 0, material: '', thickness: 0 }
const O = { x: 0, y: 0 }
const Y = { x: 0, y: 1 }
const QUARTER = Math.PI / 2

// Rounds, so that 6e-17 is 0, and leaves out the sign of zero.
const near = (v: unknown): unknown =>
  typeof v === 'number' ? Math.round(v * 1e6) / 1e6 + 0
    : Array.isArray(v) ? v.map(near)
      : v && typeof v === 'object' ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, near(x)]))
        : v
const has = (actual: object, expected: object) => {
  const picked = Object.fromEntries(Object.keys(expected).map((k) => [k, (actual as Record<string, unknown>)[k]]))
  assert.deepEqual(near(picked), expected)
}

describe('rotateEntity and mirrorEntity', () => {
  it('move both ends of a leader', () => {
    const leader = { ...base, type: 'leader', x: 1, y: 0, x2: 3, y2: 1, text: 'Note' }
    has(rotateEntity(leader, O, QUARTER), { type: 'leader', x: 0, y: 1, x2: -1, y2: 3, text: 'Note' })
    has(mirrorEntity(leader, O, Y), { type: 'leader', x: -1, y: 0, x2: -3, y2: 1, text: 'Note' })
  })

  it('move the vertex and both arms of an angular dimension', () => {
    const dim = { ...base, type: 'angular_dim', x: 1, y: 1, x2: 4, y2: 1, x3: 1, y3: 3 }
    has(rotateEntity(dim, O, QUARTER), { x: -1, y: 1, x2: -1, y2: 4, x3: -3, y3: 1 })
    has(mirrorEntity(dim, O, Y), { x: -1, y: 1, x2: -4, y2: 1, x3: -1, y3: 3 })
  })

  it('keep a revision cloud around the same corners', () => {
    const cloud = { ...base, type: 'revcloud', x: 1, y: 2, w: 4, h: 1 }
    has(rotateEntity(cloud, O, QUARTER), { type: 'revcloud', x: -3, y: 1, w: 1, h: 4 })
    has(rotateEntity(cloud, O, Math.PI), { x: -5, y: -3, w: 4, h: 1 })
    has(mirrorEntity(cloud, O, Y), { x: -5, y: 2, w: 4, h: 1 })
    has(mirrorEntity(cloud, O, { x: 1, y: 1 }), { x: 2, y: 1, w: 1, h: 4 })
  })

  it('use the given centre and axis, not only the origin', () => {
    const leader = { ...base, type: 'leader', x: 1, y: 0, x2: 3, y2: 1, text: 'Note' }
    has(rotateEntity(leader, { x: 1, y: 1 }, QUARTER), { x: 2, y: 1, x2: 1, y2: 3, rotation: undefined })
    has(mirrorEntity(leader, { x: 5, y: 2 }, { x: 5, y: 7 }), { x: 9, y: 0, x2: 7, y2: 1 })
    has(rotateEntity({ ...base, type: 'polygon', x: 2, y: 0, r: 1, points: [{ x: 3, y: 0 }] }, O, QUARTER), { x: 0, y: 2, points: [{ x: 0, y: 3 }] })
    has(rotateEntity({ ...base, type: 'line', x: 3, y: 4 }, { x: 10, y: 0 }, QUARTER), { x2: 10, y2: -10 })
  })

  it('keep the size of a rectangle that is mirrored across a slanted axis', () => {
    const rect = { ...base, type: 'rect', x: 0, y: 0, w: 4, h: 4, hatchPattern: 'brick' }
    const axis = { x: Math.cos(Math.PI / 8), y: Math.sin(Math.PI / 8) }
    const s = near(Math.SQRT2 * 2) as number
    has(mirrorEntity(rect, O, axis), {
      type: 'polyline', closed: true, hatchPattern: 'brick',
      points: [{ x: 0, y: 0 }, { x: s, y: s }, { x: near(2 * Math.SQRT2 * 2), y: 0 }, { x: s, y: -s }],
    })
    has(mirrorEntity(rect, { x: 5, y: 0 }, { x: 5, y: 1 }), { type: 'rect', x: 6, y: 0, w: 4, h: 4 })
    has(mirrorEntity(rect, { x: 1, y: 0 }, { x: 2, y: 1 }), { type: 'rect', x: 1, y: -1, w: 4, h: 4 })
  })

  it('move the pattern lines, holes and centroid of a hatch with its outline', () => {
    const hatch = {
      ...base, type: 'hatch', hatchPattern: 'ansi31', points: [{ x: 0, y: 0 }, { x: 4, y: 0 }, { x: 4, y: 2 }],
      holes: [[{ x: 3, y: 1 }]], hatchLines: [{ x1: 1, y1: 0, x2: 2, y2: 1 }], hatchCentroid: { x: 2, y: 1 },
    }
    has(rotateEntity(hatch, O, QUARTER), {
      points: [{ x: 0, y: 0 }, { x: 0, y: 4 }, { x: -2, y: 4 }], holes: [[{ x: -1, y: 3 }]],
      hatchLines: [{ x1: 0, y1: 1, x2: -1, y2: 2 }], hatchCentroid: { x: -1, y: 2 },
    })
    has(mirrorEntity(hatch, O, Y), {
      points: [{ x: 0, y: 0 }, { x: -4, y: 0 }, { x: -4, y: 2 }], holes: [[{ x: -3, y: 1 }]],
      hatchLines: [{ x1: -1, y1: 0, x2: -2, y2: 1 }], hatchCentroid: { x: -2, y: 1 },
    })
    // The line of ANSI31 runs at 45 degrees plus hatchAngle, which is what the DXF export writes.
    const drawn = (h: { hatchLines: { x1: number; y1: number; x2: number; y2: number }[] }) => {
      const [l] = h.hatchLines
      return (Math.atan2(l.y2 - l.y1, l.x2 - l.x1) * 180) / Math.PI
    }
    const slanted = { x: 3, y: 1 }
    for (const h of [rotateEntity(hatch, slanted, 0.4), mirrorEntity(hatch, O, Y), mirrorEntity(hatch, O, slanted)]) {
      const off = (drawn(h) - (45 + h.hatchAngle)) / 180
      assert.ok(Math.abs(off - Math.round(off)) < 1e-9)
    }
    assert.deepEqual(hatch.hatchLines, [{ x1: 1, y1: 0, x2: 2, y2: 1 }]) // the original stays
  })

  it('turn a block, and reflect it instead of only moving it', () => {
    const door = { ...base, type: 'block', blockName: 'Door', x: 2, y: 1, rotation: 0.3, scale: 2 }
    has(rotateEntity(door, O, QUARTER), { x: -1, y: 2, rotation: near(0.3 + QUARTER) as number, mirrored: undefined })
    has(mirrorEntity(door, O, Y), { x: -2, y: 1, mirrored: true, scale: 2 })
    // Any corner of the block has to land where a mirror would put it.
    const place = (b: { x: number; y: number; rotation: number; scale: number; mirrored?: boolean }, px: number, py: number) => {
      const lx = px * b.scale, ly = py * b.scale * (b.mirrored ? -1 : 1)
      return { x: b.x + lx * Math.cos(b.rotation) - ly * Math.sin(b.rotation), y: b.y + lx * Math.sin(b.rotation) + ly * Math.cos(b.rotation) }
    }
    for (const [a, b] of [[O, Y], [{ x: 1, y: 2 }, { x: 4, y: 3 }]]) {
      const mirrored = mirrorEntity(door, a, b)
      for (const [px, py] of [[-0.45, -0.45], [0.45, -0.45], [0.1, 0.4]]) {
        const p = place(door, px, py)
        const wanted = mirrorEntity({ ...base, type: 'point', ...p }, a, b)
        assert.deepEqual(near(place(mirrored, px, py)), near({ x: wanted.x, y: wanted.y }))
      }
      const back = mirrorEntity(mirrored, a, b)
      assert.equal(Boolean(back.mirrored), false)
      for (const f of [Math.cos, Math.sin]) assert.equal(near(f(back.rotation)), near(f(0.3)))
    }
  })

  it('keep the hatch of a rotated rectangle', () => {
    const rect = { ...base, type: 'rect', x: 0, y: 0, w: 4, h: 2, hatchPattern: 'brick', hatchScale: 2 }
    has(rotateEntity(rect, O, QUARTER), { type: 'polyline', closed: true, hatchPattern: 'brick', hatchScale: 2 })
  })
})

describe('hatch fills', () => {
  it('has a canvas fill for the patterns that the canvas defines', () => {
    assert.deepEqual(hatchFill({ ...base, type: 'polyline', hatchPattern: 'brick' }, 'red'), { fill: 'url(#hatch-brick)', fillOpacity: 1 })
    assert.deepEqual(hatchFill({ ...base, type: 'polyline', hatchPattern: 'solid' }, 'red'), { fill: 'red', fillOpacity: 0.72 })
    assert.equal(hatchFill({ ...base, type: 'polyline' }, 'red'), null)
    assert.equal(hatchFill({ ...base, type: 'polyline', hatchPattern: 'honey' }, 'red'), null)
  })

  const docWith = (...entities: object[]) => ({ ...createDocument(), entities })
  const rect = { ...base, type: 'rect', x: 0, y: 0, w: 4, h: 2, hatchPattern: 'brick' }

  it('are in the SVG and DXF of a rotated rectangle, and not of an open polyline', () => {
    const turned = rotateEntity(rect, O, 0.5)
    assert.match(exportDocToSvg(docWith(turned)), /<polygon [^>]*fill="url\(#plt-pat-1\)"/)
    assert.match(exportDocToDxf(docWith(turned)), /\nHATCH\r?\n/)
    const open = { ...turned, closed: false }
    assert.match(exportDocToSvg(docWith(open)), /<polyline [^>]*fill="none"/)
    assert.doesNotMatch(exportDocToDxf(docWith(open)), /\nHATCH\r?\n/)
  })

  it('and a mirrored block survive the export', () => {
    const chair = { ...base, type: 'block', blockName: 'Chair', x: 2, y: 1, rotation: 0.5, scale: 2 }
    const doc = docWith(mirrorEntity(chair, O, Y))
    assert.match(exportDocToSvg(doc), /scale\(2, -2\)/)
    const [read] = importDxfText(exportDocToDxf(doc), doc.layers).filter((e: { type: string }) => e.type === 'block')
    has(read, { mirrored: true, scale: 2, x: -2, y: 1 })
    assert.ok(Math.abs(Math.cos(read.rotation) - Math.cos(Math.PI - 0.5)) < 1e-3)
  })

  it('read blocks that other programs mirrored with a negative scale', () => {
    const insert = (...scales: string[]) => {
      const dxf = ['0', 'SECTION', '2', 'ENTITIES', '0', 'INSERT', '8', '0', '2', 'Door', '10', '5', '20', '5', ...scales, '0', 'ENDSEC', '0', 'EOF'].join('\n')
      return importDxfText(dxf, createDocument().layers)[0]
    }
    // The y scale is 1 when a file leaves it out.
    for (const scales of [['41', '-1'], ['41', '-1', '42', '1']]) has(insert(...scales), { mirrored: true, scale: 1, rotation: near(Math.PI) as number })
    has(insert('41', '2', '42', '-2'), { mirrored: true, scale: 2, rotation: 0 })
    has(insert('41', '2'), { mirrored: undefined, scale: 2, rotation: 0 })
    has(insert('41', '-1', '42', '-1'), { mirrored: undefined, scale: -1, rotation: 0 })
  })

  it('count a mirrored block as a change of the drawing', () => {
    const chair = { ...base, type: 'block', blockName: 'Chair', x: 2, y: 1, rotation: 0, scale: 1 }
    const diff = computeDrawingDiff([chair], [{ ...chair, mirrored: true }])
    assert.equal(diff.unchangedCount, 0)
  })
})
