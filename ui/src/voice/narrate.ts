// What Caliper says out loud: plain sentences built only from the run's own events. No LLM writes them, and every
// number in them is a number from an event. Type imports only, so `node --test` can run this file as it is.
import type { ReviewResponse, ReviewRound, ReviewedFix, Measure } from '../review/reviewApi'
import type { CheckReport, RunEvent, TryInfo } from '../types'

export interface Sentence {
  // one per thing worth saying, so a reconnect or a second look never says it twice
  key: string
  text: string
  // lower is more important and goes first
  priority: number
  // the run time of the event it came from
  t: number
}

export const PRIORITY = { done: 0, firstPass: 1, start: 2, passed: 3, fix: 4 } as const

// how far behind the newest event a sentence may fall before it isn't worth saying any more (done always is)
const MAX_LAG_S: Record<number, number> = { 0: Infinity, 1: 60, 2: 30, 3: 30, 4: 20 }

// the loop's hard checks in order (search/fitness.py HARD_CHECKS), and how to say each
const CHECKS = ['valid_solid', 'bed_fit', 'collision', 'clearance', 'supported', 'orientation', 'retained', 'ports_open', 'stable', 'printable']
const CHECK_WORDS: Record<string, string> = {
  valid_solid: 'the solid-shape check',
  bed_fit: 'the print bed size',
  collision: 'the collision check',
  clearance: 'the clearance check',
  supported: 'the support check',
  orientation: 'the angle check',
  retained: 'the retention check',
  ports_open: 'the open-port check',
  stable: 'the stability check',
  printable: 'the printability check',
}
const UNIT_WORDS: Record<string, string> = {
  mm3: 'cubic millimeters',
  mm2: 'square millimeters',
  mm: 'millimeters',
  deg: 'degrees',
  '%': 'percent',
  g: 'grams',
}
const WORDS = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve']

export const sayCount = (n: number) => (n >= 0 && n < WORDS.length ? WORDS[n] : String(n))
const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)
const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`
// 16202.05 -> "16,202", 3.94 -> "3.9": whole numbers from 100 up, one decimal below
export const sayNumber = (v: number) => v.toLocaleString('en-US', { maximumFractionDigits: Math.abs(v) >= 100 ? 0 : 1 })
export const checkWords = (check: string) => CHECK_WORDS[check] ?? `the ${check.replace(/_/g, ' ')} check`
const unitWords = (unit: string) => UNIT_WORDS[unit] ?? unit

// under two minutes in seconds, then whole minutes (api/voice.py say_duration says it the same way)
export function sayDuration(seconds: number): string {
  return seconds < 120 ? plural(Math.round(seconds), 'second') : plural(Math.round(seconds / 60), 'minute')
}

const grams = (r: CheckReport) => (r.grams_est === null || r.grams_est === undefined ? null : Math.round(r.grams_est))

// the check a "check: reason" state names ("passes" passes every check)
const stateCheck = (state: string) => (state === 'passes' ? 'passed' : state.split(':')[0].trim())
const checkIndex = (check: string) => (check === 'passed' ? CHECKS.length : CHECKS.indexOf(check))

// what a kept fix did, in words, from the fix's own summary
function fixWords(t: TryInfo): string {
  if (t.source === 'seat') {
    const m = t.summary.match(/move it (up|down) ([\d.]+) mm/)
    return m ? `moved the device ${m[1]} ${sayNumber(Number(m[2]))} millimeters` : 'moved the device onto the part'
  }
  if (t.source === 'pose') {
    const m = t.summary.match(/asked ([\d.]+)/)
    return m ? `turned the device to the ${sayNumber(Number(m[1]))} degrees asked` : 'turned the device'
  }
  if (t.source === 'bridge') return 'joined its separate pieces with a bridge'
  if (t.source === 'sweep') {
    const m = t.summary.match(/, (\w+) tracks .* search (above|below) its range/)
    return m ? `searched ${m[2] === 'above' ? 'larger' : 'smaller'} values of ${m[1].replace(/_/g, ' ')}` : 'searched a new range'
  }
  return `kept Qwen's fix, which ${qwenDid(t.action)}`
}

// what a patch of Qwen's did, from its action alone (Qwen's own words are never read out)
const QWEN_DID: Record<string, string> = {
  set_param: 'set a new value',
  set_range: 'set a new range',
  add_param: 'added a parameter',
  replace_op: 'rebuilt a step',
  insert_ops: 'added steps',
  remove_op: 'removed a step',
  set_pose: 'moved the device',
}
const qwenDid = (action: string) => QWEN_DID[action] ?? `made a ${action.replace(/_/g, ' ')} change`

// what changed between the state before and after a kept fix
function outcomeWords(t: TryInfo, part: string): string {
  if (t.after === 'passes') return 'It now passes every check.'
  const before = stateCheck(t.before)
  const after = stateCheck(t.after)
  if (!t.after || before === '' || after === '') return ''
  if (before !== after) {
    if (t.source === 'seat' && before === 'collision' && checkIndex(after) > checkIndex('supported')) return `It now rests on the ${part}.`
    if (checkIndex(after) > checkIndex(before)) return `It now gets past ${checkWords(before)}; next is ${checkWords(after)}.`
    return ''
  }
  const overlap = (s: string) => s.match(/collision ([\d,.]+) mm3/)?.[1]
  const was = overlap(t.before)
  const now = overlap(t.after)
  if (was && now && was !== now) return `The overlap went from ${was} to ${now} cubic millimeters.`
  return ''
}

export function fixSentence(designer: number, t: TryInfo, part: string): string {
  return `Designer ${designer}: ${fixWords(t)}. ${outcomeWords(t, part)}`.trim()
}

// "a stand", "an enclosure"
const article = (part: string) => `${/^[aeiou]/i.test(part) ? 'an' : 'a'} ${part}`

// how many telemetry ticks in a row without a new designer_started make the count complete: one tick can land
// between two designers starting (and its t can be ahead of theirs), two in a row can't
const START_SETTLE_TICKS = 2

// The run's sentences, one event at a time. deviceName turns a twin id into the name to say ("ZenScreen").
export class Narrator {
  deviceName: (id: string) => string
  part = 'part'
  device = ''
  designers = 0
  // telemetry ticks seen since the latest designer started
  sinceStart = 0
  started = false
  // design id -> its grams and when it passed
  passed = new Map<string, { grams: number | null; t: number; designer: number }>()

  constructor(deviceName: (id: string) => string = (id) => id) {
    this.deviceName = deviceName
  }

  push(e: RunEvent): Sentence[] {
    const out: Sentence[] = []
    if (e.type === 'spec_ready') {
      // what the request asked for in its own few words ("toy robot figure"); older runs only have the type
      this.part = e.sheet.part || e.sheet.part_type || 'part'
      // a part that fits no device ("none", twins/models.py NO_DEVICE) has nothing to name
      this.device = e.sheet.device_id && e.sheet.device_id !== 'none' ? this.deviceName(e.sheet.device_id) : ''
      return out
    }
    if (e.type === 'designer_started') {
      this.designers++
      this.sinceStart = 0
      return out
    }
    // the designers start within milliseconds of each other, and a telemetry tick can land between two of them,
    // so the count is said by a designer's own first event, or by the second tick in a row after the last start
    if (!this.started && this.designers > 0 && (e.type !== 'telemetry' || ++this.sinceStart >= START_SETTLE_TICKS)) {
      this.started = true
      const n = this.designers
      const who = n === 1 ? 'One designer is' : `${capital(sayCount(n))} designers are`
      const what = this.device ? `${article(this.part)} for the ${this.device}` : article(this.part)
      out.push({ key: 'start', text: `${who} working on ${what}.`, priority: PRIORITY.start, t: e.t })
    }
    if (e.type === 'candidate_passed') {
      const g = grams(e.report)
      const first = this.passed.size === 0
      this.passed.set(e.design_id, { grams: g, t: e.t, designer: e.designer_id })
      const uses = g === null ? '' : ` It uses ${g} grams of plastic.`
      out.push(
        first
          ? {
              key: 'first-pass',
              text: `Designer ${e.designer_id} found ${article(this.part)} that passes every check after ${sayDuration(e.t)}.${uses}`,
              priority: PRIORITY.firstPass,
              t: e.t,
            }
          : {
              key: `pass:${e.design_id}`,
              text: `Designer ${e.designer_id} passed too, after ${sayDuration(e.t)}.${uses}`,
              priority: PRIORITY.passed,
              t: e.t,
            },
      )
    } else if (e.type === 'iteration_done') {
      ;(e.tries ?? []).forEach((t, i) => {
        if (t.outcome !== 'kept') return
        out.push({ key: `fix:${e.designer_id}:${e.iteration}:${i}`, text: fixSentence(e.designer_id, t, this.part), priority: PRIORITY.fix, t: e.t })
      })
    } else if (e.type === 'run_done') {
      out.push({ key: 'done', text: this.doneText(e.winners, e.t), priority: PRIORITY.done, t: e.t })
    }
    return out
  }

  // the same words as api/voice.py done_sentence, which the phone call opens with
  doneText(winners: string[], t: number): string {
    const n = this.designers
    const parts = [`Done in ${sayDuration(t)}.`]
    if (winners.length === 0) parts.push(n === 1 ? "The designer didn't pass." : `None of the ${n} designers passed.`)
    else parts.push(`${winners.length} of ${n} designer${n === 1 ? '' : 's'} passed.`)
    const weights = winners.map((id) => this.passed.get(id)?.grams).filter((g): g is number => g !== null && g !== undefined)
    if (weights.length) parts.push(`${winners.length > 1 ? 'The lightest' : 'The'} ${this.part} uses ${Math.min(...weights)} grams.`)
    return parts.join(' ')
  }
}

// every sentence a list of events gives, in order
export function narrateRun(events: RunEvent[], deviceName?: (id: string) => string): Sentence[] {
  const n = new Narrator(deviceName)
  return events.flatMap((e) => n.push(e))
}

// Holds the sentences waiting to be said: one every gapMs at most, the most important first, stale ones dropped.
export class SpeechQueue {
  gapMs: number
  waiting: Sentence[] = []
  said = new Set<string>()
  newest = 0
  lastStart = -Infinity

  constructor(gapMs = 6000) {
    this.gapMs = gapMs
  }

  add(sentences: Sentence[]) {
    for (const s of sentences) {
      this.newest = Math.max(this.newest, s.t)
      if (this.said.has(s.key) || this.waiting.some((w) => w.key === s.key)) continue
      // once the run is done, the done sentence says it all; nothing older is worth saying after it
      if (s.key === 'done') this.waiting = []
      this.waiting.push(s)
    }
  }

  // the sentence to say now, or null when it's too soon after the last one or nothing is waiting
  next(nowMs: number): Sentence | null {
    if (nowMs - this.lastStart < this.gapMs) return null
    this.waiting = this.waiting.filter((s) => this.newest - s.t <= (MAX_LAG_S[s.priority] ?? 20))
    if (!this.waiting.length) return null
    const best = this.waiting.reduce((a, b) => (b.priority < a.priority || (b.priority === a.priority && b.t < a.t) ? b : a))
    this.waiting = this.waiting.filter((s) => s !== best)
    this.said.add(best.key)
    this.lastStart = nowMs
    return best
  }
}

// a sweep's best sample in words: "it passes every check" or "it fails the collision check by 16,202 cubic millimeters"
function measureWords(m: Measure, withGrams = true): string {
  if (m.first_failure === 'passed') return `it passes every check${withGrams && m.grams !== null ? `, at ${sayNumber(m.grams)} grams` : ''}`
  const by = m.violation !== null ? ` by ${sayNumber(m.violation)} ${unitWords(m.unit)}`.trimEnd() : ''
  return `it fails ${checkWords(m.first_failure)}${by}`
}

const SOURCE_WORDS: Record<string, string> = { seat: 'the seat fix', pose: 'the pose fix', bridge: 'the bridge fix', sweep: 'a sweep fix', qwen: "Qwen's fix" }

function appliedWords(fix: ReviewedFix): string {
  const source = fix.source ?? 'qwen'
  if (source === 'qwen') return `Qwen's fix ${qwenDid(fix.change.action)}`
  const asTry: TryInfo = { source, action: fix.change.action, summary: fix.issue, outcome: 'kept', before: '', after: '' }
  return `${SOURCE_WORDS[source]} ${fixWords(asTry)}`
}

function roundSentence(r: ReviewRound): string {
  const n = r.fixes.length
  if (!r.applied) {
    if (n === 0) return `Round ${r.round}: there was no fix to try.`
    return n === 1 ? `Round ${r.round}: the one fix tried didn't help.` : `Round ${r.round}: none of the ${n} fixes helped.`
  }
  // the grams of a passing design are said once, at the end
  const then = r.applied.after ? ` Then ${measureWords(r.applied.after, false)}.` : ''
  return `Round ${r.round}: ${appliedWords(r.applied)}.${then}`
}

// a finished review, said in order: where the design started, each round, and where the chain stopped
export function reviewSentences(result: ReviewResponse): string[] {
  const out = [`Before the review, ${measureWords(result.baseline)}.`]
  for (const r of result.rounds ?? []) out.push(roundSentence(r))
  const final = result.final
  if (final && final.first_failure === 'passed') out.push(`The review found a design that passes every check${final.grams !== null ? `, at ${sayNumber(final.grams)} grams` : ''}.`)
  else if (final) out.push(`It stopped because: ${result.stopped}. The best design now ${measureWords(final).replace(/^it /, '')}.`)
  else out.push(`It stopped because: ${result.stopped}.`)
  if (result.error) out.push('The review reported an error; see the Review panel.')
  return out
}
