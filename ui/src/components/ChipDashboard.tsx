import { useEffect, useState, type ReactNode } from 'react'
import { API_URL, backend, isReplay, type ServerStatus } from '../backend'
import type { Telemetry } from '../types'
import { IconActivity } from './icons'
import ProofButton from './ProofPanel'

// the host the UI actually talks to, e.g. 169.233.72.176:8080
export const HOST = (() => {
  try {
    return new URL(API_URL).host
  } catch {
    return API_URL
  }
})()

export type Reach = 'checking' | 'ok' | 'down'

export type { ServerStatus }

// what GET /status said when the page loaded (main.tsx asks before anything renders); null during a replay
export function useServerStatus(): ServerStatus | null {
  return backend().status
}

// "GX10 · <hostname>" only when the backend says it is an aarch64 machine; otherwise "Backend · <host>"
export function hostLabel(status: ServerStatus | null): { gx10: boolean; name: string; host: string } {
  const str = (v: unknown) => (typeof v === 'string' && v.trim() ? v.trim() : null)
  const hostname = str(status?.hostname) ?? str(status?.host)
  const machine = str(status?.machine) ?? str(status?.arch)
  if (hostname && machine) return { gx10: machine === 'aarch64', name: machine === 'aarch64' ? 'GX10' : 'Backend', host: hostname }
  return { gx10: false, name: 'Backend', host: HOST }
}

// asks /telemetry every 2 s while the tab is showing: the backend machine's own numbers, and whether it still answers.
// A replay asks nothing: the GX10 is offline (or wasn't wanted), and the recording carries its own telemetry.
export function useTelemetry(): { reading: Telemetry | null; reach: Reach } {
  const [reading, setReading] = useState<Telemetry | null>(null)
  const [reach, setReach] = useState<Reach>(() => (isReplay() && backend().why === 'offline' ? 'down' : 'checking'))
  useEffect(() => {
    if (isReplay()) return
    let stopped = false
    let timer: number | undefined
    const ask = async () => {
      // a hidden tab doesn't poll; it asks again as soon as it shows
      if (document.hidden) return
      try {
        const res = await fetch(`${API_URL}/telemetry`)
        if (!res.ok) throw new Error(res.statusText)
        const body = (await res.json()) as Telemetry
        if (stopped) return
        setReading(body)
        setReach('ok')
      } catch {
        if (stopped) return
        setReading(null)
        setReach('down')
      }
      if (!stopped) timer = window.setTimeout(ask, 2000)
    }
    const onShow = () => {
      if (document.hidden || stopped) return
      window.clearTimeout(timer)
      ask()
    }
    document.addEventListener('visibilitychange', onShow)
    ask()
    return () => {
      stopped = true
      window.clearTimeout(timer)
      document.removeEventListener('visibilitychange', onShow)
    }
  }, [])
  return { reading, reach }
}

const DASH = '—'
const fixed = (v: number | null | undefined, digits = 0) => (v === null || v === undefined ? DASH : v.toFixed(digits))
const clock = (t: number) => `${String(Math.floor(t / 60)).padStart(2, '0')}:${String(Math.floor(t % 60)).padStart(2, '0')}`

// one readout with a fixed width so the bar doesn't jitter as numbers change
const Cell = ({ w, children, label }: { w: string; children: ReactNode; label: string }) => (
  <span className="num shrink-0 whitespace-nowrap" style={{ width: w }} aria-label={label}>
    {children}
  </span>
)

interface Props {
  telemetry: Telemetry | null
  reach: Reach
  host: { name: string; host: string }
  // the server plays recorded runs (REPLAY=true), or this run is one
  replay: boolean
  // seconds since the run started, or null before a run
  elapsed: number | null
  // the Activity popover (the on-chip timeline) is drawn by the app above this bar
  activityOpen: boolean
  onActivity: () => void
  // Caliper Voice's Narrate and Mute, when voice is on
  voice?: ReactNode
}

// the 48 px status bar: compute host, chip readouts, elapsed time, the Activity popover and units
export default function ChipDashboard({ telemetry: t, reach, host, replay, elapsed, activityOpen, onActivity, voice }: Props) {
  const cores = t?.cpu_cores ?? null
  const busy = cores ? cores.filter((c) => c > 50).length : null
  return (
    <footer aria-label="Status" className="relative flex h-full items-center gap-5 overflow-x-auto border-t border-divider bg-chrome px-4 text-[0.75rem] leading-4 text-secondary">
      <span className="flex shrink-0 items-center gap-1.5 whitespace-nowrap">
        <span className={`size-2 rounded-full ${reach === 'ok' ? 'bg-success' : 'bg-muted'}`} aria-hidden />
        <span className="text-ink">{host.name}</span> · <span className="num">{host.host}</span>
        {replay && <span className="rounded-[4px] border border-warning/40 px-1 text-warning">Replay</span>}
        {reach === 'down' && <span className="text-error">unreachable</span>}
      </span>
      <Cell w="4.5rem" label="GPU utilization">
        GPU <span className="text-ink">{fixed(t?.gpu_util)}</span>%
      </Cell>
      <Cell w="5.5rem" label="Qwen tokens per second">
        <span className="text-ink">{fixed(t?.tok_per_s)}</span> tok/s
      </Cell>
      <Cell w="7rem" label="CPU cores above half load">
        CPU <span className="text-ink">{busy === null ? DASH : busy}</span>/<span className="text-ink">{cores ? cores.length : DASH}</span> cores
      </Cell>
      <Cell w="6.75rem" label="checks per second">
        <span className="text-ink">{fixed(t?.checks_per_s, 1)}</span> checks/s
      </Cell>
      <Cell w="5.75rem" label="memory used">
        Mem <span className="text-ink">{fixed(t?.mem_used_gb, 1)}</span> GB
      </Cell>
      <Cell w="6.5rem" label="time since the run started">
        Elapsed <span className="text-ink">{elapsed === null ? DASH : clock(elapsed)}</span>
      </Cell>
      <span className="ml-auto flex shrink-0 items-center gap-4">
        {voice}
        <button
          type="button"
          onClick={onActivity}
          aria-expanded={activityOpen}
          className={`ctl flex h-7 items-center gap-1.5 px-2 text-[0.75rem] font-medium ${activityOpen ? 'border-blue text-blue-text' : ''}`}
        >
          <IconActivity size={15} />
          Activity
        </button>
        <ProofButton />
        <span className="whitespace-nowrap">Units: mm</span>
      </span>
    </footer>
  )
}
