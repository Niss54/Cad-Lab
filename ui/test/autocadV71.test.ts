import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { describe, it } from 'node:test'

const require = createRequire(import.meta.url)
const jiti = require('jiti')(import.meta.url)

const {
  computeGrayscale,
  computeOtsuThreshold,
  binarizeGray,
  zhangSuenThin,
  simplifyRdp,
  traceBitmapToEntities,
} = jiti('../src/autocad/imageTracer.ts')
const {
  createSnapshot,
  pushSnapshotRing,
  computeDrawingDiff,
  MAX_SNAPSHOTS,
} = jiti('../src/autocad/drawingDiff.ts')
const { createDocument } = jiti('../src/autocad/geometry.ts')
const { COMMAND_ALIASES } = jiti('../src/autocad/commands.ts')

function makeBlankBitmap(w: number, h: number, bg = 255) {
  const rgba = new Uint8ClampedArray(w * h * 4)
  for (let i = 0; i < w * h; i++) {
    rgba[i * 4] = bg
    rgba[i * 4 + 1] = bg
    rgba[i * 4 + 2] = bg
    rgba[i * 4 + 3] = 255
  }
  return { width: w, height: h, rgba }
}

function drawThickLine(bmp: { width: number; height: number; rgba: Uint8ClampedArray }, x0: number, y0: number, x1: number, y1: number, val = 20, r = 2) {
  const steps = Math.max(Math.abs(x1 - x0), Math.abs(y1 - y0)) * 2
  for (let i = 0; i <= steps; i++) {
    const t = steps ? i / steps : 0
    const cx = Math.round(x0 + (x1 - x0) * t)
    const cy = Math.round(y0 + (y1 - y0) * t)
    for (let dy = -r; dy <= r; dy++) {
      for (let dx = -r; dx <= r; dx++) {
        const px = cx + dx
        const py = cy + dy
        if (px < 0 || py < 0 || px >= bmp.width || py >= bmp.height) continue
        const o = (py * bmp.width + px) * 4
        bmp.rgba[o] = val
        bmp.rgba[o + 1] = val
        bmp.rgba[o + 2] = val
      }
    }
  }
}

describe('v7.1 Image Tracer', () => {
  it('computes Otsu threshold, thins thick walls, and simplifies RDP curves', () => {
    const bmp = makeBlankBitmap(80, 60, 250)
    drawThickLine(bmp, 10, 10, 70, 10, 15, 2)
    drawThickLine(bmp, 10, 50, 70, 50, 15, 2)
    drawThickLine(bmp, 10, 10, 10, 50, 15, 2)
    drawThickLine(bmp, 70, 10, 70, 50, 15, 2)
    drawThickLine(bmp, 40, 10, 40, 50, 15, 2)

    const gray = computeGrayscale(bmp)
    const t = computeOtsuThreshold(gray)
    assert.ok(t > 40 && t < 230, `unexpected Otsu threshold: ${t}`)

    const bin = binarizeGray(gray, t, false)
    const thin = zhangSuenThin(bin, 80, 60)
    const rawCount = bin.reduce((s: number, v: number) => s + v, 0)
    const thinCount = thin.reduce((s: number, v: number) => s + v, 0)
    assert.ok(thinCount < rawCount * 0.5, `expected thinning reduction: ${thinCount} vs ${rawCount}`)

    const rdp = simplifyRdp(
      [{ x: 0, y: 0 }, { x: 5, y: 0.1 }, { x: 10, y: 0 }, { x: 10, y: 10 }],
      0.5,
    )
    assert.equal(rdp.length, 3)

    const res = traceBitmapToEntities(bmp, { worldWidth: 20, minLenPx: 8, orthoSnapDeg: 6 })
    assert.ok(res.entities.length >= 4 && res.entities.length <= 12, `expected ~5 room walls, got ${res.entities.length}`)
    assert.ok(res.entities.every((e: { layerId: string; type: string }) => e.layerId === 'traced' && e.type === 'line'))
  })

  it('prunes a short corner spur without shortening the diagonal or moving the junction', () => {
    const bmp = makeBlankBitmap(64, 40, 250)
    drawThickLine(bmp, 8, 8, 24, 24, 20, 0)
    drawThickLine(bmp, 24, 24, 56, 24, 20, 0)
    const trace = () => traceBitmapToEntities(bmp, { worldWidth: 64 }).pixelSegments
    const clean = trace()
    assert.equal(clean.length, 2)
    assert.ok(clean.some((s: { x1: number; y1: number; x2: number; y2: number }) =>
      s.x2 - s.x1 > 12 && s.y2 - s.y1 > 12))

    // Five extra pixels plus the junction used to produce a six-pixel vertical run.
    drawThickLine(bmp, 24, 24, 24, 29, 20, 0)
    assert.deepEqual(trace(), clean)
  })

  it('keeps the short return at a doorway and the gap between walls', () => {
    const bmp = makeBlankBitmap(64, 40, 250)
    drawThickLine(bmp, 4, 20, 24, 20, 20, 0)
    drawThickLine(bmp, 24, 20, 24, 24, 20, 0)
    drawThickLine(bmp, 34, 20, 58, 20, 20, 0)

    const result = traceBitmapToEntities(bmp, { worldWidth: 64, minLenPx: 5 })
    assert.deepEqual(result.pixelSegments, [
      { x1: 4, y1: 20, x2: 24, y2: 20 },
      { x1: 34, y1: 20, x2: 58, y2: 20 },
      { x1: 24, y1: 20, x2: 24, y2: 24 },
    ])
  })

  it('keeps a wall when both short arms at a junction could be spurs', () => {
    const bmp = makeBlankBitmap(32, 32, 250)
    drawThickLine(bmp, 10, 20, 20, 20, 20, 0)
    drawThickLine(bmp, 15, 4, 15, 20, 20, 0)

    const result = traceBitmapToEntities(bmp, { worldWidth: 32 })
    assert.deepEqual(result.pixelSegments, [
      { x1: 10, y1: 20, x2: 20, y2: 20 },
      { x1: 15, y1: 4, x2: 15, y2: 20 },
    ])
  })

  it('supports inverted dark-background blueprints', () => {
    const bmp = makeBlankBitmap(80, 60, 12)
    drawThickLine(bmp, 12, 30, 68, 30, 240, 2)
    const res = traceBitmapToEntities(bmp, { invert: true, worldWidth: 16, minLenPx: 8 })
    assert.equal(res.entities.length, 1)
    const l = res.entities[0]
    assert.ok(Math.abs(l.y2 - l.y) < 0.2, 'expected horizontal line')
    assert.ok(Math.abs(l.x2 - l.x) > 10, 'expected scaled span > 10')
  })
})

describe('v7.1 Activity Insights & Visual DXF Diff', () => {
  it('detects added, removed, moved, and unchanged entities by ID and cross-DXF geometry', () => {
    const base = [
      { id: 'l1', type: 'line', layerId: 'walls', color: 'ByLayer', linetype: 'ByLayer', lineweight: 0, transparency: 0, material: 'ByLayer', thickness: 9, x: 0, y: 0, x2: 10, y2: 0 },
      { id: 'l2', type: 'line', layerId: 'walls', color: 'ByLayer', linetype: 'ByLayer', lineweight: 0, transparency: 0, material: 'ByLayer', thickness: 9, x: 0, y: 0, x2: 0, y2: 8 },
      { id: 'r1', type: 'rect', layerId: 'furniture', color: 'ByLayer', linetype: 'ByLayer', lineweight: 0, transparency: 0, material: 'ByLayer', thickness: 0, x: 2, y: 2, w: 3, h: 2 },
    ]
    const target = [
      // Unchanged (different ID simulating DXF re-import)
      { ...base[0], id: 'dxf_new_1' },
      // Moved (same ID shifted +2, +1)
      { ...base[2], x: 4, y: 3 },
      // Added
      { id: 'c1', type: 'circle', layerId: '0', color: 'ByLayer', linetype: 'ByLayer', lineweight: 0, transparency: 0, material: 'ByLayer', thickness: 0, x: 8, y: 4, r: 1.5 },
    ]

    const report = computeDrawingDiff(base, target, { baseLabel: 'Rev A', targetLabel: 'Rev B' })
    assert.equal(report.unchangedCount, 1)
    assert.equal(report.added.length, 1)
    assert.equal(report.removed.length, 1)
    assert.equal(report.moved.length, 1)
    assert.match(report.moved[0].summary, /moved \(\+2\.00, \+1\.00\)/)
    assert.ok(Math.abs(report.moved[0].deltaDist - Math.hypot(2, 1)) < 1e-3)
  })

  it('caps snapshot ring buffer cleanly at MAX_SNAPSHOTS', () => {
    const doc = createDocument('SnapTest', false)
    let ring: unknown[] = []
    for (let i = 0; i < MAX_SNAPSHOTS + 5; i++) {
      ring = pushSnapshotRing(ring, createSnapshot(doc, `S${i}`))
    }
    assert.equal(ring.length, MAX_SNAPSHOTS)
    assert.equal((ring[0] as { label: string }).label, 'S5')
  })

  it('registers v7.1 command line aliases', () => {
    for (const k of ['trace', 'imagetrace', 'raster', 'diff', 'compare', 'activity', 'insights']) {
      assert.ok(COMMAND_ALIASES[k], `Missing alias: ${k}`)
    }
  })
})
