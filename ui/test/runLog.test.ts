// the run log's sentences, built from the real recorded run in fixtures/demo_run.jsonl
// run: npm test (node's own test runner; node strips the TypeScript types itself)
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { buildLog, duration } from '../src/runLog.ts'

const events = readFileSync(new URL('../../fixtures/demo_run.jsonl', import.meta.url), 'utf-8')
  .split('\n')
  .filter((l) => l.trim())
  .map((l) => JSON.parse(l))
  .filter((e) => e.type !== 'telemetry')
const count = (type: string) => events.filter((e) => e.type === type).length
const lines = buildLog(events)

test('every line is a plain sentence with no missing values', () => {
  assert.ok(lines.length > 0)
  for (const l of lines) {
    assert.doesNotMatch(l.text, /undefined|NaN|null|\[object/, l.text)
    assert.match(l.text, /[.…]$/, l.text)
  }
})

test('the request line reads the sheet', () => {
  const sheet = events.find((e) => e.type === 'spec_ready').sheet
  const first = lines[0].text
  assert.match(first, /^Read your request: /)
  if (sheet.orientation.tilt_deg !== null) assert.ok(first.includes(`${sheet.orientation.tilt_deg}° tilt`), first)
  assert.ok(first.includes(`${sheet.bed_mm[0]} × ${sheet.bed_mm[1]} mm bed`), first)
})

test('one line per designer started, per pass and per death', () => {
  assert.equal(lines.filter((l) => / started/.test(l.text)).length, count('designer_started'))
  assert.equal(lines.filter((l) => l.kind === 'pass' && /passed all checks/.test(l.text)).length, count('candidate_passed'))
  assert.equal(lines.filter((l) => / stopped: /.test(l.text)).length, count('designer_dead'))
})

test('a sweep is one line that updates, not one line per progress event', () => {
  const sweeps = lines.filter((l) => /size variations/.test(l.text)).length
  assert.ok(sweeps > 0 && sweeps < count('sweep_progress'), `${sweeps} lines for ${count('sweep_progress')} events`)
})

test('every fix a designer tried has a line with its outcome', () => {
  const tries = events.filter((e) => e.type === 'iteration_done').reduce((n, e) => n + (e.tries?.length || 1), 0)
  const fixLines = lines.filter((l) => / tried '| finished iteration /.test(l.text))
  assert.equal(fixLines.length, tries)
  assert.ok(fixLines.some((l) => /→ kept/.test(l.text)))
})

test('the last line says how many passed and how long it took', () => {
  const done = events.find((e) => e.type === 'run_done')
  const last = lines[lines.length - 1].text
  assert.equal(last, `Done: ${done.winners.length} of ${count('designer_started')} designs passed in ${duration(done.t)}.`)
})

test('durations read like a person says them', () => {
  assert.equal(duration(48.2), '48 s')
  assert.equal(duration(192), '3 min 12 s')
})
