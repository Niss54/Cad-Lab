import { getBlockDef } from './blocks'
import { getPatPattern } from './patParser'
import {
  DEFAULT_DIM_STYLES,
  DEFAULT_LAYERS,
  type CadDocument,
  type CadEntity,
  type CadLayer,
  type DraftingSettings,
  type SnapResult,
  type Vec2,
} from './types'

let seq = 100
export const nextId = (prefix = 'e') => `${prefix}_${Date.now().toString(36)}_${(seq++).toString(36)}`

export function dist(a: Vec2, b: Vec2): number {
  return Math.hypot(b.x - a.x, b.y - a.y)
}

export function resolveColor(el: CadEntity, layers: CadLayer[]): string {
  if (el.color && el.color !== 'ByLayer') return el.color
  return layers.find((l) => l.id === el.layerId)?.color ?? '#e2e8f0'
}

export function resolveLinetype(el: CadEntity, layers: CadLayer[]): string {
  const lt = el.linetype === 'ByLayer' ? layers.find((l) => l.id === el.layerId)?.linetype ?? 'Continuous' : el.linetype
  if (lt === 'Dashed') return '0.28 0.16'
  if (lt === 'Hidden') return '0.14 0.12'
  if (lt === 'Center') return '0.45 0.12 0.1 0.12'
  return ''
}

export function resolveLineweight(el: CadEntity, layers: CadLayer[]): number {
  if (el.lineweight > 0) return el.lineweight
  return layers.find((l) => l.id === el.layerId)?.lineweight ?? 0.25
}

export interface BBox {
  minX: number
  minY: number
  maxX: number
  maxY: number
}

export function entityBBox(e: CadEntity): BBox {
  if (e.type === 'line' || e.type === 'dimension' || e.type === 'leader') {
    const x1 = e.x ?? 0
    const y1 = e.y ?? 0
    const x2 = e.x2 ?? x1
    const y2 = e.y2 ?? y1
    return { minX: Math.min(x1, x2), minY: Math.min(y1, y2), maxX: Math.max(x1, x2), maxY: Math.max(y1, y2) }
  }
  if (e.type === 'angular_dim') {
    const xs = [e.x ?? 0, e.x2 ?? 0, e.x3 ?? 0]
    const ys = [e.y ?? 0, e.y2 ?? 0, e.y3 ?? 0]
    return { minX: Math.min(...xs), minY: Math.min(...ys), maxX: Math.max(...xs), maxY: Math.max(...ys) }
  }
  if (e.type === 'rect' || e.type === 'revcloud') {
    const x = e.x ?? 0
    const y = e.y ?? 0
    const w = e.w ?? 0
    const h = e.h ?? 0
    return { minX: Math.min(x, x + w), minY: Math.min(y, y + h), maxX: Math.max(x, x + w), maxY: Math.max(y, y + h) }
  }
  if (e.type === 'circle' || e.type === 'arc' || e.type === 'polygon') {
    const cx = e.x ?? 0
    const cy = e.y ?? 0
    const r = Math.abs(e.r ?? 0)
    return { minX: cx - r, minY: cy - r, maxX: cx + r, maxY: cy + r }
  }
  if (e.type === 'ellipse') {
    const cx = e.x ?? 0
    const cy = e.y ?? 0
    const rx = Math.abs(e.rx ?? e.r ?? 0)
    const ry = Math.abs(e.ry ?? e.r ?? 0)
    return { minX: cx - rx, minY: cy - ry, maxX: cx + rx, maxY: cy + ry }
  }
  if ((e.type === 'polyline' || e.type === 'spline' || e.type === 'hatch') && e.points?.length) {
    let minX = Infinity
    let minY = Infinity
    let maxX = -Infinity
    let maxY = -Infinity
    for (const p of e.points) {
      minX = Math.min(minX, p.x)
      minY = Math.min(minY, p.y)
      maxX = Math.max(maxX, p.x)
      maxY = Math.max(maxY, p.y)
    }
    return { minX, minY, maxX, maxY }
  }
  if (e.type === 'block') {
    const def = getBlockDef(e.blockName)
    const sc = e.scale ?? 1
    const hw = ((def?.w ?? 1) * sc) / 2
    const hh = ((def?.h ?? 1) * sc) / 2
    const cx = e.x ?? 0
    const cy = e.y ?? 0
    return { minX: cx - hw, minY: cy - hh, maxX: cx + hw, maxY: cy + hh }
  }
  if (e.type === 'text') {
    const fs = e.fontSize ?? 0.35
    const len = (e.text?.length ?? 4) * fs * 0.55
    const x = e.x ?? 0
    const y = e.y ?? 0
    return { minX: x, minY: y - fs * 0.4, maxX: x + len, maxY: y + fs }
  }
  const x = e.x ?? 0
  const y = e.y ?? 0
  return { minX: x - 0.1, minY: y - 0.1, maxX: x + 0.1, maxY: y + 0.1 }
}

export function drawingBBox(entities: CadEntity[]): BBox {
  if (!entities.length) return { minX: 0, minY: 0, maxX: 16, maxY: 12 }
  let minX = Infinity
  let minY = Infinity
  let maxX = -Infinity
  let maxY = -Infinity
  for (const e of entities) {
    const b = entityBBox(e)
    minX = Math.min(minX, b.minX)
    minY = Math.min(minY, b.minY)
    maxX = Math.max(maxX, b.maxX)
    maxY = Math.max(maxY, b.maxY)
  }
  if (!Number.isFinite(minX)) return { minX: 0, minY: 0, maxX: 16, maxY: 12 }
  return { minX, minY, maxX, maxY }
}

export function pointToSegmentDist(p: Vec2, a: Vec2, b: Vec2): number {
  const dx = b.x - a.x
  const dy = b.y - a.y
  const lenSq = dx * dx + dy * dy
  if (lenSq === 0) return dist(p, a)
  const t = Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / lenSq))
  return Math.hypot(p.x - (a.x + t * dx), p.y - (a.y + t * dy))
}

export function hitTestEntity(e: CadEntity, p: Vec2, tol: number): boolean {
  if (e.type === 'line' || e.type === 'dimension') {
    const a = { x: e.x ?? 0, y: e.y ?? 0 }
    const b = { x: e.x2 ?? 0, y: e.y2 ?? 0 }
    if (e.type === 'dimension') {
      const off = e.dimOffset ?? 0.8
      const len = dist(a, b) || 1
      const nx = -(b.y - a.y) / len
      const ny = (b.x - a.x) / len
      const da = { x: a.x + nx * off, y: a.y + ny * off }
      const db = { x: b.x + nx * off, y: b.y + ny * off }
      if (pointToSegmentDist(p, da, db) <= tol) return true
    }
    return pointToSegmentDist(p, a, b) <= tol
  }
  if (e.type === 'rect' || e.type === 'revcloud') {
    const x = e.x ?? 0
    const y = e.y ?? 0
    const w = e.w ?? 0
    const h = e.h ?? 0
    const c = [
      { x, y },
      { x: x + w, y },
      { x: x + w, y: y + h },
      { x, y: y + h },
    ]
    return (
      pointToSegmentDist(p, c[0], c[1]) <= tol ||
      pointToSegmentDist(p, c[1], c[2]) <= tol ||
      pointToSegmentDist(p, c[2], c[3]) <= tol ||
      pointToSegmentDist(p, c[3], c[0]) <= tol ||
      (p.x >= Math.min(x, x + w) && p.x <= Math.max(x, x + w) && p.y >= Math.min(y, y + h) && p.y <= Math.max(y, y + h))
    )
  }
  if (e.type === 'circle' || e.type === 'arc' || e.type === 'polygon') {
    const d = Math.hypot(p.x - (e.x ?? 0), p.y - (e.y ?? 0))
    return Math.abs(d - (e.r ?? 0)) <= tol * 1.4
  }
  if (e.type === 'ellipse') {
    const rx = Math.max(0.05, e.rx ?? 1)
    const ry = Math.max(0.05, e.ry ?? 1)
    const nx = (p.x - (e.x ?? 0)) / rx
    const ny = (p.y - (e.y ?? 0)) / ry
    return Math.abs(Math.hypot(nx, ny) - 1) <= tol * 1.5
  }
  if ((e.type === 'polyline' || e.type === 'spline') && e.points?.length) {
    for (let i = 0; i < e.points.length - 1; i++) {
      if (pointToSegmentDist(p, e.points[i], e.points[i + 1]) <= tol) return true
    }
    if (e.closed && e.points.length > 2) {
      if (pointToSegmentDist(p, e.points[e.points.length - 1], e.points[0]) <= tol) return true
    }
    return false
  }
  const b = entityBBox(e)
  return p.x >= b.minX - tol && p.x <= b.maxX + tol && p.y >= b.minY - tol && p.y <= b.maxY + tol
}

export function applyOrthoPolar(raw: Vec2, anchor: Vec2 | null, settings: DraftingSettings): Vec2 {
  if (!anchor) return raw
  const dx = raw.x - anchor.x
  const dy = raw.y - anchor.y
  if (settings.ortho) {
    return Math.abs(dx) >= Math.abs(dy) ? { x: raw.x, y: anchor.y } : { x: anchor.x, y: raw.y }
  }
  if (settings.polar) {
    const ang = Math.atan2(dy, dx)
    const step = Math.PI / 12 // 15 deg
    const snapped = Math.round(ang / step) * step
    if (Math.abs(ang - snapped) < (5 * Math.PI) / 180) {
      const len = Math.hypot(dx, dy)
      return { x: anchor.x + Math.cos(snapped) * len, y: anchor.y + Math.sin(snapped) * len }
    }
  }
  return raw
}

export function findSnap(raw: Vec2, entities: CadEntity[], layers: CadLayer[], settings: DraftingSettings, tol: number): SnapResult | null {
  if (settings.osnap) {
    const visibleIds = new Set(layers.filter((l) => l.visible && !l.frozen).map((l) => l.id))
    let best: SnapResult | null = null
    let bestD = tol
    const consider = (pt: Vec2, kind: SnapResult['kind']) => {
      const d = dist(raw, pt)
      if (d < bestD) {
        bestD = d
        best = { point: pt, kind }
      }
    }
    for (const e of entities) {
      if (!visibleIds.has(e.layerId)) continue
      if (e.type === 'line' || e.type === 'dimension') {
        const a = { x: e.x ?? 0, y: e.y ?? 0 }
        const b = { x: e.x2 ?? 0, y: e.y2 ?? 0 }
        consider(a, 'endpoint')
        consider(b, 'endpoint')
        consider({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }, 'midpoint')
      } else if (e.type === 'rect') {
        const x = e.x ?? 0
        const y = e.y ?? 0
        const w = e.w ?? 0
        const h = e.h ?? 0
        const c = [
          { x, y },
          { x: x + w, y },
          { x: x + w, y: y + h },
          { x, y: y + h },
        ]
        c.forEach((p, i) => {
          consider(p, 'endpoint')
          const n = c[(i + 1) % 4]
          consider({ x: (p.x + n.x) / 2, y: (p.y + n.y) / 2 }, 'midpoint')
        })
        consider({ x: x + w / 2, y: y + h / 2 }, 'center')
      } else if (e.type === 'circle' || e.type === 'arc' || e.type === 'polygon') {
        const cx = e.x ?? 0
        const cy = e.y ?? 0
        const r = e.r ?? 0
        consider({ x: cx, y: cy }, 'center')
        consider({ x: cx + r, y: cy }, 'quadrant')
        consider({ x: cx - r, y: cy }, 'quadrant')
        consider({ x: cx, y: cy + r }, 'quadrant')
        consider({ x: cx, y: cy - r }, 'quadrant')
      } else if (e.type === 'polyline' || e.type === 'spline') {
        e.points?.forEach((p, idx) => {
          consider(p, 'endpoint')
          if (idx > 0 && e.points) {
            const prev = e.points[idx - 1]
            consider({ x: (prev.x + p.x) / 2, y: (prev.y + p.y) / 2 }, 'midpoint')
          }
        })
      } else if (e.type === 'block' || e.type === 'point' || e.type === 'text') {
        consider({ x: e.x ?? 0, y: e.y ?? 0 }, 'center')
      }
    }
    if (best) return best
  }
  if (settings.snap) {
    const s = settings.snapStep || 0.25
    return {
      point: { x: Math.round(raw.x / s) * s, y: Math.round(raw.y / s) * s },
      kind: 'grid',
    }
  }
  return null
}

export function polygonPoints(cx: number, cy: number, r: number, sides = 6): Vec2[] {
  const n = Math.max(3, Math.round(sides))
  return Array.from({ length: n }, (_, i) => {
    const a = (i * Math.PI * 2) / n - Math.PI / 2
    return { x: cx + Math.cos(a) * r, y: cy + Math.sin(a) * r }
  })
}

export function translateEntity(e: CadEntity, dx: number, dy: number): CadEntity {
  const out: CadEntity = { ...e }
  if (out.x !== undefined) out.x += dx
  if (out.y !== undefined) out.y += dy
  if (out.x2 !== undefined) out.x2 += dx
  if (out.y2 !== undefined) out.y2 += dy
  if (out.x3 !== undefined) out.x3 += dx
  if (out.y3 !== undefined) out.y3 += dy
  if (out.points) out.points = out.points.map((p) => ({ x: p.x + dx, y: p.y + dy }))
  return out
}

export function scaleEntity(e: CadEntity, base: Vec2, factor: number): CadEntity {
  const s = (v: number, b: number) => b + (v - b) * factor
  const out: CadEntity = { ...e }
  if (out.x !== undefined) out.x = s(out.x, base.x)
  if (out.y !== undefined) out.y = s(out.y, base.y)
  if (out.x2 !== undefined) out.x2 = s(out.x2, base.x)
  if (out.y2 !== undefined) out.y2 = s(out.y2, base.y)
  if (out.w !== undefined) out.w *= factor
  if (out.h !== undefined) out.h *= factor
  if (out.r !== undefined) out.r *= Math.abs(factor)
  if (out.rx !== undefined) out.rx *= Math.abs(factor)
  if (out.ry !== undefined) out.ry *= Math.abs(factor)
  if (out.fontSize !== undefined) out.fontSize *= Math.abs(factor)
  if (out.scale !== undefined) out.scale *= Math.abs(factor)
  if (out.points) out.points = out.points.map((p) => ({ x: s(p.x, base.x), y: s(p.y, base.y) }))
  return out
}

export function rotatePoint(p: Vec2, c: Vec2, rad: number): Vec2 {
  const cos = Math.cos(rad)
  const sin = Math.sin(rad)
  const dx = p.x - c.x
  const dy = p.y - c.y
  return { x: c.x + dx * cos - dy * sin, y: c.y + dx * sin + dy * cos }
}

// Moves every coordinate an entity has: ends, vertices, holes and hatch lines.
function mapCoordinates(e: CadEntity, move: (p: Vec2) => Vec2): CadEntity {
  const out: CadEntity = { ...e }
  const hasEnd = e.type === 'line' || e.type === 'dimension' || e.type === 'leader'
  if (e.x !== undefined || e.y !== undefined || !e.points) ({ x: out.x, y: out.y } = move({ x: e.x ?? 0, y: e.y ?? 0 }))
  if (e.x2 !== undefined || e.y2 !== undefined || hasEnd) ({ x: out.x2, y: out.y2 } = move({ x: e.x2 ?? 0, y: e.y2 ?? 0 }))
  if (e.x3 !== undefined || e.y3 !== undefined) ({ x: out.x3, y: out.y3 } = move({ x: e.x3 ?? 0, y: e.y3 ?? 0 }))
  if (e.points) out.points = e.points.map(move)
  if (e.holes) out.holes = e.holes.map((loop) => loop.map(move))
  if (e.hatchLines) {
    out.hatchLines = e.hatchLines.map((seg) => {
      const p1 = move({ x: seg.x1, y: seg.y1 })
      const p2 = move({ x: seg.x2, y: seg.y2 })
      return { x1: p1.x, y1: p1.y, x2: p2.x, y2: p2.y }
    })
  }
  if (e.hatchCentroid) out.hatchCentroid = move(e.hatchCentroid)
  return out
}

function boxCorners(e: CadEntity, size = 0): Vec2[] {
  const x = e.x ?? 0
  const y = e.y ?? 0
  const w = e.w ?? size
  const h = e.h ?? size
  return [{ x, y }, { x: x + w, y }, { x: x + w, y: y + h }, { x, y: y + h }]
}

// A revision cloud is drawn as an upright box, so it takes the box around its moved corners.
function moveRevcloud(e: CadEntity, move: (p: Vec2) => Vec2): CadEntity {
  const corners = boxCorners(e, 2).map(move)
  const xs = corners.map((p) => p.x)
  const ys = corners.map((p) => p.y)
  const x = Math.min(...xs)
  const y = Math.min(...ys)
  return { ...e, x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y }
}

const hasOwnShape = (e: CadEntity) => ['line', 'dimension', 'leader', 'angular_dim'].includes(e.type) || Boolean(e.points)

export function rotateEntity(e: CadEntity, center: Vec2, rad: number): CadEntity {
  const move = (p: Vec2) => rotatePoint(p, center, rad)
  if (e.type === 'rect') return { ...e, type: 'polyline', closed: true, points: boxCorners(e).map(move) }
  if (e.type === 'revcloud') return moveRevcloud(e, move)
  const out = mapCoordinates(e, move)
  if (e.type === 'hatch') out.hatchAngle = (e.hatchAngle ?? 0) + (rad * 180) / Math.PI
  return hasOwnShape(e) ? out : { ...out, rotation: (e.rotation ?? 0) + rad }
}

export function mirrorEntity(e: CadEntity, a: Vec2, b: Vec2): CadEntity {
  const dx = b.x - a.x
  const dy = b.y - a.y
  const move = (p: Vec2): Vec2 => {
    const lenSq = dx * dx + dy * dy || 1
    const t = ((p.x - a.x) * dx + (p.y - a.y) * dy) / lenSq
    const proj = { x: a.x + t * dx, y: a.y + t * dy }
    return { x: 2 * proj.x - p.x, y: 2 * proj.y - p.y }
  }
  const id = nextId()
  if (e.type === 'revcloud') return { ...moveRevcloud(e, move), id }
  if (e.type === 'rect') {
    const corners = boxCorners(e).map(move)
    const [c1, side, c2] = corners
    // Across a slanted axis the rectangle is no longer upright, as after a rotation.
    if (Math.min(Math.abs(side.x - c1.x), Math.abs(side.y - c1.y)) > 1e-9) return { ...e, id, type: 'polyline', closed: true, points: corners }
    return { ...e, id, x: Math.min(c1.x, c2.x), y: Math.min(c1.y, c2.y), w: Math.abs(c2.x - c1.x), h: Math.abs(c2.y - c1.y) }
  }
  const out = { ...mapCoordinates(e, move), id }
  if (e.type === 'hatch') {
    // The lines of a pattern have an angle of their own, for example 45 degrees in ANSI31.
    const own = getPatPattern(e.hatchPattern ?? 'ansi31')?.lines[0]?.angleDeg ?? 0
    out.hatchAngle = 2 * ((Math.atan2(dy, dx) * 180) / Math.PI - own) - (e.hatchAngle ?? 0)
  }
  // Turning alone cannot make a mirror image: a mirrored block is flipped first and then turned.
  if (e.type === 'block') return { ...out, mirrored: !e.mirrored, rotation: 2 * Math.atan2(dy, dx) - (e.rotation ?? 0) }
  return out
}

const CANVAS_HATCHES = new Set(['concrete', 'brick', 'steel', 'angle', 'ansi31', 'ansi32', 'ansi33', 'ansi34', 'gradient'])

// The SVG fill of a hatched shape on the canvas, or null if it has none.
export function hatchFill(e: CadEntity, solidColor: string): { fill: string; fillOpacity: number } | null {
  if (e.hatchPattern === 'solid') return { fill: solidColor, fillOpacity: 0.72 }
  if (e.hatchPattern && CANVAS_HATCHES.has(e.hatchPattern)) return { fill: `url(#hatch-${e.hatchPattern})`, fillOpacity: 1 }
  return null
}

export function offsetEntity(e: CadEntity, d: number): CadEntity | null {
  if (e.type === 'circle') return { ...e, id: nextId(), r: Math.max(0.05, (e.r ?? 0.5) + d) }
  if (e.type === 'rect') {
    return {
      ...e,
      id: nextId(),
      x: (e.x ?? 0) - d,
      y: (e.y ?? 0) - d,
      w: Math.max(0.1, (e.w ?? 1) + d * 2),
      h: Math.max(0.1, (e.h ?? 1) + d * 2),
    }
  }
  if (e.type === 'line') {
    const x1 = e.x ?? 0
    const y1 = e.y ?? 0
    const x2 = e.x2 ?? 0
    const y2 = e.y2 ?? 0
    const len = Math.hypot(x2 - x1, y2 - y1) || 1
    const nx = (-(y2 - y1) / len) * d
    const ny = ((x2 - x1) / len) * d
    return { ...e, id: nextId(), x: x1 + nx, y: y1 + ny, x2: x2 + nx, y2: y2 + ny }
  }
  return null
}

export function explodeEntity(e: CadEntity): CadEntity[] {
  if (e.type === 'rect') {
    const x = e.x ?? 0
    const y = e.y ?? 0
    const w = e.w ?? 0
    const h = e.h ?? 0
    const base = { ...e, type: 'line' as const }
    return [
      { ...base, id: nextId(), x, y, x2: x + w, y2: y },
      { ...base, id: nextId(), x: x + w, y, x2: x + w, y2: y + h },
      { ...base, id: nextId(), x: x + w, y: y + h, x2: x, y2: y + h },
      { ...base, id: nextId(), x, y: y + h, x2: x, y2: y },
    ]
  }
  if (e.type === 'polyline' && e.points && e.points.length >= 2) {
    const out: CadEntity[] = []
    for (let i = 0; i < e.points.length - 1; i++) {
      out.push({ ...e, id: nextId(), type: 'line', points: undefined, x: e.points[i].x, y: e.points[i].y, x2: e.points[i + 1].x, y2: e.points[i + 1].y })
    }
    if (e.closed) {
      const a = e.points[e.points.length - 1]
      const b = e.points[0]
      out.push({ ...e, id: nextId(), type: 'line', points: undefined, x: a.x, y: a.y, x2: b.x, y2: b.y })
    }
    return out
  }
  return [e]
}

export function entityArea(e: CadEntity): number {
  if (e.type === 'hatch' && typeof e.hatchArea === 'number' && Number.isFinite(e.hatchArea)) return e.hatchArea
  if (e.type === 'rect') return Math.abs((e.w ?? 0) * (e.h ?? 0))
  if (e.type === 'circle') return Math.PI * (e.r ?? 0) ** 2
  if (e.type === 'ellipse') return Math.PI * (e.rx ?? 0) * (e.ry ?? 0)
  if ((e.type === 'polyline' || e.type === 'hatch' || e.type === 'polygon') && e.points && e.points.length >= 3) {
    let s = 0
    for (let i = 0; i < e.points.length; i++) {
      const a = e.points[i]
      const b = e.points[(i + 1) % e.points.length]
      s += a.x * b.y - b.x * a.y
    }
    return Math.abs(s) / 2
  }
  if (e.type === 'polygon') {
    const n = e.sides ?? 6
    const r = e.r ?? 1
    return 0.5 * n * r * r * Math.sin((2 * Math.PI) / n)
  }
  return 0
}

export function entityLength(e: CadEntity): number {
  if (e.type === 'line' || e.type === 'dimension') return dist({ x: e.x ?? 0, y: e.y ?? 0 }, { x: e.x2 ?? 0, y: e.y2 ?? 0 })
  if (e.type === 'rect') return 2 * (Math.abs(e.w ?? 0) + Math.abs(e.h ?? 0))
  if (e.type === 'circle') return 2 * Math.PI * (e.r ?? 0)
  if ((e.type === 'polyline' || e.type === 'spline') && e.points?.length) {
    let total = 0
    for (let i = 1; i < e.points.length; i++) total += dist(e.points[i - 1], e.points[i])
    if (e.closed && e.points.length > 2) total += dist(e.points[e.points.length - 1], e.points[0])
    return total
  }
  return 0
}

// True 2D line-segment intersection (returns parameter t along a1->a2 in (0,1))
export function segmentIntersect(a1: Vec2, a2: Vec2, b1: Vec2, b2: Vec2): { pt: Vec2; t: number } | null {
  const dx1 = a2.x - a1.x
  const dy1 = a2.y - a1.y
  const dx2 = b2.x - b1.x
  const dy2 = b2.y - b1.y
  const denom = dx1 * dy2 - dy1 * dx2
  if (Math.abs(denom) < 1e-8) return null
  const t = ((b1.x - a1.x) * dy2 - (b1.y - a1.y) * dx2) / denom
  const u = ((b1.x - a1.x) * dy1 - (b1.y - a1.y) * dx1) / denom
  if (t > 1e-4 && t < 1 - 1e-4 && u >= -1e-4 && u <= 1 + 1e-4) {
    return { pt: { x: a1.x + t * dx1, y: a1.y + t * dy1 }, t }
  }
  return null
}

// Trim a line at the nearest intersection segments surrounding clickPt
export function trimLineAtIntersections(target: CadEntity, others: CadEntity[], clickPt: Vec2): CadEntity[] | null {
  if (target.type !== 'line') return null
  const a = { x: target.x ?? 0, y: target.y ?? 0 }
  const b = { x: target.x2 ?? 0, y: target.y2 ?? 0 }
  const dx = b.x - a.x
  const dy = b.y - a.y
  const lenSq = dx * dx + dy * dy || 1
  const tClick = Math.max(0, Math.min(1, ((clickPt.x - a.x) * dx + (clickPt.y - a.y) * dy) / lenSq))

  const splits: number[] = []
  const collectSegs = (e: CadEntity): [Vec2, Vec2][] => {
    if (e.type === 'line') return [[{ x: e.x ?? 0, y: e.y ?? 0 }, { x: e.x2 ?? 0, y: e.y2 ?? 0 }]]
    if (e.type === 'rect') {
      const x = e.x ?? 0, y = e.y ?? 0, w = e.w ?? 0, h = e.h ?? 0
      return [
        [{ x, y }, { x: x + w, y }],
        [{ x: x + w, y }, { x: x + w, y: y + h }],
        [{ x: x + w, y: y + h }, { x, y: y + h }],
        [{ x, y: y + h }, { x, y }],
      ]
    }
    return []
  }

  for (const o of others) {
    if (o.id === target.id) continue
    for (const [s1, s2] of collectSegs(o)) {
      const hit = segmentIntersect(a, b, s1, s2)
      if (hit) splits.push(hit.t)
    }
  }
  if (!splits.length) return null
  const ts = [0, ...splits.sort((x, y) => x - y), 1]
  // Find which interval contains tClick and remove it
  const out: CadEntity[] = []
  for (let i = 0; i < ts.length - 1; i++) {
    const t0 = ts[i]
    const t1 = ts[i + 1]
    if (t1 - t0 < 1e-4) continue
    if (tClick >= t0 && tClick <= t1) continue
    out.push({
      ...target,
      id: nextId('l'),
      x: a.x + t0 * dx,
      y: a.y + t0 * dy,
      x2: a.x + t1 * dx,
      y2: a.y + t1 * dy,
    })
  }
  return out
}

export function formatFeetInches(feet: number): string {
  const neg = feet < 0
  const totalIn = Math.round(Math.abs(feet) * 12)
  const ft = Math.floor(totalIn / 12)
  const inch = totalIn % 12
  return `${neg ? '-' : ''}${ft}'-${inch}"`
}

// Extend a line's end point toward the nearest crossing segment
export function extendLineToNearest(target: CadEntity, others: CadEntity[], clickPt: Vec2): CadEntity | null {
  if (target.type !== 'line') return null
  const a = { x: target.x ?? 0, y: target.y ?? 0 }
  const b = { x: target.x2 ?? 0, y: target.y2 ?? 0 }
  const extendEnd = dist(clickPt, b) <= dist(clickPt, a)
  const origin = extendEnd ? a : b
  const dirPt = extendEnd ? b : a
  const dx = dirPt.x - origin.x
  const dy = dirPt.y - origin.y
  const len = Math.hypot(dx, dy) || 1
  const rayEnd = { x: origin.x + (dx / len) * 200, y: origin.y + (dy / len) * 200 }

  let bestT = Infinity
  let bestPt: Vec2 | null = null
  const collectSegs = (e: CadEntity): [Vec2, Vec2][] => {
    if (e.type === 'line') return [[{ x: e.x ?? 0, y: e.y ?? 0 }, { x: e.x2 ?? 0, y: e.y2 ?? 0 }]]
    if (e.type === 'rect') {
      const x = e.x ?? 0, y = e.y ?? 0, w = e.w ?? 0, h = e.h ?? 0
      return [
        [{ x, y }, { x: x + w, y }],
        [{ x: x + w, y }, { x: x + w, y: y + h }],
        [{ x: x + w, y: y + h }, { x, y: y + h }],
        [{ x, y: y + h }, { x, y }],
      ]
    }
    return []
  }

  for (const o of others) {
    if (o.id === target.id) continue
    for (const [s1, s2] of collectSegs(o)) {
      const hit = segmentIntersect(dirPt, rayEnd, s1, s2)
      if (hit && hit.t < bestT) {
        bestT = hit.t
        bestPt = hit.pt
      }
    }
  }
  if (!bestPt) return null
  return extendEnd
    ? { ...target, x2: bestPt.x, y2: bestPt.y }
    : { ...target, x: bestPt.x, y: bestPt.y }
}

// Drawing hygiene check for Drawing Utilities -> Check
export function auditDrawing(doc: CadDocument): string {
  let zeroLen = 0
  let lockedCount = 0
  const lockedIds = new Set(doc.layers.filter((l) => l.locked).map((l) => l.id))
  const seen = new Set<string>()
  let dupes = 0
  for (const e of doc.entities) {
    if (lockedIds.has(e.layerId)) lockedCount++
    if (e.type === 'line' && dist({ x: e.x ?? 0, y: e.y ?? 0 }, { x: e.x2 ?? 0, y: e.y2 ?? 0 }) < 1e-3) zeroLen++
    const sig = `${e.type}:${e.layerId}:${(e.x ?? 0).toFixed(2)},${(e.y ?? 0).toFixed(2)}:${(e.w ?? e.x2 ?? e.r ?? 0).toFixed(2)}`
    if (seen.has(sig)) dupes++
    seen.add(sig)
  }
  return `CHECK: ${doc.entities.length} entities, ${doc.layers.length} layers, ${zeroLen} zero-len lines, ${dupes} duplicate sigs, ${lockedCount} locked.`
}

// Scalloped AutoCAD-style Revision Cloud SVG path along a rectangle perimeter
export function buildRevCloudPath(x: number, y: number, w: number, h: number, step = 1.15): string {
  const rx = Math.min(x, x + w)
  const ry = Math.min(y, y + h)
  const rw = Math.max(0.5, Math.abs(w))
  const rh = Math.max(0.5, Math.abs(h))
  const pts: Vec2[] = []
  const pushEdge = (ax: number, ay: number, bx: number, by: number) => {
    const len = Math.hypot(bx - ax, by - ay)
    const count = Math.max(2, Math.round(len / step))
    for (let i = 0; i < count; i++) {
      const t = i / count
      pts.push({ x: ax + (bx - ax) * t, y: ay + (by - ay) * t })
    }
  }
  pushEdge(rx, ry, rx + rw, ry)
  pushEdge(rx + rw, ry, rx + rw, ry + rh)
  pushEdge(rx + rw, ry + rh, rx, ry + rh)
  pushEdge(rx, ry + rh, rx, ry)
  if (!pts.length) return ''
  let d = `M ${pts[0].x.toFixed(3)} ${pts[0].y.toFixed(3)}`
  for (let i = 0; i < pts.length; i++) {
    const next = pts[(i + 1) % pts.length]
    const seg = Math.hypot(next.x - pts[i].x, next.y - pts[i].y) * 0.62
    d += ` A ${seg.toFixed(3)} ${seg.toFixed(3)} 0 0 1 ${next.x.toFixed(3)} ${next.y.toFixed(3)}`
  }
  return d + ' Z'
}

// Compute interior angle (degrees) at vertex v formed by rays v->a and v->b
export function computeAngleDeg(v: Vec2, a: Vec2, b: Vec2): number {
  const a1 = Math.atan2(a.y - v.y, a.x - v.x)
  const a2 = Math.atan2(b.y - v.y, b.x - v.x)
  let diff = Math.abs(a2 - a1)
  if (diff > Math.PI) diff = 2 * Math.PI - diff
  return (diff * 180) / Math.PI
}

// Create mathematically consistent 30'-0" x 20'-0" floor plan matching media_1798369664926_e89bd189.jpg
// Top row: Kitchen (10' x 10'), Bedroom 1 (10' x 10'), Bedroom 2 (10' x 10') => 30' exact
// Bottom row: Living Room (14' x 10'), Dining (10' x 10'), Bath (6' x 10') => 30' exact
export function buildStarterFloorPlan(width = 30, depth = 20, bhk = 2): CadEntity[] {
  const wt = 0.55
  const it = 0.36
  const colS = 0.85
  const els: CadEntity[] = []
  const base = { color: 'ByLayer', linetype: 'ByLayer' as const, lineweight: 0, transparency: 0, material: 'ByLayer' }

  const addWall = (x: number, y: number, w: number, h: number, label: string) =>
    els.push({ ...base, id: nextId('w'), type: 'rect', layerId: 'walls', thickness: 9.0, x, y, w, h, label })

  const addCol = (cx: number, cy: number, label = 'Column') =>
    els.push({
      ...base, id: nextId('col'), type: 'rect', layerId: 'walls', color: '#ef4444',
      hatchPattern: 'solid', thickness: 9.5, x: cx - colS / 2, y: cy - colS / 2, w: colS, h: colS, label,
    })

  const midY = Number((depth * 0.5).toFixed(2)) // 10'
  const topX1 = Number((width / 3).toFixed(2)) // 10'
  const topX2 = Number(((width * 2) / 3).toFixed(2)) // 20'
  const botX1 = Number((width * (14 / 30)).toFixed(2)) // 14'
  const botX2 = Number((width * (24 / 30)).toFixed(2)) // 24'

  // Outer perimeter walls
  addWall(0, 0, width, wt, 'South Exterior Wall')
  addWall(0, depth - wt, width, wt, 'North Exterior Wall')
  addWall(0, wt, wt, depth - 2 * wt, 'West Exterior Wall')
  addWall(width - wt, wt, wt, depth - 2 * wt, 'East Exterior Wall')

  // Interior walls
  addWall(wt, midY - it / 2, width - 2 * wt, it, 'Central Partition Wall')
  addWall(topX1 - it / 2, midY + it / 2, it, depth - midY - wt - it / 2, 'Kitchen / Bed 1 Wall')
  addWall(topX2 - it / 2, midY + it / 2, it, depth - midY - wt - it / 2, 'Bed 1 / Bed 2 Wall')
  addWall(botX2 - it / 2, wt, it, midY - wt - it / 2, 'Dining / Bath Wall')

  // 8 structural RED columns matching screenshot
  addCol(0.32, 0.32, 'SW Column')
  addCol(width - 0.32, 0.32, 'SE Column')
  addCol(0.32, depth - 0.32, 'NW Column')
  addCol(width - 0.32, depth - 0.32, 'NE Column')
  addCol(0.32, midY, 'West Mid Column')
  addCol(width - 0.32, midY, 'East Mid Column')
  addCol(topX2, midY, 'Core Column')
  addCol(topX1, midY, 'Kitchen-Bed Column')

  // Room labels (mathematically exact sizes matching wall coordinates)
  const addText = (x: number, y: number, text: string, fontSize = 0.85, layerId = 'text') =>
    els.push({ ...base, id: nextId('t'), type: 'text', layerId, thickness: 0, x, y, text, fontSize, label: text })

  const topW1 = Math.round(topX1)
  const topW2 = Math.round(topX2 - topX1)
  const topH = Math.round(depth - midY)
  const botW1 = Math.round(botX1)
  const botW2 = Math.round(botX2 - botX1)
  const botW3 = Math.round(width - botX2)
  const botH = Math.round(midY)

  addText(topX1 * 0.56, midY + topH * 0.72, 'Kitchen', 0.82)
  addText(topX1 * 0.56, midY + topH * 0.58, `(${topW1}' × ${topH}')`, 0.6)

  addText((topX1 + topX2) / 2, midY + topH * 0.42, bhk >= 3 ? 'Master Bed' : 'Bedroom', 0.82)
  addText((topX1 + topX2) / 2, midY + topH * 0.28, `(${topW2}' × ${topH}')`, 0.6)

  addText((topX2 + width) / 2, midY + topH * 0.42, 'Bedroom', 0.82)
  addText((topX2 + width) / 2, midY + topH * 0.28, `(${topW2}' × ${topH}')`, 0.6)

  addText(botX1 * 0.56, botH * 0.78, 'Living Room', 0.82)
  addText(botX1 * 0.56, botH * 0.65, `(${botW1}' × ${botH}')`, 0.58)

  addText((botX1 + botX2) / 2, botH * 0.76, 'Dining', 0.82)
  addText((botX1 + botX2) / 2, botH * 0.63, `(${botW2}' × ${botH}')`, 0.58)

  addText((botX2 + width) / 2, botH * 0.57, 'Bath', 0.78)
  addText((botX2 + width) / 2, botH * 0.45, `(${botW3}' × ${botH}')`, 0.54)

  const addBlock = (blockName: string, x: number, y: number, rotation = 0, scale = 1, layerId = 'furniture', color = 'ByLayer') =>
    els.push({ ...base, id: nextId('b'), type: 'block', layerId, color, thickness: blockName === 'Door' ? 7 : 2.2, blockName, x, y, rotation, scale, label: blockName })

  // Kitchen fixtures + dining nook
  addBlock('Stove', 1.45, depth - 2.35, 0, 1.55, 'furniture', '#cbd5e1')
  addBlock('Sink', 1.45, midY + 2.45, Math.PI / 2, 1.65, 'furniture', '#cbd5e1')
  addBlock('Table', 5.8, midY + 3.4, 0, 1.75, 'furniture', '#cbd5e1')

  // Bedroom 1 & Bedroom 2 beds
  addBlock('Bed', (topX1 + topX2) / 2, depth - 3.0, 0, 1.9, 'furniture', '#cbd5e1')
  addBlock('Bed', (topX2 + width) / 2, depth - 3.0, 0, 1.9, 'furniture', '#cbd5e1')

  // Living Room L-Sofa + coffee table + plant
  addBlock('Sofa', 5.6, 2.2, 0, 2.65, 'furniture', '#cbd5e1')
  addBlock('Sofa', 2.0, 5.2, Math.PI / 2, 2.05, 'furniture', '#cbd5e1')
  els.push({ ...base, id: nextId('ct'), type: 'rect', layerId: 'furniture', color: '#cbd5e1', thickness: 1.5, x: 4.5, y: 4.0, w: 3.6, h: 1.7, label: 'Coffee Table' })
  addBlock('Plant', 10.6, 2.1, 0, 2.0, 'furniture', '#4ade80')

  // Dining table
  addBlock('Table', (botX1 + botX2) / 2, 2.8, 0, 1.95, 'furniture', '#cbd5e1')

  // Bath fixtures (clear of center label band)
  addBlock('Toilet', width - 2.3, 2.55, Math.PI / 2, 2.0, 'furniture', '#cbd5e1')
  addBlock('Sink', width - 2.2, 8.15, 0, 1.75, 'furniture', '#cbd5e1')

  // Doors (blue swing arcs)
  addBlock('Door', 12.1, midY - 0.9, -Math.PI / 2, 2.35, 'doors', '#3b82f6')
  addBlock('Door', 21.8, midY - 0.9, -Math.PI / 2, 2.35, 'doors', '#3b82f6')
  addBlock('Door', botX2 + 0.95, midY - 1.15, Math.PI, 2.2, 'doors', '#3b82f6')

  // Windows (cyan glazing on perimeter walls)
  addBlock('Window', 5.0, depth - 0.28, 0, 2.9, 'windows', '#38bdf8')
  addBlock('Window', 15.0, depth - 0.28, 0, 2.7, 'windows', '#38bdf8')
  addBlock('Window', 25.0, depth - 0.28, 0, 2.7, 'windows', '#38bdf8')
  addBlock('Window', 5.4, 0.28, 0, 3.0, 'windows', '#38bdf8')
  addBlock('Window', 18.6, 0.28, 0, 2.9, 'windows', '#38bdf8')

  // Outer architectural dimensions (exact 30'-0" × 20'-0")
  els.push({
    ...base, id: nextId('d'), type: 'dimension', layerId: 'dimensions', color: '#f8fafc',
    thickness: 0, x: 0, y: depth, x2: width, y2: depth, dimStyleId: 'arch-ft', dimOffset: 2.0, label: `${width}'-0"`,
  })
  els.push({
    ...base, id: nextId('d'), type: 'dimension', layerId: 'dimensions', color: '#f8fafc',
    thickness: 0, x: 0, y: 0, x2: 0, y2: depth, dimStyleId: 'arch-ft', dimOffset: 2.0, label: `${depth}'-0"`,
  })

  return els
}

// Template 2: 36'-0" × 24'-0" architectural plan with Stairs & Balcony (inspired by media_1798369708622 / e72e8810)
export function build36x24Plan(): CadEntity[] {
  const w = 36, d = 24, wt = 0.55, it = 0.36
  const els: CadEntity[] = []
  const base = { color: 'ByLayer', linetype: 'ByLayer' as const, lineweight: 0, transparency: 0, material: 'ByLayer' }
  const addWall = (x: number, y: number, ww: number, hh: number, label: string) =>
    els.push({ ...base, id: nextId('w'), type: 'rect', layerId: 'walls', thickness: 9.0, x, y, w: ww, h: hh, label })
  const addCol = (cx: number, cy: number) =>
    els.push({ ...base, id: nextId('col'), type: 'rect', layerId: 'walls', color: '#ef4444', hatchPattern: 'solid', thickness: 9.5, x: cx - 0.45, y: cy - 0.45, w: 0.9, h: 0.9, label: 'Column' })
  const addText = (x: number, y: number, text: string, fs = 0.85) =>
    els.push({ ...base, id: nextId('t'), type: 'text', layerId: 'text', thickness: 0, x, y, text, fontSize: fs, label: text })
  const addBlock = (blockName: string, x: number, y: number, rotation = 0, scale = 1.9, layerId = 'furniture', color = '#cbd5e1') =>
    els.push({ ...base, id: nextId('b'), type: 'block', layerId, color, thickness: blockName === 'Door' ? 7 : 2.2, blockName, x, y, rotation, scale, label: blockName })

  // Outer shell + exact room splits: Top (10+12+14=36, h=12), Bottom (18+8+4+6=36, h=12)
  addWall(0, 0, w, wt, 'South Wall'); addWall(0, d - wt, w, wt, 'North Wall')
  addWall(0, wt, wt, d - 2 * wt, 'West Wall'); addWall(w - wt, wt, wt, d - 2 * wt, 'East Wall')
  addWall(wt, 12 - it / 2, w - 2 * wt, it, 'Mid Horizontal Wall')
  addWall(10, 12, it, 12 - wt, 'Kitchen/Dining Wall')
  addWall(22, 12, it, 12 - wt, 'Dining/Bedroom Wall')
  addWall(18, wt, it, 12 - wt, 'Living/Bath Wall')
  addWall(26, wt, it, 12 - wt, 'Bath/Balcony Wall')
  addWall(30, wt, it, 12 - wt, 'Balcony/Stair Wall')

  ;[[0.35, 0.35], [w - 0.35, 0.35], [0.35, d - 0.35], [w - 0.35, d - 0.35], [10, 12], [22, 12], [18, 12], [26, 12]].forEach(([cx, cy]) => addCol(cx, cy))

  addText(5.2, 19.2, 'Kitchen'); addText(5.2, 17.8, "(10' × 12')", 0.6)
  addText(16.0, 20.5, 'Dining'); addText(16.0, 19.1, "(12' × 12')", 0.6)
  addText(29.0, 16.5, 'Bedroom'); addText(29.0, 15.1, "(14' × 12')", 0.6)
  addText(9.2, 8.2, 'Living Room'); addText(9.2, 6.8, "(18' × 12')", 0.6)
  addText(22.1, 7.6, 'Bathroom'); addText(22.1, 6.2, "(8' × 12')", 0.56)
  addText(28.0, 6.5, 'Balcony', 0.72); addText(28.0, 5.2, "(4' × 12')", 0.5)

  addBlock('Stove', 2.0, 21.5, 0, 1.7)
  addBlock('Sink', 2.0, 14.5, Math.PI / 2, 1.8)
  addBlock('Table', 16.0, 15.2, 0, 2.0)
  addBlock('Bed', 29.0, 20.6, 0, 2.1)
  addBlock('Sofa', 7.5, 2.5, 0, 2.8)
  addBlock('Toilet', 22.1, 2.6, Math.PI / 2, 2.0)
  addBlock('Plant', 28.0, 2.2, 0, 2.1, 'furniture', '#4ade80')
  addBlock('Stairs', 33.1, 6.0, 0, 3.0, 'walls', '#e2e8f0')
  addBlock('NorthArrow', w + 4.0, d - 3.0, 0, 2.2, 'dimensions', '#e2e8f0')

  addBlock('Door', 13.5, 11.1, -Math.PI / 2, 2.3, 'doors', '#3b82f6')
  addBlock('Door', 24.5, 11.1, -Math.PI / 2, 2.3, 'doors', '#3b82f6')
  addBlock('Window', 5.0, d - 0.28, 0, 2.9, 'windows', '#38bdf8')
  addBlock('Window', 16.0, d - 0.28, 0, 2.9, 'windows', '#38bdf8')
  addBlock('Window', 29.0, d - 0.28, 0, 3.0, 'windows', '#38bdf8')
  addBlock('Window', 8.0, 0.28, 0, 3.2, 'windows', '#38bdf8')

  els.push({ ...base, id: nextId('d'), type: 'dimension', layerId: 'dimensions', color: '#f8fafc', thickness: 0, x: 0, y: d, x2: w, y2: d, dimOffset: 2.2, label: "36'-0\"" })
  els.push({ ...base, id: nextId('d'), type: 'dimension', layerId: 'dimensions', color: '#f8fafc', thickness: 0, x: 0, y: 0, x2: 0, y2: d, dimOffset: 2.2, label: "24'-0\"" })
  return els
}

// Template 3: 15.0m × 10.0m (15000 × 10000 mm) Metric 3BHK plan (inspired by media_1798369708539)
export function build15x10MetricPlan(): CadEntity[] {
  const w = 15, d = 10, wt = 0.25, it = 0.16
  const els: CadEntity[] = []
  const base = { color: 'ByLayer', linetype: 'ByLayer' as const, lineweight: 0, transparency: 0, material: 'ByLayer' }
  const addWall = (x: number, y: number, ww: number, hh: number, label: string) =>
    els.push({ ...base, id: nextId('w'), type: 'rect', layerId: 'walls', thickness: 2.85, x, y, w: ww, h: hh, label })
  const addCol = (cx: number, cy: number) =>
    els.push({ ...base, id: nextId('col'), type: 'rect', layerId: 'walls', color: '#ef4444', hatchPattern: 'solid', thickness: 3.0, x: cx - 0.18, y: cy - 0.18, w: 0.36, h: 0.36, label: 'Column' })
  const addText = (x: number, y: number, text: string, fs = 0.42) =>
    els.push({ ...base, id: nextId('t'), type: 'text', layerId: 'text', thickness: 0, x, y, text, fontSize: fs, label: text })
  const addBlock = (blockName: string, x: number, y: number, rotation = 0, scale = 0.9, layerId = 'furniture', color = '#cbd5e1') =>
    els.push({ ...base, id: nextId('b'), type: 'block', layerId, color, thickness: blockName === 'Door' ? 2.1 : 0.75, blockName, x, y, rotation, scale, label: blockName })

  addWall(0, 0, w, wt, 'South Wall'); addWall(0, d - wt, w, wt, 'North Wall')
  addWall(0, wt, wt, d - 2 * wt, 'West Wall'); addWall(w - wt, wt, wt, d - 2 * wt, 'East Wall')
  addWall(4.2, wt, it, d - 2 * wt, 'Kitchen/Living Divider')
  addWall(7.5, wt, it, d - 2 * wt, 'Core Wall')
  addWall(wt, 4.6, 7.5 - wt, it, 'Horiz Left Wall')
  addWall(7.5 + it, 4.8, 7.5 - it - wt, it, 'Horiz Right Wall')
  addWall(11.3, 4.8, it, d - 4.8 - wt, 'Bed1/Bed2 Wall')

  ;[[0.15, 0.15], [w - 0.15, 0.15], [0.15, d - 0.15], [w - 0.15, d - 0.15], [7.5, 4.8], [7.5, d - 0.15], [7.5, 0.15]].forEach(([cx, cy]) => addCol(cx, cy))

  addText(2.2, 8.2, 'Kitchen'); addText(2.2, 7.5, '(4.2 × 5.2 m)', 0.3)
  addText(5.85, 7.4, 'Living & Dining'); addText(5.85, 6.7, '(3.3 × 5.2 m)', 0.3)
  addText(9.4, 6.9, 'Master Bed'); addText(9.4, 6.2, '(3.8 × 5.0 m)', 0.3)
  addText(13.1, 6.9, 'Bedroom 2'); addText(13.1, 6.2, '(3.7 × 5.0 m)', 0.3)
  addText(3.9, 2.8, 'Living Room'); addText(3.9, 2.1, '(7.3 × 4.6 m)', 0.3)
  addText(11.2, 3.0, 'Bedroom 3'); addText(11.2, 2.3, '(7.3 × 4.8 m)', 0.3)

  addBlock('Stove', 0.9, 9.1, 0, 0.78); addBlock('Sink', 0.9, 5.7, Math.PI / 2, 0.8)
  addBlock('Table', 2.2, 6.0, 0, 0.85)
  addBlock('Bed', 9.4, 8.6, 0, 0.9)
  addBlock('Bed', 13.1, 8.6, 0, 0.9)
  addBlock('Bed', 12.8, 1.8, Math.PI / 2, 0.9)
  addBlock('Sofa', 2.5, 1.2, 0, 1.1)
  addBlock('Plant', 6.5, 1.0, 0, 0.85, 'furniture', '#4ade80')
  addBlock('Plant', 14.0, 0.9, 0, 0.85, 'furniture', '#4ade80')
  addBlock('Door', 8.3, 4.3, -Math.PI / 2, 0.95, 'doors', '#3b82f6')
  addBlock('Window', 2.1, d - 0.12, 0, 1.3, 'windows', '#38bdf8')
  addBlock('Window', 9.4, d - 0.12, 0, 1.3, 'windows', '#38bdf8')
  addBlock('Window', 13.1, d - 0.12, 0, 1.3, 'windows', '#38bdf8')

  els.push({ ...base, id: nextId('d'), type: 'dimension', layerId: 'dimensions', color: '#f8fafc', thickness: 0, x: 0, y: d, x2: w, y2: d, dimOffset: 0.95, label: '15.0 m' })
  els.push({ ...base, id: nextId('d'), type: 'dimension', layerId: 'dimensions', color: '#f8fafc', thickness: 0, x: 0, y: 0, x2: 0, y2: d, dimOffset: 0.95, label: '10.0 m' })
  return els
}

export function createDocument(name: string, withStarterPlan = true): CadDocument {
  return {
    id: nextId('doc'),
    name,
    filePath: null,
    dirty: false,
    units: 'ft',
    entities: withStarterPlan ? buildStarterFloorPlan(30, 20, 2) : [],
    layers: DEFAULT_LAYERS.map((l) => ({ ...l })),
    activeLayerId: '0',
    dimStyles: DEFAULT_DIM_STYLES.map((s) => ({ ...s })),
    activeDimStyleId: 'arch-ft',
    visualStyle: '2D Wireframe',
    layout: 'Model',
    activeSheetId: 'A01',
    xrefs: [],
    historyPast: [],
    historyFuture: [],
  }
}
