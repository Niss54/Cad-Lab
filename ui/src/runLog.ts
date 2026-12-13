import type { RunEvent } from './types'

// "What Caliper is doing": one plain-English line per run event, built only from values the events carry

export type LogKind = 'pass' | 'fix' | 'failure' | 'info'

export interface LogLine {
  key: string
  // seconds since the run started
  t: number
  text: string
  kind: LogKind
  // the designer the line is about, so clicking it can select that designer
  designerId: number | null
}

const num = (v: number, digits = 1) => v.toLocaleString('en-US', { maximumFractionDigits: digits })
const clip = (s: string, n = 140) => {
  const one = s.replace(/\s+/g, ' ').trim()
  return one.length > n ? `${one.slice(0, n - 1).trimEnd()}…` : one
}
// end a sentence once, whatever the text already ends with
const stop = (s: string) => (/[.!?…]$/.test(s) ? s : `${s}.`)
// port ids as people say them: usb_c -> USB-C
const port = (id: string) => id.replace(/_/g, '-').toUpperCase()
const ideaName = (hint: string) => hint.split(':')[0].trim()
const OUTCOME = { kept: 'kept', no_gain: 'no gain', bad_patch: "didn't work" } as const
const SOURCE = { pose: 'pose', seat: 'seat', bridge: 'bridge', sweep: 'sweep', qwen: 'Qwen', cut: 'port cut' } as const

// "3 min 12 s", or "48 s" under a minute
export function duration(t: number): string {
  const s = Math.round(t)
  const m = Math.floor(s / 60)
  return m ? `${m} min ${s % 60} s` : `${s} s`
}

export function buildLog(events: RunEvent[]): LogLine[] {
  const lines: LogLine[] = []
  const wrote = new Set<number>()
  const started = new Set<number>()
  let openPorts: string[] = []
  // the line each designer's sweep is being counted on, so progress updates one line instead of adding many
  const sweepLine = new Map<number, { index: number; evaluated: number }>()
  const add = (e: RunEvent, kind: LogKind, text: string, designerId: number | null, n = 0) =>
    lines.push({ key: `${e.type}-${e.t}-${designerId ?? 'run'}-${n}-${lines.length}`, t: e.t, text, kind, designerId })

  for (const e of events) {
    switch (e.type) {
      case 'spec_ready': {
        const s = e.sheet
        openPorts = s.open_ports
        const parts: string[] = []
        if (s.orientation.tilt_deg !== null && s.orientation.tilt_deg !== undefined) parts.push(`${num(s.orientation.tilt_deg)}° tilt`)
        if (s.open_ports.length) parts.push(`${s.open_ports.map(port).join(', ')} must stay clear`)
        if (s.bed_mm?.length >= 2) parts.push(`${num(s.bed_mm[0], 0)} × ${num(s.bed_mm[1], 0)} mm bed`)
        add(e, 'info', parts.length ? `Read your request: ${parts.join(', ')}.` : 'Read your request.', null)
        break
      }
      case 'designer_started': {
        started.add(e.designer_id)
        const name = ideaName(e.hint)
        add(e, 'info', name ? `Designer ${e.designer_id} started: idea '${name}'.` : `Designer ${e.designer_id} started.`, e.designer_id)
        break
      }
      case 'template_ready': {
        const size = `${e.template.ops.length} steps, ${e.template.params.length} dimensions`
        const first = !wrote.has(e.designer_id)
        wrote.add(e.designer_id)
        sweepLine.delete(e.designer_id)
        add(
          e,
          first ? 'info' : 'fix',
          first ? `Designer ${e.designer_id} wrote a design (${size}).` : `Designer ${e.designer_id} kept a fixed version of its design (${size}).`,
          e.designer_id,
        )
        break
      }
      case 'sweep_progress': {
        const done = e.total > 0 && e.evaluated >= e.total
        const text = done
          ? `Tested ${e.total} size variations of designer ${e.designer_id}'s design: ${e.passed} passed.`
          : `Testing ${e.total} size variations of designer ${e.designer_id}'s design… ${e.passed} pass so far.`
        const open = sweepLine.get(e.designer_id)
        if (open && e.evaluated >= open.evaluated) {
          // the same sweep moving on: update its line in place
          lines[open.index] = { ...lines[open.index], t: e.t, text }
          open.evaluated = e.evaluated
        } else {
          add(e, 'info', text, e.designer_id)
          sweepLine.set(e.designer_id, { index: lines.length - 1, evaluated: e.evaluated })
        }
        break
      }
      case 'compile_failed':
        add(e, 'failure', stop(`Designer ${e.designer_id}'s design didn't build: ${clip(e.error)}`), e.designer_id)
        break
      case 'repair_started':
        sweepLine.delete(e.designer_id)
        add(e, 'fix', stop(`Designer ${e.designer_id} is fixing its design (iteration ${e.attempt}): ${clip(e.summary)}`), e.designer_id)
        break
      case 'recommendations_ready': {
        const n = e.recs.recommendations.length
        add(e, 'fix', `Qwen suggested ${n} ${n === 1 ? 'fix' : 'fixes'} for designer ${e.designer_id}.`, e.designer_id)
        break
      }
      case 'iteration_done': {
        sweepLine.delete(e.designer_id)
        if (e.tries?.length) {
          e.tries.forEach((tr, i) => {
            const what = clip(tr.summary || tr.action, 90)
            let text = `Designer ${e.designer_id}: tried '${what}' (${SOURCE[tr.source] ?? tr.source} fix) → ${OUTCOME[tr.outcome] ?? tr.outcome}`
            if (tr.outcome === 'kept' && tr.after) text += `, now ${clip(tr.after.split(';')[0], 80)}`
            add(e, 'fix', stop(text), e.designer_id, i)
          })
        } else {
          add(e, 'fix', `Designer ${e.designer_id} finished iteration ${e.iteration}: ${e.kept ? 'a fix was kept' : 'no fix was kept'}.`, e.designer_id)
        }
        break
      }
      case 'candidate_passed': {
        const r = e.report
        const parts: string[] = []
        if (r.grams_est !== null && r.grams_est !== undefined) parts.push(`${num(r.grams_est)} g`)
        if (r.ports_blocked && r.ports_blocked.length === 0 && openPorts.length) parts.push(`${openPorts.map(port).join(', ')} clear`)
        add(e, 'pass', parts.length ? `Designer ${e.designer_id} passed all checks: ${parts.join(', ')}.` : `Designer ${e.designer_id} passed all checks.`, e.designer_id)
        break
      }
      case 'designer_dead':
        add(e, 'failure', stop(`Designer ${e.designer_id} stopped: ${clip(e.reason)}`), e.designer_id)
        break
      case 'run_done': {
        const total = started.size
        const passed = e.winners.length
        add(e, passed ? 'pass' : 'info', total ? `Done: ${passed} of ${total} designs passed in ${duration(e.t)}.` : `Done in ${duration(e.t)}.`, null)
        break
      }
    }
  }
  return lines
}
