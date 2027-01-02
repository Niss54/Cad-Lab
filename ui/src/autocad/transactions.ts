// Atomic property/entity delta transaction stack (inspired by QCAD RTransaction)

import type { CadDocument, CadEntity, CadLayer, CadTransaction, DimStyleDelta, DimensionStyle, EntityDelta, LayerDelta, TransactionKind } from './types'

export const MAX_TX_DEPTH = 500

let txSeq = 1

function entitySignature(e: CadEntity): string {
  return JSON.stringify(e)
}

function cloneEntity(e: CadEntity): CadEntity {
  return e.points ? { ...e, points: e.points.map((p) => ({ x: p.x, y: p.y })) } : { ...e }
}

export function diffEntities(before: CadEntity[], after: CadEntity[]): {
  deltas: EntityDelta[]
  addedCount: number
  modifiedCount: number
  deletedCount: number
} {
  const prevMap = new Map<string, CadEntity>()
  for (const e of before) prevMap.set(e.id, e)
  const nextMap = new Map<string, CadEntity>()
  for (const e of after) nextMap.set(e.id, e)

  const deltas: EntityDelta[] = []
  let addedCount = 0
  let modifiedCount = 0
  let deletedCount = 0

  for (const e of after) {
    const prev = prevMap.get(e.id)
    if (!prev) {
      deltas.push({ id: e.id, before: null, after: cloneEntity(e) })
      addedCount++
    } else if (prev !== e && entitySignature(prev) !== entitySignature(e)) {
      deltas.push({ id: e.id, before: cloneEntity(prev), after: cloneEntity(e) })
      modifiedCount++
    }
  }
  for (const prev of before) {
    if (!nextMap.has(prev.id)) {
      deltas.push({ id: prev.id, before: cloneEntity(prev), after: null })
      deletedCount++
    }
  }
  return { deltas, addedCount, modifiedCount, deletedCount }
}

export function diffLayers(before: CadLayer[], after: CadLayer[]): LayerDelta[] {
  const prevMap = new Map(before.map((l) => [l.id, l]))
  const nextMap = new Map(after.map((l) => [l.id, l]))
  const deltas: LayerDelta[] = []
  for (const l of after) {
    const prev = prevMap.get(l.id)
    if (!prev) deltas.push({ id: l.id, before: null, after: { ...l } })
    else if (prev !== l && JSON.stringify(prev) !== JSON.stringify(l)) {
      deltas.push({ id: l.id, before: { ...prev }, after: { ...l } })
    }
  }
  for (const prev of before) {
    if (!nextMap.has(prev.id)) deltas.push({ id: prev.id, before: { ...prev }, after: null })
  }
  return deltas
}

export function diffDimStyles(before: DimensionStyle[], after: DimensionStyle[]): DimStyleDelta[] {
  const prevMap = new Map(before.map((s) => [s.id, s]))
  const nextMap = new Map(after.map((s) => [s.id, s]))
  const deltas: DimStyleDelta[] = []
  for (const s of after) {
    const prev = prevMap.get(s.id)
    if (!prev) deltas.push({ id: s.id, before: null, after: { ...s } })
    else if (prev !== s && JSON.stringify(prev) !== JSON.stringify(s)) {
      deltas.push({ id: s.id, before: { ...prev }, after: { ...s } })
    }
  }
  for (const prev of before) {
    if (!nextMap.has(prev.id)) deltas.push({ id: prev.id, before: { ...prev }, after: null })
  }
  return deltas
}

export function createTransaction(
  label: string,
  kind: TransactionKind,
  entityDiff: ReturnType<typeof diffEntities>,
  layerDeltas: LayerDelta[] = [],
  dimStyleDeltas: DimStyleDelta[] = [],
): CadTransaction | null {
  if (!entityDiff.deltas.length && !layerDeltas.length && !dimStyleDeltas.length) return null
  return {
    id: txSeq++,
    kind,
    label,
    timestamp: new Date().toISOString(),
    entityDeltas: entityDiff.deltas,
    layerDeltas,
    dimStyleDeltas,
    addedCount: entityDiff.addedCount,
    modifiedCount: entityDiff.modifiedCount,
    deletedCount: entityDiff.deletedCount,
  }
}

export function applyEntityDeltas(entities: CadEntity[], deltas: EntityDelta[], direction: 'undo' | 'redo'): CadEntity[] {
  if (!deltas.length) return entities
  const removeIds = new Set<string>()
  const replaceMap = new Map<string, CadEntity>()
  const additions: CadEntity[] = []
  const existingIds = new Set(entities.map((e) => e.id))

  for (const d of deltas) {
    const target = direction === 'undo' ? d.before : d.after
    if (target === null) {
      removeIds.add(d.id)
    } else if (existingIds.has(d.id)) {
      replaceMap.set(d.id, cloneEntity(target))
    } else {
      additions.push(cloneEntity(target))
    }
  }

  const out: CadEntity[] = []
  for (const e of entities) {
    if (removeIds.has(e.id)) continue
    out.push(replaceMap.get(e.id) ?? e)
  }
  for (const a of additions) out.push(a)
  return out
}

function applyLayerDeltas(layers: CadLayer[], deltas: LayerDelta[], direction: 'undo' | 'redo'): CadLayer[] {
  if (!deltas.length) return layers
  const removeIds = new Set<string>()
  const replaceMap = new Map<string, CadLayer>()
  const additions: CadLayer[] = []
  const existingIds = new Set(layers.map((l) => l.id))
  for (const d of deltas) {
    const target = direction === 'undo' ? d.before : d.after
    if (!target) removeIds.add(d.id)
    else if (existingIds.has(d.id)) replaceMap.set(d.id, { ...target })
    else additions.push({ ...target })
  }
  const out = layers.filter((l) => !removeIds.has(l.id)).map((l) => replaceMap.get(l.id) ?? l)
  return [...out, ...additions]
}

function applyDimStyleDeltas(styles: DimensionStyle[], deltas: DimStyleDelta[], direction: 'undo' | 'redo'): DimensionStyle[] {
  if (!deltas.length) return styles
  const removeIds = new Set<string>()
  const replaceMap = new Map<string, DimensionStyle>()
  const additions: DimensionStyle[] = []
  const existingIds = new Set(styles.map((s) => s.id))
  for (const d of deltas) {
    const target = direction === 'undo' ? d.before : d.after
    if (!target) removeIds.add(d.id)
    else if (existingIds.has(d.id)) replaceMap.set(d.id, { ...target })
    else additions.push({ ...target })
  }
  const out = styles.filter((s) => !removeIds.has(s.id)).map((s) => replaceMap.get(s.id) ?? s)
  return [...out, ...additions]
}

export function commitEntityTransaction(
  doc: CadDocument,
  nextEntities: CadEntity[],
  label: string,
  kind: TransactionKind = 'geometry',
): { doc: CadDocument; tx: CadTransaction | null } {
  const diff = diffEntities(doc.entities, nextEntities)
  const tx = createTransaction(label, kind, diff)
  if (!tx) return { doc, tx: null }
  const past = [...(doc.txPast ?? []), tx].slice(-MAX_TX_DEPTH)
  return {
    tx,
    doc: { ...doc, dirty: true, entities: nextEntities, txPast: past, txFuture: [], historyPast: [], historyFuture: [] },
  }
}

export function commitLayerTransaction(
  doc: CadDocument,
  nextLayers: CadLayer[],
  label: string,
  nextActiveLayerId?: string,
): { doc: CadDocument; tx: CadTransaction | null } {
  const layerDeltas = diffLayers(doc.layers, nextLayers)
  const removedLayerIds = new Set(layerDeltas.filter(d => d.after === null).map(d => d.id))
  let nextEntities = doc.entities
  if (removedLayerIds.size && doc.entities.some(e => removedLayerIds.has(e.layerId))) {
    // Never leave an entity pointing at a deleted layer. Record moves in the
    // same transaction so undo restores the layer and its original contents.
    if (!nextLayers.some(l => l.id === '0')) return { doc, tx: null }
    nextEntities = doc.entities.map(e => removedLayerIds.has(e.layerId) ? { ...e, layerId: '0' } : e)
  }
  const entityDiff = nextEntities === doc.entities
    ? { deltas: [], addedCount: 0, modifiedCount: 0, deletedCount: 0 }
    : diffEntities(doc.entities, nextEntities)
  const tx = createTransaction(label, 'layer', entityDiff, layerDeltas)
  if (!tx) {
    return { doc: nextActiveLayerId ? { ...doc, activeLayerId: nextActiveLayerId } : doc, tx: null }
  }
  const past = [...(doc.txPast ?? []), tx].slice(-MAX_TX_DEPTH)
  return {
    tx,
    doc: {
      ...doc,
      dirty: true,
      entities: nextEntities,
      layers: nextLayers,
      activeLayerId: nextActiveLayerId ?? doc.activeLayerId,
      txPast: past,
      txFuture: [],
      historyPast: [],
      historyFuture: [],
    },
  }
}

export function commitDimStyleTransaction(
  doc: CadDocument,
  nextStyles: DimensionStyle[],
  label: string,
  nextActiveId?: string,
): { doc: CadDocument; tx: CadTransaction | null } {
  const dimStyleDeltas = diffDimStyles(doc.dimStyles, nextStyles)
  const tx = createTransaction(label, 'dimstyle', { deltas: [], addedCount: 0, modifiedCount: 0, deletedCount: 0 }, [], dimStyleDeltas)
  if (!tx) {
    return { doc: nextActiveId ? { ...doc, activeDimStyleId: nextActiveId } : doc, tx: null }
  }
  const past = [...(doc.txPast ?? []), tx].slice(-MAX_TX_DEPTH)
  return {
    tx,
    doc: {
      ...doc,
      dirty: true,
      dimStyles: nextStyles,
      activeDimStyleId: nextActiveId ?? doc.activeDimStyleId,
      txPast: past,
      txFuture: [],
      historyPast: [],
      historyFuture: [],
    },
  }
}

export function undoTransaction(doc: CadDocument): { doc: CadDocument; tx: CadTransaction | null; summary: string } {
  const past = doc.txPast ?? []
  if (past.length === 0) {
    // Fallback for any legacy snapshot entries
    if (doc.historyPast.length > 0) {
      const prev = doc.historyPast[doc.historyPast.length - 1]
      return {
        tx: null,
        summary: 'UNDO (legacy snapshot)',
        doc: {
          ...doc,
          entities: prev,
          dirty: true,
          historyPast: doc.historyPast.slice(0, -1),
          historyFuture: [doc.entities, ...doc.historyFuture.slice(0, 49)],
        },
      }
    }
    return { doc, tx: null, summary: 'Nothing to undo.' }
  }
  const tx = past[past.length - 1]
  const nextEntities = applyEntityDeltas(doc.entities, tx.entityDeltas, 'undo')
  const nextLayers = applyLayerDeltas(doc.layers, tx.layerDeltas, 'undo')
  const nextStyles = applyDimStyleDeltas(doc.dimStyles, tx.dimStyleDeltas, 'undo')
  const activeLayerId = nextLayers.some((l) => l.id === doc.activeLayerId) ? doc.activeLayerId : nextLayers[0]?.id ?? '0'
  const activeDimStyleId = nextStyles.some((s) => s.id === doc.activeDimStyleId) ? doc.activeDimStyleId : nextStyles[0]?.id ?? 'standard'
  const entityDelta = nextEntities.length - doc.entities.length
  return {
    tx,
    summary: `UNDO "${tx.label}" (entities ${entityDelta >= 0 ? `+${entityDelta}` : entityDelta}, remaining ${past.length - 1})`,
    doc: {
      ...doc,
      dirty: true,
      entities: nextEntities,
      layers: nextLayers,
      dimStyles: nextStyles,
      activeLayerId,
      activeDimStyleId,
      txPast: past.slice(0, -1),
      txFuture: [tx, ...(doc.txFuture ?? []).slice(0, MAX_TX_DEPTH - 1)],
    },
  }
}

export function redoTransaction(doc: CadDocument): { doc: CadDocument; tx: CadTransaction | null; summary: string } {
  const future = doc.txFuture ?? []
  if (future.length === 0) {
    if (doc.historyFuture.length > 0) {
      const next = doc.historyFuture[0]
      return {
        tx: null,
        summary: 'REDO (legacy snapshot)',
        doc: {
          ...doc,
          entities: next,
          dirty: true,
          historyPast: [...doc.historyPast.slice(-49), doc.entities],
          historyFuture: doc.historyFuture.slice(1),
        },
      }
    }
    return { doc, tx: null, summary: 'Nothing to redo.' }
  }
  const tx = future[0]
  const nextEntities = applyEntityDeltas(doc.entities, tx.entityDeltas, 'redo')
  const nextLayers = applyLayerDeltas(doc.layers, tx.layerDeltas, 'redo')
  const nextStyles = applyDimStyleDeltas(doc.dimStyles, tx.dimStyleDeltas, 'redo')
  const entityDelta = nextEntities.length - doc.entities.length
  return {
    tx,
    summary: `REDO "${tx.label}" (entities ${entityDelta >= 0 ? `+${entityDelta}` : entityDelta})`,
    doc: {
      ...doc,
      dirty: true,
      entities: nextEntities,
      layers: nextLayers,
      dimStyles: nextStyles,
      txPast: [...(doc.txPast ?? []), tx].slice(-MAX_TX_DEPTH),
      txFuture: future.slice(1),
    },
  }
}

export function formatTxBadge(tx: CadTransaction): string {
  const parts: string[] = []
  if (tx.addedCount) parts.push(`+${tx.addedCount}`)
  if (tx.modifiedCount) parts.push(`~${tx.modifiedCount}`)
  if (tx.deletedCount) parts.push(`-${tx.deletedCount}`)
  if (tx.layerDeltas.length) parts.push(`L:${tx.layerDeltas.length}`)
  if (tx.dimStyleDeltas.length) parts.push(`D:${tx.dimStyleDeltas.length}`)
  return parts.join(' ') || tx.kind
}
