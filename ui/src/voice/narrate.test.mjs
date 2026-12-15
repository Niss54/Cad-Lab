// node --test src/voice/narrate.test.mjs (Node strips narrate.ts's types itself; no test framework needed)
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { Narrator, PRIORITY, SpeechQueue, narrateRun, reviewSentences, sayDuration } from './narrate.ts'

const read = (path) =>
  readFileSync(new URL(path, import.meta.url), 'utf8')
    .split('\n')
    .filter((line) => line.trim())
    .map((line) => JSON.parse(line))

// the recorded replay run, run_6d631895 on the GX10 (its iteration_done events carry tries)
const DEMO = read('../../../fixtures/demo_run.jsonl')
const REVIEW = JSON.parse(readFileSync(new URL('./testdata/review_failed_collision.json', import.meta.url), 'utf8'))
const NAMES = { zenscreen: 'ZenScreen MB169CK', gx10: 'Ascent GX10' }
const name = (id) => NAMES[id] ?? id

test('a telemetry tick between two designers starting does not cut the count short', () => {
  // the order of run_185f6729 on the GX10: three designers, a telemetry tick, the fourth
  const sheet = { part_type: 'stand', device_id: 'zenscreen' }
  const events = [
    { type: 'spec_ready', run_id: 'r', t: 8.798, sheet },
    { type: 'designer_started', run_id: 'r', t: 8.799, designer_id: 0 },
    { type: 'designer_started', run_id: 'r', t: 8.813, designer_id: 1 },
    { type: 'designer_started', run_id: 'r', t: 8.827, designer_id: 2 },
    { type: 'telemetry', run_id: 'r', t: 8.83 },
    { type: 'designer_started', run_id: 'r', t: 8.841, designer_id: 3 },
    { type: 'telemetry', run_id: 'r', t: 9.39 },
    { type: 'telemetry', run_id: 'r', t: 9.86 },
  ]
  // said two ticks later, not held back until a designer's first template
  const four = ['Four designers are working on a stand for the ZenScreen MB169CK.', 9.86]
  assert.deepEqual(narrateRun(events, name).map((s) => [s.text, s.t]), [four])
  // run_fd9348c9's order: the tick between them carries a later time than the fourth designer's start
  const late = [
    { type: 'spec_ready', run_id: 'r', t: 1.865, sheet },
    { type: 'designer_started', run_id: 'r', t: 1.865, designer_id: 0 },
    { type: 'designer_started', run_id: 'r', t: 1.907, designer_id: 1 },
    { type: 'designer_started', run_id: 'r', t: 1.92, designer_id: 2 },
    { type: 'telemetry', run_id: 'r', t: 2.94 },
    { type: 'designer_started', run_id: 'r', t: 1.933, designer_id: 3 },
    { type: 'telemetry', run_id: 'r', t: 3.63 },
    { type: 'telemetry', run_id: 'r', t: 4.27 },
  ]
  assert.deepEqual(narrateRun(late, name).map((s) => s.text), [four[0]])
})

test('the recorded run, sentence by sentence', () => {
  const said = narrateRun(DEMO, name).map((s) => [s.key, s.text])
  assert.deepEqual(said, [
    ['start', 'Eight designers are working on a stand for the ZenScreen MB169CK.'],
    // kept fixes, from iteration_done.tries, between the passes in the order the run had them
    ['fix:1:1:0', 'Designer 1: searched larger values of base w.'],
    ['first-pass', 'Designer 3 found a stand that passes every check after 73 seconds. It uses 201 grams of plastic.'],
    ['pass:run_6d631895-d06i0', 'Designer 6 passed too, after 81 seconds. It uses 165 grams of plastic.'],
    ['fix:0:1:0', 'Designer 0: moved the device up 1.7 millimeters. The overlap went from 596 to 550 cubic millimeters.'],
    ['fix:0:2:0', 'Designer 0: searched smaller values of wall. The overlap went from 550 to 49 cubic millimeters.'],
    ['fix:0:3:0', 'Designer 0: searched smaller values of slot h. The overlap went from 49 to 15 cubic millimeters.'],
    ['fix:0:4:0', 'Designer 0: searched smaller values of slot h. It now gets past the collision check; next is the support check.'],
    ['fix:5:1:0', 'Designer 5: searched smaller values of leg w.'],
    ['fix:5:2:0', 'Designer 5: searched smaller values of leg w.'],
    ['fix:7:1:0', 'Designer 7: moved the device up 2.4 millimeters. The overlap went from 1302 to 208 cubic millimeters.'],
    ['fix:5:3:0', 'Designer 5: searched smaller values of leg w.'],
    ['fix:7:2:0', 'Designer 7: moved the device up 0.6 millimeters. The overlap went from 208 to 3 cubic millimeters.'],
    ['fix:7:3:0', 'Designer 7: searched smaller values of len. The overlap went from 3 to 2 cubic millimeters.'],
    ['fix:2:1:2', "Designer 2: kept Qwen's fix, which set a new range. It now gets past the solid-shape check; next is the print bed size."],
    ['fix:2:2:1', 'Designer 2: searched smaller values of lip h. It now gets past the print bed size; next is the printability check.'],
    ['fix:2:3:1', 'Designer 2: searched larger values of base h.'],
    ['fix:5:4:2', "Designer 5: kept Qwen's fix, which rebuilt a step."],
    ['fix:7:4:3', "Designer 7: kept Qwen's fix, which rebuilt a step."],
    // tests/test_voice.py expects the same words from api/voice.py, which the phone call opens with
    ['done', 'Done in 3 minutes. 2 of 8 designers passed. The lightest stand uses 165 grams.'],
  ])
})

test('every number said is one from the events', () => {
  // each number in the events, as the narrator may round it
  const allowed = new Set(['8'])
  for (const e of DEMO.filter((e) => e.type !== 'telemetry')) {
    for (const m of JSON.stringify(e).match(/-?\d+(\.\d+)?/g) ?? []) {
      const x = Number(m)
      for (const v of [m, String(Math.round(x)), x.toFixed(1), String(Math.round(x / 60))]) allowed.add(v)
    }
  }
  for (const s of narrateRun(DEMO, name)) {
    for (const n of s.text.replace(/MB169CK/, '').match(/\d+(\.\d+)?/g) ?? []) assert.ok(allowed.has(n), `${n} in "${s.text}"`)
  }
})

test('a part with no device is named by what was asked for, with no device', () => {
  const n = new Narrator(name)
  n.push({ type: 'spec_ready', run_id: 'r', t: 1, sheet: { part_type: 'object', device_id: 'none', part: 'toy robot figure' } })
  n.push({ type: 'designer_started', run_id: 'r', t: 1, designer_id: 0, hint: 'x' })
  const [start] = n.push({ type: 'designer_started', run_id: 'r', t: 1.1, designer_id: 1, hint: 'y' })
    .concat(n.push({ type: 'template_ready', run_id: 'r', t: 2, designer_id: 0, template: {} }))
  assert.equal(start.text, 'Two designers are working on a toy robot figure.')
})

test("Qwen's own words are never read out", () => {
  const n = new Narrator(name)
  n.push({ type: 'spec_ready', run_id: 'r', t: 1, sheet: { part_type: 'stand', device_id: 'zenscreen' } })
  n.push({ type: 'designer_started', run_id: 'r', t: 1, designer_id: 4, hint: 'x' })
  const [, fix] = n.push({
    type: 'iteration_done', run_id: 'r', t: 9, designer_id: 4, iteration: 2, report: {}, png_urls: [], kept: true,
    tries: [{ source: 'qwen', action: 'replace_op', summary: 'The rails are 999 mm too short', outcome: 'kept', before: 'retained: x', after: 'passes' }],
  })
  assert.equal(fix.text, "Designer 4: kept Qwen's fix, which rebuilt a step. It now passes every check.")
  assert.equal(fix.priority, PRIORITY.fix)
})

test('one sentence per 6 s, the most important first', () => {
  const q = new SpeechQueue(6000)
  const batch = [
    { key: 'start', text: 'a', priority: PRIORITY.start, t: 2 },
    { key: 'fix:3:1:0', text: 'b', priority: PRIORITY.fix, t: 4 },
    { key: 'first-pass', text: 'c', priority: PRIORITY.firstPass, t: 5 },
  ]
  q.add(batch)
  assert.equal(q.next(0).key, 'first-pass')
  assert.equal(q.next(5999), null)
  assert.equal(q.next(6000).key, 'start')
  // the same sentences again (a reconnect resends the events) aren't said twice
  q.add(batch)
  assert.equal(q.next(12000).key, 'fix:3:1:0')
  assert.equal(q.next(18000), null)
})

test('a sentence that fell far behind the run is dropped', () => {
  const q = new SpeechQueue(6000)
  const all = narrateRun(DEMO, name)
  // the start (t 5) is 68 s behind the first pass (t 73) by the time both are waiting
  q.add(all.filter((s) => s.key === 'start' || s.key === 'first-pass'))
  assert.equal(q.next(0).key, 'first-pass')
  assert.equal(q.next(6000), null)
})

test('done replaces everything still waiting, and stale sentences are dropped', () => {
  const q = new SpeechQueue(6000)
  // joining a finished run: only the done sentence is still worth saying
  q.add(narrateRun(DEMO, name))
  assert.equal(q.next(0).key, 'done')
  assert.equal(q.next(6000), null)

  const fresh = new SpeechQueue(6000)
  fresh.add([{ key: 'fix:1:1:0', text: 'a', priority: PRIORITY.fix, t: 10 }])
  fresh.add([{ key: 'pass:x', text: 'b', priority: PRIORITY.passed, t: 31 }])
  // the fix is 21 s behind the newest event by now
  assert.equal(fresh.next(0).key, 'pass:x')
  assert.equal(fresh.next(6000), null)
})

test('the review of failed_collision.json in words', () => {
  assert.deepEqual(reviewSentences(REVIEW), [
    'Before the review, it fails the collision check by 16,202 cubic millimeters.',
    'Round 1: the seat fix moved the device up 70.9 millimeters. Then it passes every check.',
    'The review found a design that passes every check, at 92.8 grams.',
  ])
})

test('durations', () => {
  assert.equal(sayDuration(1), '1 second')
  assert.equal(sayDuration(73.991), '74 seconds')
  assert.equal(sayDuration(119.4), '119 seconds')
  assert.equal(sayDuration(192.008), '3 minutes')
  assert.equal(sayDuration(60 * 61), '61 minutes')
})
