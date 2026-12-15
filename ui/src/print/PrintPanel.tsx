import { useEffect, useState, type ReactNode } from 'react'
import { DEFAULT_API_BASE, getPrintReport, printFileUrl, type PrintReport, type PrintTarget } from './printApi'

// Print checks for one passed design (designId) or a review's best design (reviewId), from GET .../print.
// Every number comes from the API's report; nothing here is estimated.

interface Props {
  apiBase?: string
  designId?: string
  reviewId?: string
}

type Mark = 'pass' | 'fail' | 'info'

const pct = (x: number) => `${(x * 100).toFixed(1)}%`
// a device built from the numbers in the person's request: its name says so, and no port position was guessed for it
const typedTwin = (r: PrintReport) => r.twin_id?.startsWith('tmp_') === true || /from your numbers/i.test(r.twin_name ?? '')
// a real body size with a guessed port position; reports from before twin_accuracy are read by the twin's name
const estimatedTwin = (r: PrintReport) =>
  !typedTwin(r) && (r.twin_accuracy ? r.twin_accuracy === 'estimated' : !r.placeholder_twin && /estimated/i.test(r.twin_name ?? ''))
const mm = (v: number[]) => v.map((x) => (Number.isInteger(x) ? `${x}` : x.toFixed(1))).join(' x ')

function Icon({ mark }: { mark: Mark }) {
  if (mark === 'info') {
    return (
      <svg viewBox="0 0 16 16" className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden="true">
        <circle cx="8" cy="8" r="3" fill="currentColor" />
      </svg>
    )
  }
  const pass = mark === 'pass'
  return (
    <svg viewBox="0 0 16 16" className={`mt-0.5 size-4 shrink-0 ${pass ? 'text-success' : 'text-error'}`} aria-hidden="true">
      <path
        d={pass ? 'M3 8.5l3.2 3L13 4.5' : 'M4 4l8 8M12 4l-8 8'}
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

function Row({ mark, label, detail }: { mark: Mark; label: ReactNode; detail?: ReactNode }) {
  return (
    <li className="flex gap-2 py-1.5">
      <Icon mark={mark} />
      <span className="sr-only">{mark === 'pass' ? 'Passed:' : mark === 'fail' ? 'Failed:' : ''}</span>
      <div className="min-w-0">
        <p className="text-sm text-ink">{label}</p>
        {detail && <p className="text-[13px] text-secondary">{detail}</p>}
      </div>
    </li>
  )
}

function Checklist({ r }: { r: PrintReport }) {
  const closed = r.watertight && r.is_volume
  return (
    <ul className="divide-y divide-divider">
      <Row
        mark={closed ? 'pass' : 'fail'}
        label="Watertight"
        detail={!r.watertight ? `${r.open_edges} edges belong to only one face` : !r.is_volume ? 'closed, but not a clean solid' : undefined}
      />
      <Row mark={r.bodies === 1 ? 'pass' : 'fail'} label="One body" detail={r.bodies === 1 ? undefined : `${r.bodies} separate pieces`} />
      <Row
        mark={r.fits_bed ? 'pass' : 'fail'}
        label={`Fits the ${mm(r.bed_mm)} bed`}
        detail={`Part ${mm(r.bbox_mm)} mm, ${r.bed_margin_mm} mm kept free on each side${r.limits_from === 'defaults' ? ' (default bed)' : ''}`}
      />
      <Row
        mark={r.bed_contact_ok ? 'pass' : 'fail'}
        label={`First layer contact (${Math.round(r.bed_contact_mm2).toLocaleString()} mm²)`}
        detail={r.bed_contact_ok ? undefined : `needs at least ${r.min_bed_contact_mm2} mm²`}
      />
      <Row
        mark={r.needs_supports ? 'fail' : 'pass'}
        label={r.needs_supports ? 'Needs supports' : 'No supports needed'}
        detail={`Overhang ${pct(r.overhang_frac)} vs limit ${(r.max_overhang_frac * 100).toFixed(0)}%`}
      />
      <Row
        mark="info"
        label={`Material: ${r.grams.toFixed(1)} g ${r.material}`}
        detail={
          r.grams_est !== null
            ? `printed solid; the checker estimated ${r.grams_est.toFixed(1)} g${r.grams_agree ? ' (within 5%)' : ' (more than 5% apart)'}`
            : 'printed solid'
        }
      />
      {r.slicer === 'sliced' && (
        <Row
          mark="info"
          label={`Slicer estimate: ${r.slicer_time ?? 'no time given'}, ${r.slicer_grams !== null ? `${r.slicer_grams} g` : 'no grams given'}`}
          detail={`${r.slicer_version ?? 'slicer'}, ${r.slicer_settings?.fill_density ?? ''} infill`}
        />
      )}
    </ul>
  )
}

export default function PrintPanel({ apiBase = DEFAULT_API_BASE, designId, reviewId }: Props) {
  const [report, setReport] = useState<PrintReport | null>(null)
  const [error, setError] = useState<string | null>(null)
  const base = apiBase.replace(/\/$/, '')
  const target: PrintTarget = { designId, reviewId }
  const hasTarget = Boolean(designId || reviewId)

  useEffect(() => {
    setReport(null)
    setError(null)
    if (!designId && !reviewId) return
    let stopped = false
    getPrintReport(base, { designId, reviewId })
      .then((r) => {
        if (!stopped) setReport(r)
      })
      .catch((e: Error) => {
        if (!stopped) setError(e.message)
      })
    return () => {
      stopped = true
    }
  }, [base, designId, reviewId])

  if (!hasTarget) return null
  return (
    <section aria-label="Print" className="flex flex-col gap-2 text-sm text-ink">
      <h3 className="text-sm font-semibold text-ink">Print</h3>
      {error && <p className="text-[13px] text-secondary">{error}</p>}
      {!error && !report && <p className="text-[13px] text-secondary">Checking the mesh for printing…</p>}
      {report && (
        <>
          <p
            role="status"
            className={`rounded-[4px] border px-2 py-1.5 text-sm font-semibold ${
              report.print_ready ? 'border-success/40 bg-success/10 text-success' : 'border-error/40 bg-error/10 text-error'
            }`}
          >
            {report.print_ready ? 'Print-ready' : `Not print-ready: ${report.reasons[0] ?? 'see the checks below'}`}
          </p>
          {report.placeholder_twin && (
            <p className="rounded-[4px] border border-warning/40 bg-warning/10 px-2 py-1.5 text-[13px] font-medium text-warning">
              Made for an approximate device twin: don't print yet
            </p>
          )}
          {!report.placeholder_twin && estimatedTwin(report) && (
            <p className="rounded-[4px] border border-warning/40 bg-warning/10 px-2 py-1.5 text-[13px] font-medium text-warning">
              Check before printing: the USB-C position on this device twin was estimated, not measured. Confirm the port is clear on the real
              screen first.
            </p>
          )}
          {!report.placeholder_twin && !estimatedTwin(report) && report.twin_newer_than_design && (
            <p className="rounded-[4px] border border-warning/40 bg-warning/10 px-2 py-1.5 text-[13px] font-medium text-warning">
              Made before the current device twin was saved: run it again before printing
            </p>
          )}
          <Checklist r={report} />
          <div className="flex flex-wrap gap-2 pt-1">
            <a
              href={printFileUrl(base, target, 'stl')}
              download
              className="rounded-[4px] border border-field-border bg-surface px-3 py-1.5 text-[13px] font-medium text-ink hover:bg-panel"
            >
              Download STL
            </a>
            {report.three_mf && (
              <a
                href={printFileUrl(base, target, '3mf')}
                download
                className="rounded-[4px] border border-field-border bg-surface px-3 py-1.5 text-[13px] font-medium text-ink hover:bg-panel"
              >
                Download 3MF
              </a>
            )}
          </div>
          {report.twin_name && (
            <p className="text-[13px] text-secondary" title={estimatedTwin(report) ? 'USB-C position estimated, not measured' : undefined}>
              Twin used: {report.twin_name}
              {typedTwin(report) ? ' · from your numbers' : report.placeholder_twin || estimatedTwin(report) ? ' · approximate' : ''}
            </p>
          )}
        </>
      )}
    </section>
  )
}
