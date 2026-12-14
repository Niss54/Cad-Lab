import { useEffect, useRef, useState } from 'react'
import { IconChevron } from './icons'

// the last runs from GET /runs, newest first; picking one opens it (?run=<id>)

interface RunRow {
  id: string
  request: string | null
  started_at: string | null
  n_designers: number | null
  winners: number
  status: 'running' | 'finished'
  source: string | null
}

const when = (iso: string | null) => {
  if (!iso) return ''
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

export default function RecentRuns({ apiBase, current, onOpen }: { apiBase: string; current: string | null; onOpen: (runId: string) => void }) {
  const [open, setOpen] = useState(false)
  const [rows, setRows] = useState<RunRow[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const box = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const ctrl = new AbortController()
    setError(null)
    fetch(`${apiBase.replace(/\/$/, '')}/runs?limit=10`, { signal: ctrl.signal })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`${r.status} ${r.statusText}`))))
      .then((list: RunRow[]) => setRows(list))
      .catch((e: Error) => !ctrl.signal.aborted && setError(e.message))
    const onDown = (e: MouseEvent) => box.current && !box.current.contains(e.target as Node) && setOpen(false)
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    window.addEventListener('mousedown', onDown)
    window.addEventListener('keydown', onKey)
    return () => {
      ctrl.abort()
      window.removeEventListener('mousedown', onDown)
      window.removeEventListener('keydown', onKey)
    }
  }, [open, apiBase])

  return (
    <div ref={box} className="relative shrink-0">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        aria-haspopup="menu"
        className="ctl flex h-8 items-center gap-1 px-2 font-medium"
      >
        Recent runs
        <IconChevron open />
      </button>
      {open && (
        <div
          role="menu"
          aria-label="Recent runs"
          className="absolute left-0 z-40 mt-1 flex w-[26rem] max-w-[calc(100vw-2rem)] flex-col rounded-[4px] border border-divider bg-surface p-1"
          style={{ boxShadow: 'var(--popover-shadow)' }}
        >
          {error ? (
            <p className="px-2 py-1.5 text-[0.8125rem] text-error">Couldn't load the runs: {error}</p>
          ) : rows === null ? (
            <p className="px-2 py-1.5 text-[0.8125rem] text-secondary">Loading…</p>
          ) : rows.length === 0 ? (
            <p className="px-2 py-1.5 text-[0.8125rem] text-secondary">No runs yet.</p>
          ) : (
            rows.map((r) => (
              <button
                key={r.id}
                type="button"
                role="menuitem"
                onClick={() => {
                  setOpen(false)
                  onOpen(r.id)
                }}
                className={`flex flex-col gap-0.5 rounded-[4px] px-2 py-1.5 text-left hover:bg-panel ${r.id === current ? 'bg-blue-soft' : ''}`}
              >
                <span className="truncate text-[0.8125rem] text-ink" title={r.request ?? undefined}>
                  {r.request || r.id}
                </span>
                <span className="num flex gap-2 text-[0.75rem] text-secondary">
                  <span>{when(r.started_at)}</span>
                  <span>
                    {r.winners} of {r.n_designers ?? '—'} passed
                  </span>
                  {r.status === 'running' && <span className="text-success">running</span>}
                  {r.source === 'replay' && <span className="text-warning">replay</span>}
                  <span className="ml-auto">{r.id}</span>
                </span>
              </button>
            ))
          )}
        </div>
      )}
    </div>
  )
}
