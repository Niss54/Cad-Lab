// Plays the run recorded on the GX10 (fixtures/demo_run.jsonl, bundled at build time) in the browser, with its
// recorded timing, through the same socket interface the live run uses (/ws/runs/{id}).

const STATIC = `${import.meta.env.BASE_URL}static`

export interface Recording {
  runId: string
  request: string
  deviceId: string
  n: number
  // ISO time the run started on the GX10
  startedAt: string
  // the machine that recorded it, from its own /status when the copy was made
  recordedOn: { host: string; machine: string } | null
  events: { t: number; type: string; line: string }[]
}

let loading: Promise<Recording> | null = null

async function fetchRecording(): Promise<Recording> {
  const [recordRes, eventsRes] = await Promise.all([fetch(`${STATIC}/run.json`), fetch(`${STATIC}/demo_run.jsonl`)])
  if (!recordRes.ok || !eventsRes.ok) throw new Error("this build doesn't include the recorded run")
  const record = await recordRes.json()
  const events = (await eventsRes.text())
    .split('\n')
    .filter((line) => line.trim())
    .map((line) => {
      const e = JSON.parse(line)
      return { t: Number(e.t) || 0, type: String(e.type), line }
    })
    // stable sort: events recorded at the same moment keep their order
    .sort((a, b) => a.t - b.t)
  const run = record.run
  return {
    runId: run.id,
    request: run.request,
    deviceId: run.device_id,
    n: run.n_designers,
    startedAt: run.started_at,
    recordedOn: record.recorded_on ?? null,
    events,
  }
}

export function loadRecording(): Promise<Recording> {
  if (!loading) {
    loading = fetchRecording()
    // a failed load can be tried again
    loading.catch(() => {
      loading = null
    })
  }
  return loading
}

// the play in progress: sockets that connect late get what has already happened, like the server's history
let play: { runId: string; started: number } | null = null

export function startPlay(runId: string) {
  play = { runId, started: performance.now() }
}

// the part of WebSocket the run hooks use
export class ReplaySocket {
  readyState: number = WebSocket.CONNECTING
  onopen: ((ev: Event) => void) | null = null
  onmessage: ((ev: MessageEvent) => void) | null = null
  onclose: ((ev: CloseEvent) => void) | null = null
  onerror: ((ev: Event) => void) | null = null
  private timer: number | undefined
  private readonly runId: string

  constructor(runId: string) {
    this.runId = runId
    loadRecording().then(
      (rec) => this.begin(rec),
      () => this.end(4404, 'no recording'),
    )
  }

  private begin(rec: Recording) {
    if (this.readyState !== WebSocket.CONNECTING) return
    const p = play
    if (!p || p.runId !== this.runId) return this.end(4404, 'unknown run')
    this.readyState = WebSocket.OPEN
    this.onopen?.(new Event('open'))
    // a page that left while connecting closes the socket from onopen
    if (this.readyState !== WebSocket.OPEN) return
    const events = rec.events
    let i = 0
    // what has already been played, minus telemetry (the server doesn't keep that either)
    const elapsed = (performance.now() - p.started) / 1000
    for (; i < events.length && events[i].t <= elapsed; i++) {
      if (events[i].type !== 'telemetry') this.deliver(events[i].line)
    }
    const step = () => {
      while (this.readyState === WebSocket.OPEN && i < events.length) {
        const wait = p.started + events[i].t * 1000 - performance.now()
        if (wait > 0) {
          this.timer = window.setTimeout(step, wait)
          return
        }
        this.deliver(events[i].line)
        i++
      }
      if (this.readyState === WebSocket.OPEN) this.end(1000, 'replay done')
    }
    step()
  }

  private deliver(line: string) {
    this.onmessage?.(new MessageEvent('message', { data: line }))
  }

  private end(code: number, reason: string) {
    window.clearTimeout(this.timer)
    this.readyState = WebSocket.CLOSED
    this.onclose?.(new CloseEvent('close', { code, reason, wasClean: code === 1000 }))
  }

  close() {
    if (this.readyState === WebSocket.CLOSED) return
    window.clearTimeout(this.timer)
    this.readyState = WebSocket.CLOSED
    // like a real socket, the close event comes after close() returns
    const onclose = this.onclose
    window.setTimeout(() => onclose?.(new CloseEvent('close', { code: 1000, wasClean: true })), 0)
  }
}
