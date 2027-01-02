import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  commitDimStyleTransaction,
  commitEntityTransaction,
  commitLayerTransaction,
  createTransaction,
  diffDimStyles,
  diffEntities,
  diffLayers,
  formatTxBadge,
  MAX_TX_DEPTH,
  redoTransaction,
  undoTransaction,
} from '../src/autocad/transactions.ts'
import type { CadDocument, CadEntity, CadLayer, CadTransaction, DimensionStyle } from '../src/autocad/types.ts'

const line = (id: string, x2: number): CadEntity => ({
  id, type: 'line', layerId: '0', x: 0, y: 0, x2, y2: 0,
  color: 'ByLayer', linetype: 'ByLayer', lineweight: 0,
  transparency: 0, material: 'ByLayer', thickness: 0,
})
const layer = (id: string): CadLayer => ({
  id, name: id, color: '#ffffff', visible: true, frozen: false, locked: false,
  linetype: 'Continuous', lineweight: 0.25,
})
const style = (id: string): DimensionStyle => ({
  id, name: id, textHeight: 1, arrowSize: 0.5, precision: 2,
  color: '#ffffff', unitSuffix: '', extOffset: 0.25,
})

function document(): CadDocument {
  return {
    id: 'tx-test', name: 'Transactions', dirty: false, units: 'm',
    entities: [line('a', 1), line('b', 2)],
    layers: [layer('0'), layer('detail')], activeLayerId: '0',
    dimStyles: [style('standard'), style('detail')], activeDimStyleId: 'standard',
    visualStyle: '2D Wireframe', layout: 'Model', activeSheetId: 'A01',
    xrefs: [], historyPast: [], historyFuture: [], txPast: [], txFuture: [],
  }
}

const state = (doc: CadDocument) => ({
  entities: doc.entities, layers: doc.layers, dimStyles: doc.dimStyles,
  activeLayerId: doc.activeLayerId, activeDimStyleId: doc.activeDimStyleId,
})
const labels = (stack: CadTransaction[] | undefined) => (stack ?? []).map(tx => tx.label)

test('deleting a non-empty layer moves its entities to layer 0 in one undoable transaction', () => {
  const initial = document()
  initial.entities = [line('a', 1), { ...line('b', 2), layerId: 'detail' }]
  const removed = commitLayerTransaction(initial, initial.layers.filter(l => l.id !== 'detail'), 'Layer -detail', '0')
  assert.equal(removed.doc.layers.some(l => l.id === 'detail'), false)
  assert.deepEqual(removed.doc.entities, [initial.entities[0], { ...initial.entities[1], layerId: '0' }])
  assert.equal(initial.entities[1].layerId, 'detail')
  assert.equal(removed.doc.txPast?.length, 1)
  assert.equal(removed.tx?.entityDeltas.length, 1)
  assert.equal(removed.tx?.layerDeltas.length, 1)
  assert.equal(removed.tx?.modifiedCount, 1)
  const undone = undoTransaction(removed.doc)
  assert.deepEqual(state(undone.doc), state(initial))
  const redone = redoTransaction(undone.doc)
  assert.deepEqual(state(redone.doc), state(removed.doc))
})

test('removing an empty layer leaves entities and their identity unchanged', () => {
  const initial = document()
  const removed = commitLayerTransaction(initial, initial.layers.filter(l => l.id !== 'detail'), 'Layer -detail', '0')
  assert.deepEqual(removed.doc.layers, [initial.layers[0]])
  assert.equal(removed.doc.entities, initial.entities)
  assert.deepEqual(removed.tx?.entityDeltas, [])
})

test('removing a used layer without a layer 0 destination leaves the document intact', () => {
  const initial = document()
  initial.entities = [{ ...line('b', 2), layerId: 'detail' }]
  const removed = commitLayerTransaction(initial, [], 'Remove all layers')
  assert.equal(removed.tx, null)
  assert.equal(removed.doc, initial)
})

test('interleaved edits unwind in LIFO order and replay in FIFO order without losing any state', () => {
  const initial = document()
  const entities = [line('a', 4), line('b', 2), line('c', 3)]
  const layers = [layer('0'), { ...layer('detail'), visible: false }]
  const styles = [style('standard'), { ...style('detail'), precision: 4 }]
  const finalEntities = [{ ...line('a', 4), color: '#123456' }, line('b', 2)]
  const first = commitEntityTransaction(initial, entities, 'Draw and stretch')
  const second = commitLayerTransaction(first.doc, layers, 'Hide detail')
  const third = commitDimStyleTransaction(second.doc, styles, 'Set precision')
  const fourth = commitEntityTransaction(third.doc, finalEntities, 'Recolor and erase', 'batch')
  const edits = [first, second, third, fourth]
  const expected = [
    state(initial),
    { ...state(initial), entities },
    { ...state(initial), entities, layers },
    { ...state(initial), entities, layers, dimStyles: styles },
    { ...state(initial), entities: finalEntities, layers, dimStyles: styles },
  ]
  const names = ['Draw and stretch', 'Hide detail', 'Set precision', 'Recolor and erase']
  const badges = ['+1 ~1', 'L:1', 'D:1', '~1 -1']
  for (let i = 0; i < edits.length; i++) {
    const { doc, tx } = edits[i]
    assert.ok(tx)
    assert.equal(tx.label, names[i])
    assert.equal(formatTxBadge(tx), badges[i])
    assert.deepEqual(state(doc), expected[i + 1])
    assert.deepEqual(labels(doc.txPast), names.slice(0, i + 1))
    assert.deepEqual(doc.txFuture, [])
  }

  let doc = fourth.doc
  for (let i = edits.length - 1; i >= 0; i--) {
    const undo = undoTransaction(doc)
    assert.equal(undo.tx, edits[i].tx)
    doc = undo.doc
    assert.deepEqual(state(doc), expected[i])
    assert.deepEqual(labels(doc.txPast), names.slice(0, i))
    assert.deepEqual(labels(doc.txFuture), names.slice(i))
  }
  for (let i = 0; i < edits.length; i++) {
    const redo = redoTransaction(doc)
    assert.equal(redo.tx, edits[i].tx)
    doc = redo.doc
    assert.deepEqual(state(doc), expected[i + 1])
    assert.deepEqual(labels(doc.txPast), names.slice(0, i + 1))
    assert.deepEqual(labels(doc.txFuture), names.slice(i + 1))
  }
  assert.deepEqual(state(initial), state(document()))
})

test('one mixed transaction atomically reverses and reapplies entity, layer and dimension-style deltas', () => {
  const before = document()
  const after: CadDocument = {
    ...before,
    entities: [line('a', 5), line('c', 3)],
    layers: [{ ...layer('0'), color: '#123456' }, layer('new')],
    dimStyles: [{ ...style('standard'), precision: 5 }, style('new')],
  }
  const tx = createTransaction('Mixed edit', 'batch',
    diffEntities(before.entities, after.entities),
    diffLayers(before.layers, after.layers),
    diffDimStyles(before.dimStyles, after.dimStyles),
  )
  assert.ok(tx)
  assert.deepEqual(
    [tx.addedCount, tx.modifiedCount, tx.deletedCount, tx.layerDeltas.length, tx.dimStyleDeltas.length],
    [1, 1, 1, 3, 3],
  )
  assert.equal(formatTxBadge(tx), '+1 ~1 -1 L:3 D:3')
  const committed = { ...after, txPast: [tx], txFuture: [] }
  const undone = undoTransaction(committed)
  assert.equal(undone.tx, tx)
  assert.deepEqual(state(undone.doc), state(before))
  assert.deepEqual(undone.doc.txPast, [])
  assert.deepEqual(undone.doc.txFuture, [tx])
  const redone = redoTransaction(undone.doc)
  assert.equal(redone.tx, tx)
  assert.deepEqual(state(redone.doc), state(after))
  assert.deepEqual(redone.doc.txPast, [tx])
  assert.deepEqual(redone.doc.txFuture, [])
})

test('empty stacks are identity no-ops and a new edit discards only the abandoned redo branch', () => {
  const initial = document()
  assert.deepEqual(undoTransaction(initial), { doc: initial, tx: null, summary: 'Nothing to undo.' })
  assert.deepEqual(redoTransaction(initial), { doc: initial, tx: null, summary: 'Nothing to redo.' })
  assert.equal(undoTransaction(initial).doc, initial)
  assert.equal(redoTransaction(initial).doc, initial)
  assert.equal(initial.dirty, false)

  const first = commitEntityTransaction(initial, [line('a', 4), line('b', 2)], 'First')
  const second = commitLayerTransaction(first.doc, [layer('0'), { ...layer('detail'), locked: true }], 'Second')
  const undo = undoTransaction(second.doc)
  assert.deepEqual(labels(undo.doc.txPast), ['First'])
  assert.deepEqual(labels(undo.doc.txFuture), ['Second'])

  // Equal values with new array/object references do not create a transaction or erase redo.
  const noop = commitEntityTransaction(undo.doc, undo.doc.entities.map(entity => ({ ...entity })), 'No change')
  assert.equal(noop.doc, undo.doc)
  assert.equal(noop.tx, null)
  assert.deepEqual(labels(noop.doc.txFuture), ['Second'])

  const branch = commitDimStyleTransaction(noop.doc, [style('standard'), { ...style('detail'), precision: 6 }], 'Branch')
  assert.deepEqual(labels(branch.doc.txPast), ['First', 'Branch'])
  assert.deepEqual(branch.doc.txFuture, [])
  assert.equal(redoTransaction(branch.doc).doc, branch.doc)
  assert.deepEqual(state(undoTransaction(branch.doc).doc), state(first.doc))
})

test('MAX_TX_DEPTH evicts the oldest transactions and preserves the full retained replay order', () => {
  const initial = document()
  let doc = initial
  const committed: CadTransaction[] = []
  const count = MAX_TX_DEPTH + 3
  for (let i = 1; i <= count; i++) {
    const next = commitEntityTransaction(doc, [line('a', i + 1), line('b', 2)], 'Edit ' + i)
    assert.ok(next.tx)
    committed.push(next.tx)
    doc = next.doc
  }
  const retained = committed.slice(3)
  assert.deepEqual(doc.txPast, retained)
  assert.deepEqual(doc.txFuture, [])
  for (let i = retained.length - 1; i >= 0; i--) {
    const result = undoTransaction(doc)
    assert.equal(result.tx, retained[i])
    doc = result.doc
    assert.equal(doc.entities[0].x2, i + 4)
    assert.equal(doc.txPast?.length, i)
  }
  assert.deepEqual(doc.txFuture, retained)
  assert.equal(doc.entities[0].x2, 4, 'evicted edits must not be undone')
  assert.equal(undoTransaction(doc).doc, doc)
  for (let i = 0; i < retained.length; i++) {
    const result = redoTransaction(doc)
    assert.equal(result.tx, retained[i])
    doc = result.doc
    assert.equal(doc.entities[0].x2, i + 5)
    assert.equal(doc.txFuture?.length, retained.length - i - 1)
  }
  assert.deepEqual(doc.txPast, retained)
  assert.deepEqual(doc.entities, [line('a', count + 1), line('b', 2)])
  assert.equal(redoTransaction(doc).doc, doc)
})

test('formatTxBadge omits zero counts, keeps entity and metadata order, and falls back to the kind', () => {
  const empty: CadTransaction = {
    id: 0, kind: 'setting', label: 'Fixture', timestamp: '2000-01-01T00:00:00.000Z',
    entityDeltas: [], layerDeltas: [], dimStyleDeltas: [],
    addedCount: 0, modifiedCount: 0, deletedCount: 0,
  }
  assert.equal(formatTxBadge(empty), 'setting')
  assert.equal(formatTxBadge({ ...empty, addedCount: 2, deletedCount: 3 }), '+2 -3')
  assert.equal(formatTxBadge({ ...empty, modifiedCount: 4 }), '~4')
  assert.equal(formatTxBadge({ ...empty, deletedCount: 1 }), '-1')
})
