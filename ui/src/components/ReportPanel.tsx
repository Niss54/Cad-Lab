import { useState, type ReactNode } from 'react'
import { describeChange, type Designer } from '../run'
import { NO_DEVICE, type CheckReport, type ConstraintSheet, type DesignTemplate, type SizeMatch } from '../types'
import type { Repair } from '../useTelemetryHistory'
import { IconCheck, IconChevron, IconCross, IconDash, IconFit, IconLayers, IconPort, IconRuler, IconSheet, IconStability } from './icons'

const num = (v: number, digits = 2) => (Number.isInteger(v) ? v.toLocaleString('en-US') : v.toLocaleString('en-US', { maximumFractionDigits: digits }))

type Kind = 'bool' | 'num' | 'ports' | 'size'
interface Field {
  key: string
  label: string
  kind: Kind
  unit?: string
  digits?: number
  // the check is about the device, so it has no answer for a part that fits none
  device?: boolean
}

// the categories and the CheckReport fields in each; anything else the backend sends lands in "Other"
const CATEGORIES: { id: string; label: string; icon: ReactNode; words: string[]; fields: Field[] }[] = [
  {
    id: 'fit',
    label: 'Fit',
    icon: <IconFit size={17} />,
    words: ['valid', 'solid', 'bed', 'collision', 'clearance', 'fit', 'size'],
    fields: [
      { key: 'valid_solid', label: 'Valid solid', kind: 'bool' },
      { key: 'bed_ok', label: 'Fits the print bed', kind: 'bool' },
      { key: 'size_ok', label: 'Has the sizes asked for', kind: 'bool' },
      { key: 'collision_mm3', label: 'Collision with the device', kind: 'num', unit: 'mm³', digits: 1, device: true },
      { key: 'min_clearance_mm', label: 'Clearance to the device', kind: 'num', unit: 'mm', digits: 2, device: true },
      { key: 'bbox_mm', label: 'Size', kind: 'size', unit: 'mm' },
    ],
  },
  { id: 'ports', label: 'Ports', icon: <IconPort size={17} />, words: ['port'], fields: [{ key: 'ports_blocked', label: 'Ports kept open', kind: 'ports', device: true }] },
  {
    id: 'stability',
    label: 'Stability',
    icon: <IconStability size={17} />,
    words: ['stab', 'support', 'retain', 'hold', 'tilt', 'orientation', 'mass', 'tip'],
    fields: [
      { key: 'stable', label: 'Stable', kind: 'bool' },
      { key: 'supported', label: 'Device supported', kind: 'bool', device: true },
      { key: 'retained', label: 'Holds the device', kind: 'bool', device: true },
      { key: 'tilt_deg', label: 'Tilt to the desk', kind: 'num', unit: '°', digits: 1, device: true },
    ],
  },
  {
    id: 'print',
    label: 'Printability',
    icon: <IconLayers size={17} />,
    words: ['overhang', 'print', 'gram', 'volume', 'material'],
    fields: [
      { key: 'printable', label: 'Printable', kind: 'bool' },
      { key: 'overhang_frac', label: 'Overhang', kind: 'num', digits: 3 },
      { key: 'grams_est', label: 'Material', kind: 'num', unit: 'g', digits: 1 },
      { key: 'volume_mm3', label: 'Volume', kind: 'num', unit: 'mm³', digits: 0 },
    ],
  },
]
// fields that describe the report rather than check something; they show in the full report
const META = new Set(['design_id', 'sample_id', 'params', 'passed', 'reasons', 'score'])
// sizes_match has a row of its own ("Matches your sizes")
const KNOWN = new Set([...META, 'sizes_match', ...CATEGORIES.flatMap((c) => c.fields.map((f) => f.key))])

type State = 'pass' | 'fail' | 'measured' | 'none' | 'na'
const STATE: Record<State, { word: string; icon: ReactNode; cls: string }> = {
  pass: { word: 'Pass', icon: <IconCheck size={17} className="text-success" />, cls: 'text-success' },
  fail: { word: 'Fail', icon: <IconCross size={17} className="text-error" />, cls: 'text-error' },
  measured: { word: 'Measured', icon: <IconRuler size={17} className="text-secondary" />, cls: 'text-secondary' },
  none: { word: 'Not checked', icon: <IconDash size={17} className="text-muted" />, cls: 'text-muted' },
  // a device check on a part that fits no device
  na: { word: 'Not applicable', icon: <IconDash size={17} className="text-muted" />, cls: 'text-muted' },
}

// a boolean answer from the report, if there is one (an empty ports_blocked list means every port is clear)
function answer(r: CheckReport, f: Field): boolean | null {
  const v = r[f.key]
  if (f.kind === 'bool') return typeof v === 'boolean' ? v : null
  if (f.kind === 'ports') return Array.isArray(v) ? v.length === 0 : null
  return null
}

// Fail if any yes/no is no, Pass if every one is yes, Measured when only numbers came back, else Not checked.
// With no device the device checks don't count, and a group made only of them is Not applicable
function stateOf(r: CheckReport | null, all: Field[], noDevice = false): State {
  const fields = noDevice ? all.filter((f) => !f.device) : all
  if (!fields.length && all.length) return 'na'
  if (!r) return 'none'
  const answers = fields.map((f) => answer(r, f)).filter((a): a is boolean => a !== null)
  if (answers.includes(false)) return 'fail'
  if (answers.length) return 'pass'
  return fields.some((f) => r[f.key] !== null && r[f.key] !== undefined) ? 'measured' : 'none'
}

function valueOf(r: CheckReport, f: Field, sheet: ConstraintSheet | null): ReactNode {
  if (f.device && sheet?.device_id === NO_DEVICE) return <span className="text-muted">Not applicable</span>
  const v = r[f.key]
  if (v === null || v === undefined) return <span className="text-muted">Not checked</span>
  if (f.kind === 'bool') return <span className={v ? 'text-success' : 'text-error'}>{v ? 'Pass' : 'Fail'}</span>
  if (f.kind === 'ports') {
    const list = v as string[]
    return list.length ? <span className="text-error">Blocked: {list.join(', ')}</span> : <span className="text-success">Clear</span>
  }
  if (f.kind === 'size') {
    // the outer sizes the request named, next to what the part measures
    const overall = (sheet?.sizes ?? []).filter((x) => x.kind === 'overall').map((x) => x.mm)
    const want = overall.length ? overall : sheet?.part_size_mm
    return (
      <span className="num">
        {(v as number[]).map((x) => num(x, 1)).join(' × ')} mm
        {want && want.length > 0 && <span className="text-secondary"> (asked {want.map((x) => num(x, 1)).join(' × ')} mm)</span>}
      </span>
    )
  }
  if (typeof v !== 'number') return <span className="num">{JSON.stringify(v)}</span>
  const asked = f.key === 'tilt_deg' ? sheet?.orientation.tilt_deg : null
  const max = f.key === 'overhang_frac' ? sheet?.max_overhang_frac : null
  return (
    <span className="num">
      {num(v, f.digits)}
      {f.unit && ` ${f.unit}`}
      {asked !== null && asked !== undefined && <span className="text-secondary"> (asked {num(asked, 1)}°)</span>}
      {max !== null && max !== undefined && <span className="text-secondary"> (max {num(max, 3)})</span>}
    </span>
  )
}

const mentions = (text: string, words: string[]) => words.some((w) => text.toLowerCase().includes(w))

interface RowProps {
  label: string
  icon: ReactNode
  state: State
  word?: string
  children: ReactNode
}

function CategoryRow({ label, icon, state, word, children }: RowProps) {
  const [open, setOpen] = useState(false)
  const s = STATE[state]
  return (
    <li className="border-b border-divider last:border-b-0">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="check-row flex w-full items-center gap-2 py-2 text-left text-[0.875rem]">
        <span className="shrink-0 text-secondary">{icon}</span>
        <span className="flex-1 font-medium">{label}</span>
        {s.icon}
        <span className={`max-w-[9rem] truncate text-[0.8125rem] font-semibold ${s.cls}`} title={word ?? s.word}>
          {word ?? s.word}
        </span>
        <IconChevron open={open} className="text-secondary" />
      </button>
      {open && <div className="flex flex-col gap-1 pb-2.5 pl-7">{children}</div>}
    </li>
  )
}

// "Matches your sizes": every size the request gives, measured on the built part (checks/sizes.py), within 2 mm
// or 3%. Not applicable when the request gives no size
function SizesRow({ r, sheet }: { r: CheckReport | null; sheet: ConstraintSheet | null }) {
  const asked = sheet?.sizes ?? []
  const matches = (r?.sizes_match ?? null) as SizeMatch[] | null
  const state: State = !asked.length ? 'na' : !matches ? 'none' : matches.every((m) => m.ok) ? 'pass' : 'fail'
  return (
    <CategoryRow label="Matches your sizes" icon={<IconRuler size={17} />} state={state}>
      {!asked.length ? (
        <p className="text-[0.8125rem] text-secondary">The request gives no sizes, so there is nothing to match.</p>
      ) : matches ? (
        matches.map((m, i) => (
          <p key={i} className="flex justify-between gap-3 text-[0.8125rem]" title={`${m.kind}: within 2 mm or 3%`}>
            <span className="text-secondary">
              {m.what} <span className="num">{num(m.asked_mm, 1)} mm</span>
            </span>
            <span className={`text-right ${m.ok ? 'text-success' : 'text-error'}`}>
              {m.got_mm === null ? m.feature : <><span className="num">{num(m.got_mm, 1)} mm</span>, {m.feature}</>}
            </span>
          </p>
        ))
      ) : (
        asked.map((a, i) => (
          <p key={i} className="flex justify-between gap-3 text-[0.8125rem]">
            <span className="text-secondary">
              {a.what} <span className="num">{num(a.mm, 1)} mm</span>
            </span>
            <span className="text-muted">Not checked</span>
          </p>
        ))
      )}
    </CategoryRow>
  )
}

// a designer's repair rounds that touched this category: what was tried and whether the loop kept it
function History({ rounds }: { rounds: Repair[] }) {
  if (!rounds.length) return null
  return (
    <div className="mt-1 flex flex-col gap-1">
      <p className="text-[0.8125rem] font-semibold text-secondary">Repairs</p>
      {rounds.map((r) => (
        <p key={r.iteration} className="text-[0.8125rem]">
          <span className="num text-secondary">iteration {r.iteration}:</span> {r.recs.map((rec) => describeChange(rec.change)).join('; ')}{' '}
          <span className={r.kept === null ? 'text-secondary' : r.kept ? 'text-success' : 'text-error'}>
            {r.kept === null ? '(trying)' : r.kept ? '(kept)' : '(not kept)'}
          </span>
        </p>
      ))}
    </div>
  )
}

// the designer's latest recommendations and what came of them
function Recommendations({ d }: { d: Designer }) {
  if (!d.recs) return null
  const { iteration, set } = d.recs
  const result = d.last?.iteration === iteration ? d.last : null
  return (
    <div className="flex flex-col gap-2">
      <h3 className="text-[0.875rem] font-semibold">
        Qwen's recommendations, iteration <span className="num">{iteration}</span>
      </h3>
      <p className="text-[0.8125rem] text-secondary">{set.summary}</p>
      {/* best first, as the recommender ranked them */}
      <ol className="flex list-decimal flex-col gap-2 pl-5 text-[0.8125rem]">
        {set.recommendations.map((rec, i) => (
          <li key={i}>
            <p>{rec.issue}</p>
            <p className="num text-blue-text">{describeChange(rec.change)}</p>
            <p className="text-secondary">
              {rec.kind.replace('_', ' ')}, from {rec.evidence.replace(':', ' ')}
            </p>
          </li>
        ))}
      </ol>
      <p className={`text-[0.8125rem] font-semibold ${result ? (result.kept ? 'text-success' : 'text-error') : 'text-secondary'}`}>
        {!result
          ? 'Trying these changes…'
          : result.kept
            ? 'Kept: a change made the design better.'
            : 'Rejected: none of these changes made it better.'}
      </p>
    </div>
  )
}

function FullReport({ r, template }: { r: CheckReport; template: DesignTemplate | null }) {
  const units = Object.fromEntries((template?.params ?? []).map((p) => [p.name, p.unit === 'deg' ? '°' : 'mm']))
  const keys = Object.keys(r).filter((k) => k !== 'params' && k !== 'reasons')
  return (
    <div className="flex flex-col gap-3">
      <dl className="flex flex-col text-[0.8125rem]">
        {keys.map((k) => (
          <div key={k} className="flex items-baseline justify-between gap-3 border-b border-divider py-1">
            <dt className="text-secondary">{k}</dt>
            <dd className="num min-w-0 truncate text-right" title={JSON.stringify(r[k])}>
              {r[k] === null ? <span className="text-muted">null</span> : typeof r[k] === 'string' ? (r[k] as string) : JSON.stringify(r[k])}
            </dd>
          </div>
        ))}
      </dl>
      <div>
        <h4 className="mb-1 text-[0.8125rem] font-semibold">Parameters</h4>
        <ul className="flex flex-wrap gap-x-3 gap-y-1 text-[0.8125rem]">
          {Object.entries(r.params).map(([name, v]) => (
            <li key={name}>
              <span className="text-secondary">{name}</span> <span className="num">{num(v, 2)}</span>
              <span className="text-secondary">{units[name] ?? ''}</span>
            </li>
          ))}
        </ul>
      </div>
      <div>
        <h4 className="mb-1 text-[0.8125rem] font-semibold">Reasons</h4>
        {r.reasons.length ? (
          <ul className="list-disc pl-5 text-[0.8125rem] text-error">
            {r.reasons.map((reason, i) => (
              <li key={i}>{reason}</li>
            ))}
          </ul>
        ) : (
          <p className="text-[0.8125rem] text-secondary">None. Every check that ran passed.</p>
        )}
      </div>
    </div>
  )
}

interface Props {
  report: CheckReport | null
  template: DesignTemplate | null
  // e.g. "Checks" for a winner, or a best-so-far note while it's still being fixed
  heading: string
  designer: Designer | null
  sheet: ConstraintSheet | null
  // the selected designer's repair rounds, from the run's events
  repairs: Repair[]
  // what to say when there's no report, e.g. while a reviewed design is shown
  emptyNote?: string
}

export default function ReportPanel({ report, template, heading, designer, sheet, repairs, emptyNote }: Props) {
  const [full, setFull] = useState(false)
  const r = report
  // the part fits no device: its device checks read "Not applicable" and can't make a group pass
  const noDevice = sheet?.device_id === NO_DEVICE
  const other = r ? Object.keys(r).filter((k) => !KNOWN.has(k)) : []

  return (
    <section aria-label="Checks" className="flex flex-col gap-2">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="pane-title">{heading}</h2>
        {r?.score !== null && r?.score !== undefined && (
          <p className="text-[0.8125rem] text-secondary">
            score <span className="num text-ink">{num(r.score, 2)}</span>
          </p>
        )}
      </div>
      {r ? (
        // the checker's own verdict, never worked out here
        <p role="status" className={`flex items-center gap-1.5 text-[0.8125rem] font-semibold ${r.passed ? 'text-success' : 'text-error'}`}>
          {r.passed ? <IconCheck size={16} /> : <IconCross size={16} />}
          {r.passed ? 'Passed every check that ran' : 'Did not pass'}
        </p>
      ) : (
        <p className="text-[0.8125rem] text-secondary">{designer ? 'No check report yet for this designer.' : (emptyNote ?? 'Pick a proposal to see its checks.')}</p>
      )}
      <ul>
        <SizesRow r={r} sheet={sheet} />
        {CATEGORIES.map((c) => {
          const state = stateOf(r, c.fields, noDevice)
          const blocked = c.id === 'ports' && !noDevice && r && Array.isArray(r.ports_blocked) ? (r.ports_blocked as string[]) : null
          const word = blocked ? (blocked.length ? `Blocked: ${blocked.join(', ')}` : 'Clear') : undefined
          const shown = r ? c.fields.filter((f) => f.key in r) : []
          return (
            <CategoryRow key={c.id} label={c.label} icon={c.icon} state={state} word={word}>
              {r ? (
                <>
                  {shown.map((f) => (
                    <p key={f.key} className="flex justify-between gap-3 text-[0.8125rem]" title={`CheckReport.${f.key}`}>
                      <span className="text-secondary">{f.label}</span>
                      <span className="text-right">{valueOf(r, f, sheet)}</span>
                    </p>
                  ))}
                  {r.reasons
                    .filter((x) => mentions(x, c.words))
                    .map((x, i) => (
                      <p key={i} className="text-[0.8125rem] text-error">
                        {x}
                      </p>
                    ))}
                  <History rounds={repairs.filter((rd) => rd.recs.some((rec) => mentions(`${rec.evidence} ${rec.issue}`, c.words)))} />
                </>
              ) : (
                <p className="text-[0.8125rem] text-secondary">{state === 'na' ? 'This part fits no device.' : 'No report yet.'}</p>
              )}
            </CategoryRow>
          )
        })}
        {r && other.length > 0 && (
          <CategoryRow label="Other" icon={<IconSheet size={17} />} state={stateOf(r, other.map((k) => ({ key: k, label: k, kind: typeof r[k] === 'boolean' ? 'bool' : 'num' })))}>
            {other.map((k) => (
              <p key={k} className="flex justify-between gap-3 text-[0.8125rem]">
                <span className="text-secondary">{k}</span>
                <span className="num min-w-0 truncate text-right">{r[k] === null ? 'Not checked' : JSON.stringify(r[k])}</span>
              </p>
            ))}
          </CategoryRow>
        )}
      </ul>
      {designer && <Recommendations d={designer} />}
      {r && (
        <button type="button" onClick={() => setFull(!full)} aria-expanded={full} className="flex items-center gap-1 self-start text-[0.8125rem] font-medium text-blue-text hover:underline">
          <IconChevron open={full} />
          {full ? 'Hide the full report' : 'Show the full report'}
        </button>
      )}
      {r && full && <FullReport r={r} template={template} />}
    </section>
  )
}
