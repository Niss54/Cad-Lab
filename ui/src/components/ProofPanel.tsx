import { useEffect, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { API_URL, backend, isReplay } from '../backend'
import { IconCheck } from './icons'

// GET /proof (api/proof.py); a field the machine can't read comes back null
interface Proof {
  hostname: string
  machine: string
  gpu: { name: string; utilization_pct: number | null; memory_used_mb: number | null; memory_total_mb: number | null } | null
  memory: { used_gb: number; total_gb: number }
  llm: {
    url: string
    model: string | null
    n_ctx: number | null
    slots_total: number | null
    slots_busy: number | null
    tokens_per_s: number | null
    error: string | null
  }
  cpu: { cores: number; cores_busy: number; busy_pct: number | null }
  checker_pool_size: number
  uptime_s: number
  note: string
}

// POST /proof/ping: one fixed sentence to Qwen
interface Ping {
  prompt: string
  reply: string | null
  tokens: number | null
  seconds: number | null
  tokens_per_s: number | null
  gpu_before: number | null
  gpu_peak: number | null
  error: string | null
}

const DASH = '—'
const n = (v: number | null | undefined, digits = 0) => (v === null || v === undefined ? DASH : v.toFixed(digits))

function uptime(s: number): string {
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  return h ? `${h} h ${m} min` : m ? `${m} min` : `${Math.floor(s)} s`
}

const Row = ({ label, children }: { label: string; children: ReactNode }) => (
  <div className="flex items-baseline justify-between gap-4 border-b border-divider py-1.5 last:border-b-0">
    <dt className="shrink-0 text-secondary">{label}</dt>
    <dd className="num min-w-0 break-words text-right text-ink">{children}</dd>
  </div>
)

function Panel({ onClose }: { onClose: () => void }) {
  const [proof, setProof] = useState<Proof | null>(null)
  const [down, setDown] = useState(false)
  const [ping, setPing] = useState<Ping | null>(null)
  const [pinging, setPinging] = useState(false)
  const [pingError, setPingError] = useState<string | null>(null)

  // live values every 2 s, only while the panel is open
  useEffect(() => {
    let stopped = false
    let timer: number | undefined
    const ask = async () => {
      try {
        const res = await fetch(`${API_URL}/proof`, { signal: AbortSignal.timeout(4000), cache: 'no-store' })
        if (!res.ok) throw new Error(res.statusText)
        const body = (await res.json()) as Proof
        if (stopped) return
        setProof(body)
        setDown(false)
      } catch {
        if (stopped) return
        setDown(true)
      }
      if (!stopped) timer = window.setTimeout(ask, 2000)
    }
    ask()
    return () => {
      stopped = true
      window.clearTimeout(timer)
    }
  }, [])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const runPing = async () => {
    setPinging(true)
    setPingError(null)
    try {
      const res = await fetch(`${API_URL}/proof/ping`, { method: 'POST', signal: AbortSignal.timeout(30000) })
      const body = await res.json().catch(() => null)
      if (!res.ok) throw new Error(typeof body?.detail === 'string' ? body.detail : `${res.status} ${res.statusText}`)
      setPing(body as Ping)
    } catch (e) {
      setPingError(e instanceof Error ? e.message : 'The prompt could not be sent.')
    } finally {
      setPinging(false)
    }
  }

  const gx10 = proof?.machine === 'aarch64'
  const llm = proof?.llm
  return (
    <section
      role="dialog"
      aria-label="Proof: where Caliper runs"
      className="fixed right-4 bottom-[52px] z-40 flex max-h-[calc(100dvh-68px)] w-[min(440px,calc(100vw-2rem))] flex-col overflow-y-auto rounded-[4px] border border-divider bg-surface p-3 text-[0.8125rem] leading-[1.125rem]"
      style={{ boxShadow: 'var(--popover-shadow)' }}
    >
      <header className="mb-2 flex items-start justify-between gap-3">
        <div>
          <h2 className="pane-title text-ink">{gx10 ? 'Running on the ASUS GX10' : 'Where Caliper runs'}</h2>
          <p className="text-secondary">Read from the machine every 2 s.</p>
        </div>
        <button type="button" onClick={onClose} className="ctl h-7 shrink-0 px-2 text-[0.75rem] font-medium">
          Close
        </button>
      </header>

      {down && <p className="mb-2 text-error">The backend didn't answer. Trying again…</p>}
      {!proof && !down && <p className="text-secondary">Reading…</p>}

      {proof && (
        <dl>
          <Row label="Machine">
            {proof.hostname} · {proof.machine}
          </Row>
          <Row label="GPU">{proof.gpu ? proof.gpu.name : 'no nvidia-smi on this machine'}</Row>
          <Row label="GPU utilization">{proof.gpu?.utilization_pct != null ? `${n(proof.gpu.utilization_pct)}%` : DASH}</Row>
          {/* the GB10 reports no GPU memory of its own: the CPU and the GPU share the machine's */}
          <Row label={proof.gpu && proof.gpu.memory_total_mb == null ? 'Memory (shared by CPU and GPU)' : 'Memory'}>
            {proof.gpu?.memory_used_mb != null && proof.gpu.memory_total_mb != null
              ? `${n(proof.gpu.memory_used_mb / 1024, 1)} / ${n(proof.gpu.memory_total_mb / 1024, 1)} GB GPU`
              : `${n(proof.memory.used_gb, 1)} / ${n(proof.memory.total_gb, 1)} GB`}
          </Row>
          <Row label="Model in llama-server">{llm?.model ?? (llm?.error ? 'not reachable' : DASH)}</Row>
          <Row label="llama-server address">{llm?.url ?? DASH}</Row>
          <Row label="Context per slot">{llm?.n_ctx != null ? `${llm.n_ctx.toLocaleString('en-US')} tokens` : DASH}</Row>
          <Row label="Slots busy">
            {n(llm?.slots_busy)} / {n(llm?.slots_total)}
          </Row>
          <Row label="Tokens per second now">{n(llm?.tokens_per_s, 1)}</Row>
          <Row label="CPU cores busy">
            {proof.cpu.cores_busy} / {proof.cpu.cores} ({n(proof.cpu.busy_pct)}% average)
          </Row>
          <Row label="Checker processes">{proof.checker_pool_size}</Row>
          <Row label="API up for">{uptime(proof.uptime_s)}</Row>
        </dl>
      )}

      {proof && <p className="mt-2 font-medium text-ink">{proof.note}</p>}

      <div className="mt-3 border-t border-divider pt-3">
        <button type="button" onClick={runPing} disabled={pinging || !proof} className="ctl h-8 px-3 text-[0.8125rem] font-medium">
          {pinging ? 'Asking Qwen…' : 'Run a tiny live prompt'}
        </button>
        {pingError && <p className="mt-2 text-error">{pingError}</p>}
        {ping && !pingError && (
          <div className="mt-2 flex flex-col gap-1">
            <p className="text-secondary">Sent: “{ping.prompt}”</p>
            {ping.error ? (
              <p className="text-error">{ping.error}</p>
            ) : (
              <>
                <p className="text-ink">Qwen: “{ping.reply}”</p>
                <p className="num text-secondary">
                  {n(ping.tokens)} tokens in {n(ping.seconds, 2)} s · <span className="text-ink">{n(ping.tokens_per_s, 1)} tok/s</span> · GPU{' '}
                  {n(ping.gpu_before)}% → <span className="text-ink">{n(ping.gpu_peak)}%</span> peak
                </p>
              </>
            )}
          </div>
        )}
      </div>
    </section>
  )
}

// the status bar's button; the panel it opens floats above the bar
export default function ProofButton() {
  // ?proof=1 opens the panel straight away, for a link or a screenshot
  const [open, setOpen] = useState(() => new URLSearchParams(window.location.search).has('proof'))
  // a replay has no machine to ask: the page plays a recording bundled with the site
  if (isReplay()) return null
  const gx10 = backend().status?.machine === 'aarch64'
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className={`ctl flex h-7 shrink-0 items-center gap-1.5 whitespace-nowrap px-2 text-[0.75rem] font-medium ${open ? 'border-blue text-blue-text' : ''}`}
      >
        <IconCheck size={15} />
        {gx10 ? 'Proof: running on the ASUS GX10' : 'Proof: where this runs'}
      </button>
      {open && createPortal(<Panel onClose={() => setOpen(false)} />, document.body)}
    </>
  )
}
