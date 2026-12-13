import { useEffect, useState } from 'react'
import { openRunSocket } from './api'
import { EVENT_TYPES, type Recommendation, type RunEvent, type TryInfo } from './types'

// One telemetry event as it came; cpu_busy = cores above 50 %, out of `cores`.
export interface Sample {
  t: number
  tok_per_s: number
  checks_per_s: number
  gpu_util: number | null
  cpu_busy: number
  cores: number
}

export interface Mark {
  t: number
  kind: 'template' | 'passed' | 'done'
  label: string
}

// counts straight from the run's events; null when the events never said
export interface Tally {
  designers: number
  firstPassT: number | null
  templates: number
  keptPatches: number
  // samples checked, counted like the backend's checks/s (api/telemetry.py CheckRate)
  checks: number | null
  winners: number | null
  doneT: number | null
}

// one round of Qwen's recommendations for a designer and whether the loop kept a change from it
export interface Repair {
  iteration: number
  summary: string
  recs: Recommendation[]
  // null until that iteration's iteration_done arrives
  kept: boolean | null
}

export interface History {
  samples: Sample[]
  marks: Mark[]
  tally: Tally
  repairs: Record<number, Repair[]>
  // every fix each designer's iterations tried, from iteration_done
  tries: Record<number, { iteration: number; tries: TryInfo[] }[]>
  // every event but telemetry, in order, for the run log
  events: RunEvent[]
}

const MAX_SAMPLES = 2000

const empty = (): History => ({
  samples: [],
  marks: [],
  tally: { designers: 0, firstPassT: null, templates: 0, keptPatches: 0, checks: null, winners: null, doneT: null },
  repairs: {},
  tries: {},
  events: [],
})

// Reads the run's own event stream, so every telemetry sample keeps its own t and no event is lost to batched renders.
// Telemetry is only sent live, so samples start from when this page joined the run.
export function useTelemetryHistory(runId: string | null): History {
  const [history, setHistory] = useState<History>(empty)

  useEffect(() => {
    setHistory(empty())
    if (!runId) return
    let h = empty()
    let lastEvaluated = new Map<number, number>()
    let dirty = false
    let sock: WebSocket | null = null
    let timer: number | undefined
    let stopped = false
    let done = false
    let delay = 500

    const add = (e: RunEvent) => {
      if (e.type !== 'telemetry') h.events.push(e)
      const tally = h.tally
      switch (e.type) {
        case 'telemetry': {
          h.samples.push({
            t: e.t,
            tok_per_s: e.tok_per_s,
            checks_per_s: e.checks_per_s,
            gpu_util: e.gpu_util,
            cpu_busy: e.cpu_cores.filter((c) => c > 50).length,
            cores: e.cpu_cores.length,
          })
          if (h.samples.length > MAX_SAMPLES) h.samples.shift()
          break
        }
        case 'designer_started':
          tally.designers++
          break
        case 'template_ready':
          if (tally.templates === 0) h.marks.push({ t: e.t, kind: 'template', label: 'first design written' })
          tally.templates++
          break
        case 'recommendations_ready':
          ;(h.repairs[e.designer_id] ??= []).push({ iteration: e.iteration, summary: e.recs.summary, recs: e.recs.recommendations, kept: null })
          break
        case 'iteration_done': {
          if (e.kept) tally.keptPatches++
          if (e.tries?.length) (h.tries[e.designer_id] ??= []).push({ iteration: e.iteration, tries: e.tries })
          const round = h.repairs[e.designer_id]?.find((r) => r.iteration === e.iteration)
          if (round) round.kept = e.kept
          break
        }
        case 'sweep_progress': {
          // evaluated counts up within one sweep and starts over with the next one
          const prev = lastEvaluated.get(e.designer_id) ?? 0
          tally.checks = (tally.checks ?? 0) + (e.evaluated >= prev ? e.evaluated - prev : e.evaluated)
          lastEvaluated.set(e.designer_id, e.evaluated)
          break
        }
        case 'candidate_passed':
          if (tally.firstPassT === null) tally.firstPassT = e.t
          h.marks.push({ t: e.t, kind: 'passed', label: `designer ${e.designer_id} passed` })
          break
        case 'run_done':
          tally.winners = e.winners.length
          tally.doneT = e.t
          h.marks.push({ t: e.t, kind: 'done', label: 'run done' })
          break
      }
      dirty = true
    }

    // copy out a few times a second rather than re-render on every event
    const flush = window.setInterval(() => {
      if (!dirty) return
      dirty = false
      setHistory({
        samples: [...h.samples],
        marks: [...h.marks],
        tally: { ...h.tally },
        repairs: Object.fromEntries(Object.entries(h.repairs).map(([id, list]) => [id, list.map((r) => ({ ...r }))])),
        tries: Object.fromEntries(Object.entries(h.tries).map(([id, list]) => [id, [...list]])),
        events: [...h.events],
      })
    }, 250)

    const connect = () => {
      sock = openRunSocket(runId)
      sock.onopen = () => {
        delay = 500
        // the server resends the run's earlier events but not its telemetry (keep=False in api/replay.py and
        // api/telemetry.py), so counts start over and the samples already collected stay
        h = { ...empty(), samples: h.samples }
        lastEvaluated = new Map()
        dirty = true
      }
      sock.onmessage = (msg) => {
        let event: RunEvent
        try {
          event = JSON.parse(msg.data)
        } catch {
          return
        }
        if (!EVENT_TYPES.has(event?.type) || event.run_id !== runId) return
        if (event.type === 'run_done') done = true
        add(event)
      }
      sock.onclose = () => {
        if (stopped || done) return
        timer = window.setTimeout(connect, delay * (0.5 + Math.random() / 2))
        delay = Math.min(delay * 2, 8000)
      }
    }

    // deferred so React's dev double-mount cancels it before a socket is ever opened
    timer = window.setTimeout(connect, 0)
    return () => {
      stopped = true
      window.clearTimeout(timer)
      window.clearInterval(flush)
      if (!sock) return
      sock.onmessage = null
      if (sock.readyState === WebSocket.CONNECTING) sock.onopen = () => sock?.close()
      else sock.close()
    }
  }, [runId])

  return history
}
