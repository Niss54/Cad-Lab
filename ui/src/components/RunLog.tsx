import { useMemo, useState } from 'react'
import { buildLog, type LogKind } from '../runLog'
import type { RunEvent } from '../types'
import { IconChevron } from './icons'

const FILTERS: { id: 'all' | LogKind; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'pass', label: 'Passes' },
  { id: 'fix', label: 'Fixes' },
  { id: 'failure', label: 'Failures' },
]
const TONE: Record<LogKind, string> = { pass: 'text-success', fix: 'text-ink', failure: 'text-error', info: 'text-ink' }

// "What Caliper is doing": the run's own events as sentences, newest first; a line about a designer selects it
export default function RunLog({ events, onSelect, selected }: { events: RunEvent[]; onSelect: (designerId: number) => void; selected: number | null }) {
  const [open, setOpen] = useState(true)
  const [filter, setFilter] = useState<'all' | LogKind>('all')
  const lines = useMemo(() => buildLog(events), [events])
  const counts = useMemo(() => {
    const c: Record<string, number> = { all: lines.length, pass: 0, fix: 0, failure: 0, info: 0 }
    for (const l of lines) c[l.kind]++
    return c
  }, [lines])
  const shown = lines.filter((l) => filter === 'all' || l.kind === filter).reverse()

  return (
    <section aria-label="What Caliper is doing" className="flex flex-col gap-2">
      <h2>
        <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="pane-title flex items-center gap-1 text-left">
          <IconChevron open={open} className="text-secondary" />
          What Caliper is doing
        </button>
      </h2>
      {open && (
        <>
          <div role="group" aria-label="Show" className="flex flex-wrap gap-1">
            {FILTERS.map((f) => (
              <button
                key={f.id}
                type="button"
                onClick={() => setFilter(f.id)}
                aria-pressed={filter === f.id}
                className="ctl h-7 px-2 text-[0.75rem] font-medium"
              >
                {f.label} <span className="num text-secondary">{counts[f.id]}</span>
              </button>
            ))}
          </div>
          {lines.length === 0 ? (
            <p className="text-[0.8125rem] text-secondary">Start a run and every step shows up here.</p>
          ) : shown.length === 0 ? (
            <p className="text-[0.8125rem] text-secondary">Nothing of this kind yet.</p>
          ) : (
            <ol className="flex max-h-72 flex-col overflow-y-auto rounded-[4px] border border-divider bg-surface">
              {shown.map((l) => {
                const body = (
                  <>
                    <span className="num w-12 shrink-0 text-right text-secondary">{l.t.toFixed(1)} s</span>
                    <span className={`min-w-0 ${TONE[l.kind]}`}>{l.text}</span>
                  </>
                )
                return (
                  <li key={l.key} className="border-b border-divider last:border-b-0">
                    {l.designerId !== null ? (
                      <button
                        type="button"
                        onClick={() => onSelect(l.designerId!)}
                        title={`Show designer ${l.designerId}`}
                        className={`flex w-full gap-2 px-2 py-1.5 text-left text-[0.8125rem] leading-[1.125rem] hover:bg-panel ${selected === l.designerId ? 'bg-blue-soft' : ''}`}
                      >
                        {body}
                      </button>
                    ) : (
                      <p className="flex gap-2 px-2 py-1.5 text-[0.8125rem] leading-[1.125rem]">{body}</p>
                    )}
                  </li>
                )
              })}
            </ol>
          )}
        </>
      )}
    </section>
  )
}
