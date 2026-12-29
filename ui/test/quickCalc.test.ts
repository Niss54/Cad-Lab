import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { test } from 'node:test'

const jiti = createRequire(import.meta.url)('jiti')(import.meta.url)
const { convertFeet, safeCalc, squareRoot } = jiti('../src/autocad/quickCalcLogic.ts')

test('QuickCalc respects precedence, nested parentheses and keypad operators', () => {
  assert.equal(safeCalc('2 + 3 × 4'), 14)
  assert.equal(safeCalc('((2 + 3) × 4 − 2) ÷ 3'), 6)
  assert.equal(safeCalc('-1.5 * 2'), -3)
  assert.equal(safeCalc('1 / 3'), 0.333333)
})

test('QuickCalc applies square root to the complete expression', () => {
  assert.equal(squareRoot('9 + 16'), 5)
  assert.equal(squareRoot('2'), 1.414214)
  assert.equal(squareRoot('0'), 0)
})

test('QuickCalc returns NaN for invalid operations', () => {
  assert.ok(Number.isNaN(safeCalc('4 / (2 - 2)')))
  assert.ok(Number.isNaN(squareRoot('1 - 2')))
  assert.ok(Number.isNaN(squareRoot('1 ÷ 0')))
})

test('QuickCalc converts fractional feet and resets an empty input to zero', () => {
  assert.deepEqual(convertFeet('0.5'), { meters: 0.1524, millimeters: 152.4, inches: 6 })
  assert.deepEqual(convertFeet(''), { meters: 0, millimeters: 0, inches: 0 })
})
