// AutoCAD/BricsCAD .pat hatch pattern compiler & clipper (ported from mozman/ezdxf tools/pattern.py)

import type { Vec2 } from './types'

export interface PatLine {
  angleDeg: number
  origin: [number, number]
  offset: [number, number] // rotated into world space by angleDeg during compile
  dashes: number[] // >0 pen down, <0 gap, 0 dot
}

export interface CompiledPat {
  name: string
  description: string
  lines: PatLine[]
}

export const IMPERIAL_SCALE_FACTOR = 1 / 25.4
export const DEFAULT_MAX_HATCH_PIECES = 2400

function rotateVecDeg(x: number, y: number, deg: number): [number, number] {
  const rad = (deg * Math.PI) / 180
  const cos = Math.cos(rad)
  const sin = Math.sin(rad)
  return [x * cos - y * sin, x * sin + y * cos]
}

// Compile standard .pat text: `*NAME,Description` followed by `angle, ox, oy, dx, dy, dash1, ...`
export function parsePatText(content: string): Record<string, CompiledPat> {
  const rawLines = content
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter((l) => l.length > 0 && !l.startsWith(';'))

  const out: Record<string, CompiledPat> = {}
  let current: CompiledPat | null = null

  for (const line of rawLines) {
    if (line.startsWith('*')) {
      const commaIdx = line.indexOf(',')
      const name = (commaIdx >= 0 ? line.slice(1, commaIdx) : line.slice(1)).trim().toUpperCase()
      const description = commaIdx >= 0 ? line.slice(commaIdx + 1).trim() : ''
      if (!name) continue
      current = { name, description, lines: [] }
      out[name] = current
      continue
    }
    if (!current) continue
    const nums = line
      .split(',')
      .map((s) => Number(s.trim()))
      .filter((n) => Number.isFinite(n))
    if (nums.length < 5) continue
    const angleDeg = nums[0]
    const ox = nums[1]
    const oy = nums[2]
    // Crucial ezdxf rule: rotate (delta_x, delta_y) by pattern line angle
    const [rotDx, rotDy] = rotateVecDeg(nums[3], nums[4], angleDeg)
    const dashes = nums.slice(5)
    current.lines.push({
      angleDeg,
      origin: [ox, oy],
      offset: [rotDx, rotDy],
      dashes,
    })
  }
  return out
}

export function scalePatLines(lines: PatLine[], factor = 1, extraAngleDeg = 0, measurement: 0 | 1 = 1): PatLine[] {
  const f = factor * (measurement === 1 ? 1 : IMPERIAL_SCALE_FACTOR)
  return lines.map((l) => {
    const [ox, oy] = extraAngleDeg ? rotateVecDeg(l.origin[0], l.origin[1], extraAngleDeg) : l.origin
    const [dx, dy] = extraAngleDeg ? rotateVecDeg(l.offset[0], l.offset[1], extraAngleDeg) : l.offset
    return {
      angleDeg: ((l.angleDeg + extraAngleDeg) % 360 + 360) % 360,
      origin: [ox * f, oy * f],
      offset: [dx * f, dy * f],
      dashes: l.dashes.map((d) => d * f),
    }
  })
}

export const BUILTIN_PAT_TEXT = `
*ANSI31,ANSI Iron, Brick, Stone masonry
45, 0,0, 0,0.45
*ANSI32,ANSI Steel
45, 0,0, 0,0.9
45, 0.25,0, 0,0.9
*ANSI33,ANSI Bronze, Brass, Copper
45, 0,0, 0,0.65, 0.35,-0.2
*ANSI34,ANSI Plastic, Rubber
45, 0,0, 0,1.2
45, 0.2,0, 0,1.2
45, 0.4,0, 0,1.2
*STEEL,Diagonal steel cross
45, 0,0, 0,0.55
135, 0,0, 0,1.1
*ANGLE,Angle steel
0, 0,0, 0,0.65, 0.35,-0.3
90, 0,0, 0,0.65, 0.35,-0.3
*CROSS,Orthogonal grid cross
0, 0,0, 0,0.75
90, 0,0, 0,0.75
*BRICK,Brick or masonry-type surface
0, 0,0, 0,0.45
90, 0,0, 0.45,0.9, 0.45,-0.45
*CONCRETE,Concrete aggregate
0, 0,0, 0.65,0.85, 0.14,-1.05
60, 0.2,0.15, 0.75,0.8, 0.12,-1.1
120, 0.45,0.1, 0.85,0.7, 0.1,-1.0
*HONEY,Honeycomb pattern
0, 0,0, 0.45,0.7794, 0.3,-0.6
120, 0,0, 0.45,0.7794, 0.3,-0.6
60, 0,0, 0.45,0.7794, 0.3,-0.6
*AR-SAND,Random dot sand
37, 0,0, 0.3,0.4, 0,-0.25,0,-0.35
142, 0.12,0.08, 0.35,0.45, 0,-0.2,0,-0.4
*TILE,Square floor ceramic tile grid
0, 0,0, 0,1.0
90, 0,0, 0,1.0
*WOOD,Timber flooring planks
0, 0,0, 0,0.4
90, 0,0, 1.2,0.8, 0.4,-0.4
*GRAVEL,Crushed stone sub-base
30, 0,0, 0.5,0.65, 0.18,-0.52
150, 0.25,0.12, 0.48,0.62, 0.15,-0.55
90, 0.15,0.3, 0.6,0.55, 0.1,-0.6
*INSUL,Thermal / acoustic batting
45, 0,0, 0.35,0.35, 0.22,-0.15
135, 0.18,0.18, 0.35,0.35, 0.22,-0.15
*MARBLE,Veined marble floor slab
18, 0,0, 0.4,1.1, 0.65,-0.55
-12, 0.3,0.5, 0.5,1.2, 0.4,-0.7
*WATER,Pool / tank water ripples
0, 0,0, 0.35,0.45, 0.45,-0.35
0, 0.2,0.22, 0.35,0.45, 0.35,-0.45
*EARTH,Soil / compacted earth fill
0, 0,0, 0.6,0.6, 0.3,-0.3
90, 0.3,0.3, 0.6,0.6, 0.3,-0.3
*GRASS,Landscape lawn stipple
60, 0,0, 0.5,0.6, 0.16,-0.54
120, 0.08,0, 0.5,0.6, 0.16,-0.54
*GRID,Orthogonal reference grid
0, 0,0, 0,0.5
90, 0,0, 0,0.5
*DOTS,Uniform stipple dots
0, 0,0, 0.35,0.35, 0,-0.35
`

export const BUILTIN_PAT_LIBRARY: Record<string, CompiledPat> = parsePatText(BUILTIN_PAT_TEXT)

export function getPatPattern(name: string, customLib?: Record<string, CompiledPat>): CompiledPat | undefined {
  const key = name.trim().toUpperCase()
  return customLib?.[key] ?? BUILTIN_PAT_LIBRARY[key]
}

// Clip a horizontal line y=Y against polygon loops using even-odd parity (supports islands automatically!)
function clipScanlineEvenOdd(loops: Vec2[][], y: number): [number, number][] {
  const xs: number[] = []
  for (const loop of loops) {
    const n = loop.length
    if (n < 3) continue
    for (let i = 0; i < n; i++) {
      const a = loop[i]
      const b = loop[(i + 1) % n]
      const cond = (a.y <= y && b.y > y) || (b.y <= y && a.y > y)
      if (!cond) continue
      const t = (y - a.y) / (b.y - a.y)
      xs.push(a.x + t * (b.x - a.x))
    }
  }
  xs.sort((a, b) => a - b)
  const spans: [number, number][] = []
  for (let i = 0; i + 1 < xs.length; i += 2) {
    if (xs[i + 1] - xs[i] > 1e-5) spans.push([xs[i], xs[i + 1]])
  }
  return spans
}

export function generateClippedHatchLines(
  loops: Vec2[][],
  patLines: PatLine[],
  scale = 1,
  extraAngleDeg = 0,
  maxPieces = DEFAULT_MAX_HATCH_PIECES,
): { ok: true; segments: { x1: number; y1: number; x2: number; y2: number }[] } | { ok: false; code: 'HATCH_TOO_DENSE' } {
  const sc = Math.max(0.05, scale)
  const scaled = scalePatLines(patLines, sc, extraAngleDeg, 1)
  const segments: { x1: number; y1: number; x2: number; y2: number }[] = []

  for (const pl of scaled) {
    const rad = (pl.angleDeg * Math.PI) / 180
    const cos = Math.cos(-rad)
    const sin = Math.sin(-rad)
    const rotLoops = loops.map((lp) => lp.map((p) => ({ x: p.x * cos - p.y * sin, y: p.x * sin + p.y * cos })))
    let minY = Infinity
    let maxY = -Infinity
    for (const lp of rotLoops) {
      for (const p of lp) {
        if (p.y < minY) minY = p.y
        if (p.y > maxY) maxY = p.y
      }
    }
    if (!Number.isFinite(minY)) continue
    // Spacing perpendicular to the rotated line direction
    const [, rawStep] = rotateVecDeg(pl.offset[0], pl.offset[1], -pl.angleDeg)
    const step = Math.abs(rawStep)
    if (step < 1e-4) continue

    const estLines = Math.ceil((maxY - minY) / step)
    if (estLines > maxPieces) return { ok: false, code: 'HATCH_TOO_DENSE' }

    const startK = Math.floor((minY - pl.origin[1]) / step)
    const endK = Math.ceil((maxY - pl.origin[1]) / step)
    const cBack = Math.cos(rad)
    const sBack = Math.sin(rad)

    for (let k = startK; k <= endK; k++) {
      const y = k * step + (pl.origin[0] * sin + pl.origin[1] * cos)
      const spans = clipScanlineEvenOdd(rotLoops, y)
      for (const [xa, xb] of spans) {
        if (!pl.dashes.length) {
          if (segments.length >= maxPieces) return { ok: false, code: 'HATCH_TOO_DENSE' }
          segments.push({
            x1: xa * cBack - y * sBack,
            y1: xa * sBack + y * cBack,
            x2: xb * cBack - y * sBack,
            y2: xb * sBack + y * cBack,
          })
        } else {
          // Walk dash pattern along span [xa, xb]
          let totalPeriod = 0
          for (const d of pl.dashes) totalPeriod += Math.abs(d)
          if (totalPeriod < 1e-4) continue
          let cur = Math.floor(xa / totalPeriod) * totalPeriod
          let idx = 0
          while (cur < xb) {
            const d = pl.dashes[idx % pl.dashes.length]
            const len = Math.abs(d) || 0.03 * sc
            const segA = Math.max(xa, cur)
            const segB = Math.min(xb, cur + len)
            if (d >= 0 && segB - segA > 1e-4) {
              if (segments.length >= maxPieces) return { ok: false, code: 'HATCH_TOO_DENSE' }
              segments.push({
                x1: segA * cBack - y * sBack,
                y1: segA * sBack + y * cBack,
                x2: segB * cBack - y * sBack,
                y2: segB * sBack + y * cBack,
              })
            }
            cur += len
            idx++
          }
        }
      }
    }
  }

  return { ok: true, segments }
}
