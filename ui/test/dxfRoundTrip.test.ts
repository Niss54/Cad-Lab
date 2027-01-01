// npm test compares small R2000 files to their ezdxf-audited exports without
// requiring Python. Set EZDXF_PYTHON to also audit and rewrite each export
// before re-import (e.g. EZDXF_PYTHON=python3 npm test, ezdxf 1.4.5).
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'

const jiti = createRequire(import.meta.url)('jiti')(import.meta.url)
const { createDocument }: typeof import('../src/autocad/geometry.ts') = jiti('../src/autocad/geometry.ts')
const { exportDocToDxf, importDxfFull }: typeof import('../src/autocad/dxfIO.ts') = jiti('../src/autocad/dxfIO.ts')

function roundTrip(name: string, layer = '0') {
  const fixture = readFileSync(new URL(`./fixtures/dxf/${name}.dxf`, import.meta.url), 'utf8').replaceAll('\r\n', '\n')
  const doc = createDocument(name, false)
  doc.layers = doc.layers.filter(l => l.id === '0' || l.id === layer)
  const input = importDxfFull(fixture, doc.layers)
  assert.equal(input.units, 'mm')
  const exported = exportDocToDxf({ ...doc, ...input })
  const python = process.env.EZDXF_PYTHON
  const checked = python
    ? execFileSync(python, [fileURLToPath(new URL('./auditDxf.py', import.meta.url))], { input: exported, encoding: 'utf8' })
    : exported
  // A symmetric mistake in our writer and reader must not silently change the files.
  assert.equal(exported, fixture)
  const result = importDxfFull(checked, doc.layers)
  assert.equal(result.units, 'mm')
  return result
}

test('R2000 flange keeps the clockwise rim, bore and four holes on a 90 mm bolt circle', () => {
  const { entities } = roundTrip('flange')
  const [rim, ...holes] = entities
  assert.equal(rim.type, 'polyline')
  assert.equal(rim.closed, true)
  assert.deepEqual(rim.points?.map(p => [p.x, p.y]), [[60, 0], [0, -60], [-60, 0], [0, 60]])
  assert.ok(rim.bulges && rim.bulges.length === 4)
  for (const b of rim.bulges) assert.ok(Math.abs(b + Math.tan(Math.PI / 8)) < 1e-6)
  assert.ok(holes.every(e => e.type === 'circle'))
  assert.deepEqual(holes.map(e => [e.x, e.y, e.r]), [
    [0, 0, 16], [45, 0, 4.5], [0, 45, 4.5], [-45, 0, 4.5], [0, -45, 4.5],
  ])
})

test('R2000 floor hatch excludes the island', () => {
  const { entities } = roundTrip('room', 'hatch')
  assert.equal(entities.length, 1)
  const [floor] = entities
  assert.equal(floor.type, 'hatch')
  assert.equal(floor.hatchPattern, 'solid')
  assert.ok(floor.holes && floor.holes.length === 1)
  assert.deepEqual(floor.holes[0].map(p => [p.x, p.y]), [[2500, 2550], [3500, 2550], [3500, 1800], [2500, 1800]])
  assert.equal(floor.hatchArea, 6000 * 4800 - 1000 * 750)
})

test('R2000 door inserts share the swing geometry but keep their own attributes', () => {
  const { entities, customBlocks } = roundTrip('doors', 'doors')
  assert.deepEqual(Object.keys(customBlocks), ['DOOR_900'])
  assert.deepEqual(customBlocks.DOOR_900.shapes, [
    { kind: 'line', x1: 0, y1: 0, x2: 0, y2: 900 },
    { kind: 'arc', cx: 0, cy: 0, r: 900, startDeg: 0, endDeg: 90 },
  ])
  assert.deepEqual(entities.map(e => [e.type, e.blockName, e.x, e.y, e.rotation, e.attribs]), [
    ['block', 'DOOR_900', 1200, 0, 0, { MARK: 'D-01', ROOM: '101' }],
    ['block', 'DOOR_900', 6000, 3200, Math.PI / 2, { MARK: 'D-02', ROOM: '102' }],
  ])
})

test('HATCH seed points after group 98 do not extend the final boundary loop', () => {
  const fixture = readFileSync(new URL('./fixtures/dxf/room.dxf', import.meta.url), 'utf8').replaceAll('\r\n', '\n')
  const marker = '98\n0\n0\nENDSEC'
  assert.ok(fixture.includes(marker))
  const withSeeds = fixture.replace(marker, '98\n2\n10\n100\n20\n100\n10\n500\n20\n500\n0\nENDSEC')
  const doc = createDocument('Seed points', false)
  const { entities: [floor] } = importDxfFull(withSeeds, doc.layers)
  assert.equal(floor.type, 'hatch')
  assert.deepEqual(floor.holes?.map(loop => loop.map(p => [p.x, p.y])), [
    [[2500, 2550], [3500, 2550], [3500, 1800], [2500, 1800]],
  ])
  assert.equal(floor.hatchArea, 6000 * 4800 - 1000 * 750)
})

function importTextEntity(kind: 'TEXT' | 'MTEXT', groups: string[]): string | undefined {
  const doc = createDocument('Text fixture', false)
  const content = [
    '0', 'SECTION', '2', 'ENTITIES',
    '0', kind, '8', '0', '10', '1', '20', '2', '40', '1',
    ...groups, '0', 'ENDSEC', '0', 'EOF',
  ].join('\n') + '\n'
  const { entities } = importDxfFull(content, doc.layers)
  assert.equal(entities.length, 1)
  assert.equal(entities[0].type, 'text')
  return entities[0].text
}

test('MTEXT removes formatting controls, flattens paragraphs and retains escaped literals', () => {
  const formatted = String.raw`First\P\fArial|b0|i0;Second {\H2x;tall} \\ \{literal\}`
  assert.equal(importTextEntity('MTEXT', ['1', formatted]), 'First Second tall \\ {literal}')
})

test('MTEXT joins all group 3 chunks and final group 1 without losing spaces', () => {
  assert.equal(importTextEntity('MTEXT', ['3', 'first ', '3', 'second', '1', ' third']), 'first second third')
})

test('ordinary TEXT does not interpret MTEXT formatting sequences', () => {
  const plain = String.raw`Plain \P {\H2x;literal} \\ \{braces\}`
  assert.equal(importTextEntity('TEXT', ['1', plain]), plain)
})
