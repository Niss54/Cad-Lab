import assert from 'node:assert/strict'
import { describe, it } from 'node:test'
import { parseCoordInput } from '../src/autocad/commands.ts'
import type { Vec2 } from '../src/autocad/types.ts'

function assertPointClose(actual: Vec2 | null, expected: Vec2) {
  assert.ok(actual)
  assert.ok(Math.abs(actual.x - expected.x) < 1e-9, `expected x ≈ ${expected.x}, got ${actual.x}`)
  assert.ok(Math.abs(actual.y - expected.y) < 1e-9, `expected y ≈ ${expected.y}, got ${actual.y}`)
}

describe('parseCoordInput', () => {
  const lastPoint = { x: 10, y: -4 }

  it('accepts whitespace around the input and on either side of the comma', () => {
    assert.deepEqual(parseCoordInput('  12 \t,  3\n', null), { x: 12, y: 3 })
  })

  it('parses negative decimal coordinates independently of the last point', () => {
    assert.deepEqual(parseCoordInput('-2.5,-0.75', lastPoint), { x: -2.5, y: -0.75 })
  })

  it('adds signed Cartesian offsets to the last point with @', () => {
    assert.deepEqual(parseCoordInput('@-2.5, 1.25', lastPoint), { x: 7.5, y: -2.75 })
  })

  it('measures polar coordinates from the origin without @', () => {
    assertPointClose(parseCoordInput('10<30', lastPoint), { x: 5 * Math.sqrt(3), y: 5 })
  })

  it('measures polar offsets from the last point with @', () => {
    assertPointClose(parseCoordInput(' @2.5<-60 ', lastPoint), { x: 11.25, y: -4 - 1.25 * Math.sqrt(3) })
  })

  it('uses the origin for relative inputs when the last point is null', () => {
    assert.deepEqual(parseCoordInput('@-3,4', null), { x: -3, y: 4 })
    assertPointClose(parseCoordInput('@4<90', null), { x: 0, y: 4 })
  })

  it('returns null for empty, incomplete or malformed input', () => {
    const invalid = ['', '   ', 'abc', '1,', ',2', '1,2,3', '1.2.3,4', '@<45', '5<', '5<30deg', '@@1,2']
    for (const raw of invalid) {
      assert.equal(parseCoordInput(raw, lastPoint), null, JSON.stringify(raw))
    }
  })
})
