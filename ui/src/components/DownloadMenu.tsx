import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { apiUrl } from '../api'
import { IconChevron, IconDownload } from './icons'

// the selected design's files: its check report, its design file (the grammar JSON), its dimensions, and for a
// passed design the STL and the print files; a reviewed design offers its fixed version instead

interface Props {
  apiBase: string
  // the checked design to download from; null while the selected designer has none yet
  designId: string | null
  passed: boolean
  // the STL link, or why there isn't one (the same reason Export STL gives)
  stl: { href: string; name: string } | { reason: string }
  // a review's best design, when that is what's shown
  review?: { id: string; template: unknown | null; stlUrl: string | null } | null
}

const item = 'flex w-full items-center justify-between gap-3 rounded-[4px] px-2 py-1.5 text-left text-[0.8125rem]'

function Link({ href, name, children, note, onPick }: { href: string; name?: string; children: ReactNode; note?: string; onPick?: () => void }) {
  return (
    <a href={href} download={name ?? ''} onClick={onPick} role="menuitem" className={`${item} text-ink hover:bg-panel`}>
      <span>{children}</span>
      {note && <span className="text-[0.75rem] text-secondary">{note}</span>}
    </a>
  )
}

function Off({ children, why }: { children: ReactNode; why: string }) {
  return (
    <span className={`${item} cursor-not-allowed text-muted`} aria-disabled="true" title={why}>
      <span>{children}</span>
      <span className="truncate text-[0.75rem]">{why}</span>
    </span>
  )
}

export default function DownloadMenu({ apiBase, designId, passed, stl, review }: Props) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const menu = useRef<HTMLDivElement>(null)
  const base = apiBase.replace(/\/$/, '')
  // the fixed design's grammar JSON comes straight from the review result
  const fixedJson = useMemo(() => {
    if (!review?.template) return null
    return URL.createObjectURL(new Blob([JSON.stringify(review.template, null, 2)], { type: 'application/json' }))
  }, [review?.template])
  useEffect(() => () => (fixedJson ? URL.revokeObjectURL(fixedJson) : undefined), [fixedJson])

  // close on a click outside or Escape
  useEffect(() => {
    if (!open) return
    // opened near the bottom of its pane the menu would hang below the fold: bring all of it into view
    menu.current?.scrollIntoView({ block: 'nearest' })
    const onDown = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    window.addEventListener('mousedown', onDown)
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('mousedown', onDown)
      window.removeEventListener('keydown', onKey)
    }
  }, [open])

  const pick = () => window.setTimeout(() => setOpen(false), 0)
  const nothing = !designId && !review
  // a design file's address on the API, or its bundled copy during a replay
  const d = (file: string) => (designId ? apiUrl(`/designs/${encodeURIComponent(designId)}/${file}`, base) : '')
  return (
    <div ref={box} className="relative self-start">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        aria-haspopup="menu"
        disabled={nothing}
        title={nothing ? 'Pick a proposal that has been checked' : undefined}
        className="ctl flex h-8 items-center gap-1.5 px-2.5 font-medium"
      >
        <IconDownload size={16} />
        Download
        <IconChevron open />
      </button>
      {open && (
        <div
          ref={menu}
          role="menu"
          aria-label="Download"
          className="absolute left-0 z-30 mt-1 flex w-[19rem] max-w-[calc(100vw-2rem)] flex-col rounded-[4px] border border-divider bg-surface p-1"
          style={{ boxShadow: 'var(--popover-shadow)' }}
        >
          {review ? (
            <>
              {fixedJson ? (
                <Link onPick={pick} href={fixedJson} name={`${review.id}_fixed_design.json`} note="re-open in Review">
                  Fixed design (JSON)
                </Link>
              ) : (
                <Off why="no fix improved it">Fixed design (JSON)</Off>
              )}
              {review.stlUrl ? <Link onPick={pick} href={apiUrl(review.stlUrl, base)} name={`${review.id}.stl`}>Fixed design (STL)</Link> : <Off why="No STL for this review">Fixed design (STL)</Off>}
              {review.template ? (
                <Link onPick={pick} href={apiUrl(`/reviews/${encodeURIComponent(review.id)}/step`, base)} name={`${review.id}.step`} note="for any CAD program">
                  Fixed design (STEP)
                </Link>
              ) : (
                <Off why="no fix improved it">Fixed design (STEP)</Off>
              )}
            </>
          ) : designId ? (
            <>
              <Link onPick={pick} href={d('report.json')} note="checks, params, twin, run">
                Check report (JSON)
              </Link>
              <Link onPick={pick} href={d('template.json')} note="re-open in Review">
                Design file (JSON)
              </Link>
              <Link onPick={pick} href={d('dims.csv')} note="params, size, tilt">
                Dimensions (CSV)
              </Link>
              <span className="my-1 h-px bg-divider" aria-hidden />
              <Link onPick={pick} href={d('step')} note="for any CAD program">
                STEP
              </Link>
              {'href' in stl ? <Link onPick={pick} href={stl.href} name={stl.name}>STL</Link> : <Off why={stl.reason}>STL</Off>}
              {passed ? (
                <>
                  <Link onPick={pick} href={d('print.stl')} note="placed on the bed">
                    Print file (STL)
                  </Link>
                  <Link onPick={pick} href={d('print.3mf')}>Print file (3MF)</Link>
                  <Link onPick={pick} href={d('print.md')} note="how to print it">
                    PRINT.md
                  </Link>
                </>
              ) : (
                <Off why="made for passing designs">Print files</Off>
              )}
            </>
          ) : null}
        </div>
      )}
    </div>
  )
}
