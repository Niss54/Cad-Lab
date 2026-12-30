// Real Activity Insights: Revision Snapshot ring buffer + visual CAD/DXF diff engine

import { entityBBox, nextId } from './geometry'
import type { CadDocument, CadEntity, Vec2 } from './types'

export interface DrawingSnapshot {
  id: string
  label: string
  timestamp: string
  entityCount: number
  entities: CadEntity[]
}

export type DiffKind = 'added' | 'removed' | 'moved' | 'unchanged'

export interface DiffEntry {
  key: string
  kind: DiffKind
  entityType: string
  layerId: string
  summary: string
  before?: CadEntity
  after?: CadEntity
  deltaDist?: number
  fromCenter?: Vec2
  toCenter?: Vec2
}

export interface DrawingDiffReport {
  baseLabel: string
  targetLabel: string
  tol: number
  added: DiffEntry[]
  removed: DiffEntry[]
  moved: DiffEntry[]
  unchangedCount: number
  summary: string
}

export const MAX_SNAPSHOTS = 20

export function createSnapshot(doc: Pick<CadDocument, 'entities' | 'name'>, label?: string): DrawingSnapshot {
  const ts = new Date().toISOString()
  const timeStr = new Date(ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
  return {
    id: nextId('snap'),
    label: label?.trim() || `${doc.name} @ ${timeStr}`,
    timestamp: ts,
    entityCount: doc.entities.length,
    entities: doc.entities.map((e) => ({
      ...e,
      points: e.points ? e.points.map((p) => ({ ...p })) : undefined,
      attribs: e.attribs ? { ...e.attribs } : undefined,
    })),
  }
}

export function pushSnapshotRing(list: DrawingSnapshot[], snap: DrawingSnapshot, max = MAX_SNAPSHOTS): DrawingSnapshot[] {
  const next = [...list, snap]
  return next.length > max ? next.slice(next.length - max) : next
}

function entityCenter(e: CadEntity): Vec2 {
  const b = entityBBox(e)
  return { x: (b.minX + b.maxX) / 2, y: (b.minY + b.maxY) / 2 }
}

function q(n: number | undefined, tol: number): number {
  if (n === undefined || !Number.isFinite(n)) return 0
  return Math.round(n / Math.max(1e-4, tol))
}

function geomSignature(e: CadEntity, tol: number): string {
  const pts = e.points ? e.points.map((p) => `${q(p.x, tol)},${q(p.y, tol)}`).join(';') : ''
  return [
    e.type,
    e.layerId,
    q(e.x, tol), q(e.y, tol),
    q(e.x2, tol), q(e.y2, tol),
    q(e.w, tol), q(e.h, tol),
    q(e.r, tol), q(e.rx, tol), q(e.ry, tol),
    q(e.startAngle, 0.02), q(e.endAngle, 0.02),
    q(e.rotation, 0.02), q(e.scale, 0.02),
    e.text ?? '',
    e.blockName ?? '',
    e.mirrored ? 'mirrored' : '',
    e.visibilityState ?? '',
    e.hatchPattern ?? '',
    pts,
  ].join('|')
}

function shapeSignatureNoPos(e: CadEntity, tol: number): string {
  if (e.type === 'line') {
    const dx = Math.abs((e.x2 ?? 0) - (e.x ?? 0))
    const dy = Math.abs((e.y2 ?? 0) - (e.y ?? 0))
    return `line|${e.layerId}|${q(Math.hypot(dx, dy), tol)}|${q(dx, tol)}|${q(dy, tol)}`
  }
  if (e.type === 'rect') return `rect|${e.layerId}|${q(e.w, tol)}|${q(e.h, tol)}|${e.hatchPattern ?? ''}`
  if (e.type === 'circle' || e.type === 'arc') return `${e.type}|${e.layerId}|${q(e.r, tol)}`
  if (e.type === 'text') return `text|${e.layerId}|${e.text ?? ''}`
  if (e.type === 'block') return `block|${e.layerId}|${e.blockName ?? ''}|${q(e.scale, 0.02)}`
  return `${e.type}|${e.layerId}|${q((entityBBox(e).maxX - entityBBox(e).minX), tol)}|${q((entityBBox(e).maxY - entityBBox(e).minY), tol)}`
}

function describeChange(before: CadEntity, after: CadEntity, tol: number): string {
  const c1 = entityCenter(before)
  const c2 = entityCenter(after)
  const dx = c2.x - c1.x
  const dy = c2.y - c1.y
  const notes: string[] = []
  if (Math.hypot(dx, dy) > tol) notes.push(`moved (${dx >= 0 ? '+' : ''}${dx.toFixed(2)}, ${dy >= 0 ? '+' : ''}${dy.toFixed(2)})`)
  if (before.layerId !== after.layerId) notes.push(`layer ${before.layerId}→${after.layerId}`)
  if (before.type === 'rect' && (Math.abs((before.w ?? 0) - (after.w ?? 0)) > tol || Math.abs((before.h ?? 0) - (after.h ?? 0)) > tol)) {
    notes.push(`size ${(before.w ?? 0).toFixed(1)}×${(before.h ?? 0).toFixed(1)}→${(after.w ?? 0).toFixed(1)}×${(after.h ?? 0).toFixed(1)}`)
  }
  if ((before.type === 'circle' || before.type === 'arc') && Math.abs((before.r ?? 0) - (after.r ?? 0)) > tol) {
    notes.push(`r ${(before.r ?? 0).toFixed(2)}→${(after.r ?? 0).toFixed(2)}`)
  }
  if (before.text !== after.text) notes.push(`"${before.text ?? ''}"→"${after.text ?? ''}"`)
  if (before.hatchPattern !== after.hatchPattern) notes.push(`hatch ${before.hatchPattern ?? 'none'}→${after.hatchPattern ?? 'none'}`)
  if (before.visibilityState !== after.visibilityState) notes.push(`state ${before.visibilityState ?? 'default'}→${after.visibilityState ?? 'default'}`)
  if (JSON.stringify(before.attribs ?? {}) !== JSON.stringify(after.attribs ?? {})) notes.push('attribs edited')
  if (before.color !== after.color) notes.push(`color ${before.color}→${after.color}`)
  return notes.length ? notes.join(', ') : 'modified'
}

function sameEntityExact(a: CadEntity, b: CadEntity, tol: number): boolean {
  return (
    geomSignature(a, tol) === geomSignature(b, tol) &&
    a.color === b.color &&
    JSON.stringify(a.attribs ?? {}) === JSON.stringify(b.attribs ?? {})
  )
}

export function computeDrawingDiff(
  baseEntities: CadEntity[],
  targetEntities: CadEntity[],
  opts?: { baseLabel?: string; targetLabel?: string; tol?: number; maxMoveRadius?: number },
): DrawingDiffReport {
  const tol = opts?.tol ?? 0.05
  const maxMove = opts?.maxMoveRadius ?? 12
  const baseLabel = opts?.baseLabel ?? 'Base'
  const targetLabel = opts?.targetLabel ?? 'Current'

  const added: DiffEntry[] = []
  const removed: DiffEntry[] = []
  const moved: DiffEntry[] = []
  let unchangedCount = 0

  const usedBase = new Set<number>()
  const usedTarget = new Set<number>()
  const targetById = new Map<string, number>()
  targetEntities.forEach((e, i) => targetById.set(e.id, i))

  // Phase 1: Match by exact entity ID
  baseEntities.forEach((b, bi) => {
    const ti = targetById.get(b.id)
    if (ti === undefined || usedTarget.has(ti)) return
    usedBase.add(bi)
    usedTarget.add(ti)
    const t = targetEntities[ti]
    if (sameEntityExact(b, t, tol)) {
      unchangedCount++
    } else {
      const fromCenter = entityCenter(b)
      const toCenter = entityCenter(t)
      moved.push({
        key: `m_${b.id}`,
        kind: 'moved',
        entityType: t.type,
        layerId: t.layerId,
        summary: describeChange(b, t, tol),
        before: b,
        after: t,
        deltaDist: Math.hypot(toCenter.x - fromCenter.x, toCenter.y - fromCenter.y),
        fromCenter,
        toCenter,
      })
    }
  })

  // Phase 2: Match cross-DXF entities with regenerated IDs by exact geometry signature
  const unmatchedTargetBySig = new Map<string, number[]>()
  targetEntities.forEach((t, ti) => {
    if (usedTarget.has(ti)) return
    const sig = geomSignature(t, tol)
    const bucket = unmatchedTargetBySig.get(sig)
    if (bucket) bucket.push(ti)
    else unmatchedTargetBySig.set(sig, [ti])
  })

  baseEntities.forEach((b, bi) => {
    if (usedBase.has(bi)) return
    const sig = geomSignature(b, tol)
    const bucket = unmatchedTargetBySig.get(sig)
    if (bucket && bucket.length) {
      const ti = bucket.shift()!
      usedBase.add(bi)
      usedTarget.add(ti)
      unchangedCount++
    }
  })

  // Phase 3: Match shifted same-shape entities across regenerated DXF files within maxMoveRadius
  baseEntities.forEach((b, bi) => {
    if (usedBase.has(bi)) return
    const sig = shapeSignatureNoPos(b, tol)
    const bc = entityCenter(b)
    let bestIdx = -1
    let bestDist = maxMove
    for (let ti = 0; ti < targetEntities.length; ti++) {
      if (usedTarget.has(ti)) continue
      const t = targetEntities[ti]
      if (shapeSignatureNoPos(t, tol) !== sig) continue
      const tc = entityCenter(t)
      const d = Math.hypot(tc.x - bc.x, tc.y - bc.y)
      if (d < bestDist) {
        bestDist = d
        bestIdx = ti
      }
    }
    if (bestIdx >= 0) {
      usedBase.add(bi)
      usedTarget.add(bestIdx)
      const t = targetEntities[bestIdx]
      moved.push({
        key: `mv_${b.id}_${t.id}`,
        kind: 'moved',
        entityType: t.type,
        layerId: t.layerId,
        summary: describeChange(b, t, tol),
        before: b,
        after: t,
        deltaDist: bestDist,
        fromCenter: bc,
        toCenter: entityCenter(t),
      })
    }
  })

  // Phase 4: Unmatched base = removed, unmatched target = added
  baseEntities.forEach((b, bi) => {
    if (usedBase.has(bi)) return
    removed.push({
      key: `r_${b.id}`,
      kind: 'removed',
      entityType: b.type,
      layerId: b.layerId,
      summary: `removed ${b.type}${b.text ? ` "${b.text}"` : b.blockName ? ` ${b.blockName}` : ''}`,
      before: b,
    })
  })
  targetEntities.forEach((t, ti) => {
    if (usedTarget.has(ti)) return
    added.push({
      key: `a_${t.id}`,
      kind: 'added',
      entityType: t.type,
      layerId: t.layerId,
      summary: `added ${t.type}${t.text ? ` "${t.text}"` : t.blockName ? ` ${t.blockName}` : ''}`,
      after: t,
    })
  })

  const summary = `DIFF (${baseLabel} → ${targetLabel}): +${added.length} added, −${removed.length} removed, ~${moved.length} moved/edited, ${unchangedCount} unchanged.`
  return { baseLabel, targetLabel, tol, added, removed, moved, unchangedCount, summary }
}
