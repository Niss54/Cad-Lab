import { useRef, type KeyboardEvent, type WheelEvent } from 'react'
import { sortedDesigners, type RunState } from '../run'
import DesignTile from './DesignTile'

interface Props {
  run: RunState
  // designer whose design, render and report are shown
  selected: number | null
  onSelect: (designerId: number) => void
  started: boolean
  // the checker's render for a designer's latest design, when the server has one
  pngFor: (designerId: number) => string | null
  // how many fixes a designer's iterations have tried, for the tile's badge
  fixesFor?: (designerId: number) => number
}

// a mouse wheel scrolls the strip sideways, so every tile is reachable without a trackpad
function sideways(e: WheelEvent<HTMLDivElement>) {
  const el = e.currentTarget
  if (Math.abs(e.deltaY) > Math.abs(e.deltaX) && el.scrollWidth > el.clientWidth) el.scrollLeft += e.deltaY
}

// the proposal strip under the viewport: one tile per designer, in the order they passed
export default function DesignGrid({ run, selected, onSelect, started, pngFor, fixesFor }: Props) {
  const designers = sortedDesigners(run)
  const passed = designers.filter((d) => d.status === 'passed').length
  const dead = designers.filter((d) => d.status === 'dead').length
  const tiles = useRef<(HTMLButtonElement | null)[]>([])

  // Left/Right move the selection along the strip
  const onKey = (i: number) => (e: KeyboardEvent<HTMLButtonElement>) => {
    const next = e.key === 'ArrowRight' ? i + 1 : e.key === 'ArrowLeft' ? i - 1 : -1
    if (next < 0 || next >= designers.length || (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft')) return
    e.preventDefault()
    onSelect(designers[next].id)
    tiles.current[next]?.focus()
  }

  return (
    <section aria-label="Proposals" className="flex h-full min-w-0 items-stretch gap-3 border-t border-divider bg-chrome pr-2 pl-4">
      <div className="flex w-[5.75rem] shrink-0 flex-col justify-center gap-0.5">
        <h2 className="pane-title">Proposals</h2>
        {designers.length > 0 && (
          <p className="num flex flex-col text-[0.75rem] leading-4 text-secondary">
            <span>{passed} passed</span>
            <span>{dead} dead</span>
            <span>{designers.length} total</span>
          </p>
        )}
      </div>
      {designers.length === 0 ? (
        <p className="flex items-center text-[0.8125rem] text-secondary">{started ? 'Waiting for the designers to start…' : 'Proposals show up here after Run.'}</p>
      ) : (
        <div onWheel={sideways} className="flex min-w-0 flex-1 items-center gap-2 overflow-x-auto py-1">
          {designers.map((d, i) => (
            <DesignTile
              key={d.id}
              d={d}
              selected={d.id === selected}
              onSelect={() => onSelect(d.id)}
              onKey={onKey(i)}
              png={pngFor(d.id)}
              fixes={fixesFor ? fixesFor(d.id) : 0}
              tileRef={(el) => {
                tiles.current[i] = el
              }}
            />
          ))}
        </div>
      )}
    </section>
  )
}
