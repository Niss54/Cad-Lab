import { useState, type KeyboardEvent, type ReactNode, type Ref } from 'react'
import { apiUrl } from '../api'
import type { Designer, Status } from '../run'
import { IconCheck, IconPartGlyph, IconPencil, IconSweep, IconWrench, IconXCircle } from './icons'

const ICON: Record<Status, ReactNode> = {
  generating: <IconPencil size={15} className="text-secondary" />,
  sweeping: <IconSweep size={15} className="text-blue-text" />,
  fixing: <IconWrench size={15} className="text-warning" />,
  passed: <IconCheck size={15} className="text-success" />,
  dead: <IconXCircle size={15} className="text-muted" />,
}

// the first check the designer's latest report says no to, in a word or two
const FAILS: [string, string][] = [
  ['valid_solid', 'valid solid'],
  ['bed_ok', 'bed size'],
  ['ports_blocked', 'ports'],
  ['supported', 'support'],
  ['retained', 'holding'],
  ['stable', 'stability'],
  ['printable', 'printability'],
]
function firstFail(d: Designer): string | null {
  const r = d.last?.report
  if (!r) return null
  for (const [key, word] of FAILS) {
    const v = r[key]
    if (v === false || (key === 'ports_blocked' && Array.isArray(v) && v.length > 0)) return word
  }
  return null
}

// writing, sweeping 52/64, fixing · iteration 2, passed, dead · fails: overhang
function words(d: Designer): string {
  if (d.status === 'generating') return 'writing'
  if (d.status === 'sweeping') return d.total ? `sweeping ${d.evaluated}/${d.total}` : 'sweeping'
  if (d.status === 'fixing') return `fixing · iteration ${d.iteration}`
  if (d.status === 'passed') return 'passed'
  const fail = firstFail(d)
  return fail ? `dead · fails: ${fail}` : 'dead'
}

interface Props {
  d: Designer
  selected: boolean
  onSelect: () => void
  onKey: (e: KeyboardEvent<HTMLButtonElement>) => void
  // the checker's render for this designer's latest design, when the server has it
  png: string | null
  tileRef: Ref<HTMLButtonElement>
  // fixes tried on this designer's design so far
  fixes?: number
}

export default function DesignTile({ d, selected, onSelect, onKey, png, tileRef, fixes = 0 }: Props) {
  const [broken, setBroken] = useState<string | null>(null)
  const passed = d.status === 'passed'
  // the loop's hints read "slot base: a solid block with one slot...": the tile shows the name, the tooltip all of it
  const name = d.hint.split(':')[0].trim() || `Design d${String(d.id).padStart(2, '0')}`
  const pct = d.total ? Math.min(100, (d.evaluated / d.total) * 100) : 0
  const status = words(d)
  return (
    <button
      ref={tileRef}
      type="button"
      onClick={onSelect}
      onKeyDown={onKey}
      aria-pressed={selected}
      aria-label={`${String(d.id).padStart(2, '0')} ${name}: ${status}`}
      title={`${d.hint || name} (designer ${d.id})${d.failure ? `\n${d.failure}` : ''}`}
      className={[
        'relative flex h-[5.25rem] w-[12rem] shrink-0 flex-col gap-1 rounded-[4px] bg-surface px-2 py-1.5 text-left',
        selected ? 'border-2 border-blue px-[7px] py-[5px]' : 'border border-field-border hover:border-secondary',
        passed ? 'just-passed' : '',
      ].join(' ')}
    >
      <span className="flex w-full min-w-0 items-baseline gap-1.5 text-[0.8125rem] leading-[1.125rem]">
        {/* the designer's own number, the same one the scene list shows as d03 */}
        <span className="num shrink-0 text-secondary">{String(d.id).padStart(2, '0')}</span>
        <span className={`truncate font-medium ${d.status === 'dead' ? 'text-secondary' : 'text-ink'}`}>{name}</span>
        {/* in the row with the name, so a long name is cut short instead of running under the badge */}
        {fixes > 0 && (
          <span className="num -mr-1 ml-auto shrink-0 rounded-[4px] bg-blue-soft px-1 text-[0.6875rem] leading-4 font-medium text-blue-text">
            {fixes} {fixes === 1 ? 'fix' : 'fixes'} tried
          </span>
        )}
      </span>
      <span className="flex min-h-0 w-full flex-1 items-center gap-2">
        <span className="grid size-[3.25rem] shrink-0 place-items-center overflow-hidden rounded-[4px] border border-divider bg-canvas">
          {png && broken !== png ? (
            <img src={apiUrl(png)} alt="" loading="lazy" onError={() => setBroken(png)} className="size-full object-contain" />
          ) : (
            <IconPartGlyph size={24} className="text-muted" />
          )}
        </span>
        <span className="flex min-w-0 flex-1 flex-col gap-1">
          <span className="flex min-w-0 items-center gap-1 text-[0.75rem] leading-4">
            <span className="shrink-0">{ICON[d.status]}</span>
            {/* two lines, so "dead · fails: support" keeps the word that says why */}
            <span className={`num line-clamp-2 ${passed ? 'font-semibold text-success' : d.status === 'dead' ? 'text-secondary' : 'text-ink'}`}>{status}</span>
          </span>
          <span className="h-1 w-full overflow-hidden rounded-full bg-divider" aria-hidden>
            <span className={`block h-full rounded-full ${passed ? 'bg-success' : 'bg-blue'}`} style={{ width: `${pct}%` }} />
          </span>
        </span>
      </span>
    </button>
  )
}
