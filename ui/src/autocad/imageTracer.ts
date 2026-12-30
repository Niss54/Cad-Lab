// Client-side raster floor-plan Image Tracer: Otsu threshold -> Zhang-Suen thinning -> axis runs + RDP contours

import { nextId } from './geometry'
import type { CadEntity, Vec2 } from './types'

export interface RasterBitmap {
  width: number
  height: number
  rgba: Uint8ClampedArray
}

export interface TraceOptions {
  threshold?: number // 0..255; omitted = auto Otsu
  invert?: boolean // true when light walls sit on dark background
  worldWidth: number
  originX?: number
  originY?: number
  minLenPx?: number
  orthoSnapDeg?: number
  layerId?: string
}

export interface TraceStats {
  width: number
  height: number
  threshold: number
  rawSegments: number
  mergedLines: number
  elapsedMs: number
}

export interface TraceResult {
  entities: CadEntity[]
  pixelSegments: { x1: number; y1: number; x2: number; y2: number }[]
  stats: TraceStats
}

interface Seg2 {
  x1: number
  y1: number
  x2: number
  y2: number
}

export function computeGrayscale(bmp: RasterBitmap): Uint8Array {
  const n = bmp.width * bmp.height
  const gray = new Uint8Array(n)
  const d = bmp.rgba
  for (let i = 0; i < n; i++) {
    const o = i * 4
    const a = d[o + 3] / 255
    const lum = 0.299 * d[o] + 0.587 * d[o + 1] + 0.114 * d[o + 2]
    // Composite transparent pixels over white paper
    gray[i] = Math.round(lum * a + 255 * (1 - a))
  }
  return gray
}

export function computeOtsuThreshold(gray: Uint8Array): number {
  const hist = new Uint32Array(256)
  for (let i = 0; i < gray.length; i++) hist[gray[i]]++
  const total = gray.length || 1
  let sumAll = 0
  for (let i = 0; i < 256; i++) sumAll += i * hist[i]

  let sumBg = 0
  let wBg = 0
  let maxVar = -1
  let bestLo = 128
  let bestHi = 128
  for (let t = 0; t < 256; t++) {
    wBg += hist[t]
    if (wBg === 0) continue
    const wFg = total - wBg
    if (wFg === 0) break
    sumBg += t * hist[t]
    const mBg = sumBg / wBg
    const mFg = (sumAll - sumBg) / wFg
    const between = wBg * wFg * (mBg - mFg) * (mBg - mFg)
    if (between > maxVar + 1e-6) {
      maxVar = between
      bestLo = t
      bestHi = t
    } else if (Math.abs(between - maxVar) <= 1e-6) {
      bestHi = t
    }
  }
  // Pick the midpoint of a bimodal plateau so strict `< threshold` cleanly separates foreground/background
  return Math.round((bestLo + bestHi + 1) / 2)
}

export function binarizeGray(gray: Uint8Array, threshold: number, invert: boolean): Uint8Array {
  const bin = new Uint8Array(gray.length)
  for (let i = 0; i < gray.length; i++) {
    const dark = gray[i] < threshold
    bin[i] = invert ? (dark ? 0 : 1) : dark ? 1 : 0
  }
  return bin
}

// Two-subiteration Zhang-Suen thinning collapses thick walls to 1px centerlines
export function zhangSuenThin(src: Uint8Array, w: number, h: number, maxIter = 36): Uint8Array {
  const img = new Uint8Array(src)
  const toClear: number[] = []

  for (let iter = 0; iter < maxIter; iter++) {
    let changed = false
    for (let step = 0; step < 2; step++) {
      toClear.length = 0
      for (let y = 1; y < h - 1; y++) {
        const row = y * w
        for (let x = 1; x < w - 1; x++) {
          const idx = row + x
          if (!img[idx]) continue
          const p2 = img[idx - w]
          const p3 = img[idx - w + 1]
          const p4 = img[idx + 1]
          const p5 = img[idx + w + 1]
          const p6 = img[idx + w]
          const p7 = img[idx + w - 1]
          const p8 = img[idx - 1]
          const p9 = img[idx - w - 1]
          const B = p2 + p3 + p4 + p5 + p6 + p7 + p8 + p9
          if (B < 2 || B > 6) continue
          let A = 0
          if (!p2 && p3) A++
          if (!p3 && p4) A++
          if (!p4 && p5) A++
          if (!p5 && p6) A++
          if (!p6 && p7) A++
          if (!p7 && p8) A++
          if (!p8 && p9) A++
          if (!p9 && p2) A++
          if (A !== 1) continue
          if (step === 0) {
            if (p2 * p4 * p6 !== 0 || p4 * p6 * p8 !== 0) continue
          } else {
            if (p2 * p4 * p8 !== 0 || p2 * p6 * p8 !== 0) continue
          }
          toClear.push(idx)
        }
      }
      if (toClear.length) {
        changed = true
        for (let i = 0; i < toClear.length; i++) img[toClear[i]] = 0
      }
    }
    if (!changed) break
  }
  return img
}

function perpDist(p: Vec2, a: Vec2, b: Vec2): number {
  const dx = b.x - a.x
  const dy = b.y - a.y
  const len = Math.hypot(dx, dy)
  if (len < 1e-6) return Math.hypot(p.x - a.x, p.y - a.y)
  return Math.abs(dy * p.x - dx * p.y + b.x * a.y - b.y * a.x) / len
}

export function simplifyRdp(points: Vec2[], epsilon: number): Vec2[] {
  if (points.length <= 2) return points
  let maxD = -1
  let split = 0
  const first = points[0]
  const last = points[points.length - 1]
  for (let i = 1; i < points.length - 1; i++) {
    const d = perpDist(points[i], first, last)
    if (d > maxD) {
      maxD = d
      split = i
    }
  }
  if (maxD > epsilon) {
    const left = simplifyRdp(points.slice(0, split + 1), epsilon)
    const right = simplifyRdp(points.slice(split), epsilon)
    return [...left.slice(0, -1), ...right]
  }
  return [first, last]
}

function extractAxisRuns(skel: Uint8Array, w: number, h: number, minLen: number): { segs: Seg2[]; used: Uint8Array } {
  const segs: Seg2[] = []
  const used = new Uint8Array(skel.length)

  // Horizontal runs (allow 1px gap bridge so dashed junction breaks stay unified)
  for (let y = 0; y < h; y++) {
    let x = 0
    while (x < w) {
      if (!skel[y * w + x]) { x++; continue }
      const start = x
      let end = x
      let gap = 0
      x++
      while (x < w) {
        if (skel[y * w + x]) { end = x; gap = 0; x++ }
        else if (gap === 0 && x + 1 < w && skel[y * w + x + 1]) { gap = 1; x++ }
        else break
      }
      if (end - start + 1 >= minLen) {
        segs.push({ x1: start, y1: y, x2: end, y2: y })
        for (let k = start; k <= end; k++) if (skel[y * w + k]) used[y * w + k] = 1
      }
    }
  }

  // Vertical runs
  for (let x = 0; x < w; x++) {
    let y = 0
    while (y < h) {
      if (!skel[y * w + x]) { y++; continue }
      const start = y
      let end = y
      let gap = 0
      y++
      while (y < h) {
        if (skel[y * w + x]) { end = y; gap = 0; y++ }
        else if (gap === 0 && y + 1 < h && skel[(y + 1) * w + x]) { gap = 1; y++ }
        else break
      }
      if (end - start + 1 >= minLen) {
        segs.push({ x1: x, y1: start, x2: x, y2: end })
        for (let k = start; k <= end; k++) if (skel[k * w + x]) used[k * w + x] = 1
      }
    }
  }

  return { segs, used }
}

const NEIGH8 = [
  [1, 0], [1, 1], [0, 1], [-1, 1],
  [-1, 0], [-1, -1], [0, -1], [1, -1],
]

// Trim only a short dead end that meets a real junction. Count steps up to
// (but not including) the junction and cap the search even for large minLen.
function pruneCornerSpurs(skel: Uint8Array, w: number, h: number, minLen: number) {
  const maxSteps = Math.min(5, minLen - 1)
  const junction = -2

  // After excluding the incoming edge, a chain has one way forward.
  function nextPixel(idx: number, prev: number): number {
    const x = idx % w
    const y = Math.floor(idx / w)
    let next = -1
    for (const [dx, dy] of NEIGH8) {
      const nx = x + dx
      const ny = y + dy
      if (nx < 0 || nx >= w || ny < 0 || ny >= h) continue
      const ni = ny * w + nx
      if (ni === prev || !skel[ni]) continue
      // A diagonal shortcut across a right angle would turn a bend into a fork.
      if (dx && dy && (skel[idx + dx] || skel[idx + dy * w])) continue
      if (next >= 0) return junction
      next = ni
    }
    return next
  }

  const spurs = new Map<number, number[]>()
  const path: number[] = []
  for (let start = 0; start < skel.length; start++) {
    if (!skel[start]) continue
    let prev = start
    let current = nextPixel(start, -1)
    if (current < 0) continue // Only start from a single-neighbor endpoint.
    path.length = 0
    while (path.length < maxSteps) {
      path.push(prev)
      const next = nextPixel(current, prev)
      if (next === junction) {
        // Multiple short arms can be one continuous wall. Keep ambiguous forks.
        spurs.set(current, spurs.has(current) ? [] : path.slice())
        break
      }
      if (next < 0) break
      prev = current
      current = next
    }
  }

  // Defer changes so that removing one tip cannot create another in this pass.
  for (const spur of spurs.values()) {
    for (const idx of spur) skel[idx] = 0
  }
}

function extractResidualChains(skel: Uint8Array, used: Uint8Array, w: number, h: number, minLen: number): Seg2[] {
  const visited = new Uint8Array(skel.length)
  const segs: Seg2[] = []

  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const startIdx = y * w + x
      if (!skel[startIdx] || used[startIdx] || visited[startIdx]) continue
      const chain: Vec2[] = [{ x, y }]
      visited[startIdx] = 1
      let cx = x
      let cy = y
      for (let step = 0; step < 2000; step++) {
        let moved = false
        for (let k = 0; k < 8; k++) {
          const nx = cx + NEIGH8[k][0]
          const ny = cy + NEIGH8[k][1]
          if (nx < 0 || ny < 0 || nx >= w || ny >= h) continue
          const ni = ny * w + nx
          if (skel[ni] && !used[ni] && !visited[ni]) {
            visited[ni] = 1
            chain.push({ x: nx, y: ny })
            cx = nx
            cy = ny
            moved = true
            break
          }
        }
        if (!moved) break
      }
      if (chain.length < minLen) continue
      const simp = simplifyRdp(chain, 1.35)
      for (let i = 0; i < simp.length - 1; i++) {
        const a = simp[i]
        const b = simp[i + 1]
        if (Math.hypot(b.x - a.x, b.y - a.y) >= Math.max(3, minLen * 0.6)) {
          segs.push({ x1: a.x, y1: a.y, x2: b.x, y2: b.y })
        }
      }
    }
  }
  return segs
}

function snapOrtho(seg: Seg2, degTol: number): Seg2 {
  const dx = seg.x2 - seg.x1
  const dy = seg.y2 - seg.y1
  const len = Math.hypot(dx, dy)
  if (len < 1e-4) return seg
  const ang = Math.abs((Math.atan2(dy, dx) * 180) / Math.PI)
  if (ang <= degTol || ang >= 180 - degTol) {
    const my = (seg.y1 + seg.y2) / 2
    return { x1: seg.x1, y1: my, x2: seg.x2, y2: my }
  }
  if (Math.abs(ang - 90) <= degTol) {
    const mx = (seg.x1 + seg.x2) / 2
    return { x1: mx, y1: seg.y1, x2: mx, y2: seg.y2 }
  }
  return seg
}

function mergeAxisCollinear(segs: Seg2[], axisTol = 1.6, gapTol = 4.0): Seg2[] {
  const horiz: Seg2[] = []
  const vert: Seg2[] = []
  const other: Seg2[] = []

  for (const s of segs) {
    if (Math.abs(s.y2 - s.y1) < 1e-3) {
      horiz.push(s.x1 <= s.x2 ? s : { x1: s.x2, y1: s.y2, x2: s.x1, y2: s.y1 })
    } else if (Math.abs(s.x2 - s.x1) < 1e-3) {
      vert.push(s.y1 <= s.y2 ? s : { x1: s.x2, y1: s.y2, x2: s.x1, y2: s.y1 })
    } else {
      other.push(s)
    }
  }

  const mergeList = (list: Seg2[], isHoriz: boolean): Seg2[] => {
    const sorted = [...list].sort((a, b) => (isHoriz ? a.y1 - b.y1 || a.x1 - b.x1 : a.x1 - b.x1 || a.y1 - b.y1))
    const out: Seg2[] = []
    for (const s of sorted) {
      const hit = out.find((m) =>
        isHoriz
          ? Math.abs(m.y1 - s.y1) <= axisTol && s.x1 <= m.x2 + gapTol && s.x2 >= m.x1 - gapTol
          : Math.abs(m.x1 - s.x1) <= axisTol && s.y1 <= m.y2 + gapTol && s.y2 >= m.y1 - gapTol,
      )
      if (!hit) {
        out.push({ ...s })
      } else if (isHoriz) {
        hit.y1 = hit.y2 = (hit.y1 + s.y1) / 2
        hit.x1 = Math.min(hit.x1, s.x1)
        hit.x2 = Math.max(hit.x2, s.x2)
      } else {
        hit.x1 = hit.x2 = (hit.x1 + s.x1) / 2
        hit.y1 = Math.min(hit.y1, s.y1)
        hit.y2 = Math.max(hit.y2, s.y2)
      }
    }
    return out
  }

  return [...mergeList(horiz, true), ...mergeList(vert, false), ...other]
}

function nowMs(): number {
  return Date.now()
}

export function traceBitmapToEntities(bmp: RasterBitmap, opts: TraceOptions): TraceResult {
  const t0 = nowMs()
  const w = bmp.width
  const h = bmp.height
  const gray = computeGrayscale(bmp)
  const threshold = opts.threshold ?? computeOtsuThreshold(gray)
  const invert = Boolean(opts.invert)
  const minLen = Math.max(3, Math.round(opts.minLenPx ?? 6))
  const orthoDeg = opts.orthoSnapDeg ?? 6
  const layerId = opts.layerId ?? 'traced'

  const bin = binarizeGray(gray, threshold, invert)
  const skel = zhangSuenThin(bin, w, h)
  pruneCornerSpurs(skel, w, h, minLen)
  const { segs: axisSegs, used } = extractAxisRuns(skel, w, h, minLen)
  const diagSegs = extractResidualChains(skel, used, w, h, minLen)
  const raw = [...axisSegs, ...diagSegs].map((s) => snapOrtho(s, orthoDeg))
  const merged = mergeAxisCollinear(raw)

  const worldWidth = Math.max(1, opts.worldWidth)
  const worldHeight = worldWidth * (h / Math.max(1, w))
  const ox = opts.originX ?? 0
  const oy = opts.originY ?? 0
  const scaleX = worldWidth / Math.max(1, w)
  const scaleY = worldHeight / Math.max(1, h)

  const entities: CadEntity[] = merged.map((s) => ({
    id: nextId('trc'),
    type: 'line',
    layerId,
    color: 'ByLayer',
    linetype: 'ByLayer',
    lineweight: 0,
    transparency: 0,
    material: 'ByLayer',
    thickness: layerId === 'walls' || layerId === 'traced' ? 9.0 : 0,
    x: ox + s.x1 * scaleX,
    y: oy + (h - s.y1) * scaleY,
    x2: ox + s.x2 * scaleX,
    y2: oy + (h - s.y2) * scaleY,
    label: 'Traced Wall',
  }))

  return {
    entities,
    pixelSegments: merged,
    stats: {
      width: w,
      height: h,
      threshold,
      rawSegments: raw.length,
      mergedLines: merged.length,
      elapsedMs: Number((nowMs() - t0).toFixed(1)),
    },
  }
}
