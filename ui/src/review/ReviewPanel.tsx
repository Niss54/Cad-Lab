import { useEffect, useRef, useState, type ChangeEvent, type ReactNode } from 'react'
import { approximateNote, twinLabel } from '../components/FeatureTree'
import { IconCheck, IconChevron, IconCross, IconDash } from '../components/icons'
import { evalVal } from '../expr'
import type { DesignTemplate, Val } from '../types'
import {
  ApiError,
  DEFAULT_API_BASE,
  describeChange,
  getExamples,
  getTasks,
  getTwins,
  measureLine,
  postReview,
  type ReviewedFix,
  type ReviewExample,
  type ReviewResponse,
  type ReviewRound,
  type TaskOption,
  type TwinOption,
} from './reviewApi'

// review mode: a person brings an existing design; Qwen recommends fixes and the checker proves each one
const ROUNDS = 2

export interface DesignFiles {
  // paths on the API (prefix them with apiBase); null when the review has no such file
  stl_url: string | null
  png_url: string | null
  // the design those files were built from (at its default params) and the twin it was reviewed against
  template: unknown | null
  twin_id: string
}

interface Props {
  apiBase?: string
  // "View best design": hand the best patched design's files to the app's 3D viewer
  onShowDesign?: (files: DesignFiles) => void
  // the latest result (or null while none), for the print panel next to this one
  onResult?: (result: ReviewResponse | null) => void
  // a review runs Qwen and the checker on the GX10: it needs the GX10 online
  offline?: boolean
  // a part from someone's CAD file, handed over by the import dialog: loaded and reviewed straight away
  incoming?: { key: number; template: unknown; twinId: string; task: string; label: string } | null
  // Caliper Voice's mic and Read aloud, next to Run review, when voice is on
  voice?: (ctx: { result: ReviewResponse | null; canRun: boolean; run: () => void }) => ReactNode
}

// an uploaded part's template (an imported op) can be reviewed without a fit task: the API's default checks apply
const isImported = (text: string) => /"op"\s*:\s*"imported"/.test(text)

// the example the demo leads with, named from where it came from: a Qwen design from an E1 run (api/review.py EXAMPLES)
const LEAD = 'failed_collision'
const LABELS: Record<string, string> = { failed_collision: 'Real Qwen design: GX10 vertical stand, collides with the device' }
const exampleLabel = (ex: ReviewExample) => LABELS[ex.name] ?? `${ex.name}: ${ex.about}`

// arrows and mm³ for reading; every number stays as the backend wrote it
const pretty = (s: string) => s.replace(/->/g, '→').replace(/mm3\b/g, 'mm³')

const VERDICT: Record<string, { word: string; icon: ReactNode; cls: string }> = {
  proven_fix: { word: 'Proven fix', icon: <IconCheck size={16} />, cls: 'text-success' },
  improves: { word: 'Improves', icon: <IconCheck size={16} />, cls: 'text-blue-text' },
  no_gain: { word: 'No gain', icon: <IconDash size={16} />, cls: 'text-secondary' },
  bad_patch: { word: 'Bad patch', icon: <IconCross size={16} />, cls: 'text-error' },
}
const SOURCE = { pose: 'Pose', seat: 'Seat', bridge: 'Bridge', sweep: 'Sweep', qwen: 'Qwen', cut: 'Port cut' }

// the design a round started from: the reviewed design for round 1, then each round's carried-on fix
interface Start {
  template: DesignTemplate | null
  dev: number[] | null
}

// "Move the device up 70.9 mm" from the two poses' own numbers; null when it can't be said without guessing
function poseWords(change: ReviewedFix['change'], start: Start): string | null {
  const t = start.template
  const dev = start.dev
  if (change.action !== 'set_pose' || !t || !dev) return null
  const params = Object.fromEntries(t.params.map((p) => [p.name, p.default]))
  const delta = (clear: number) => {
    const env = { params, dev, clear }
    const ev = (vals: Val[]) => vals.map((v) => evalVal(v, env))
    const at0 = ev(t.device_pose.at)
    const r0 = ev(t.device_pose.rotate_deg)
    const at1 = Array.isArray(change.at) ? ev(change.at as Val[]) : at0
    const r1 = Array.isArray(change.rotate_deg) ? ev(change.rotate_deg as Val[]) : r0
    return [...at1.map((v, i) => v - at0[i]), ...r1.map((v, i) => v - r0[i])]
  }
  try {
    const a = delta(0)
    const b = delta(1)
    // a move that depends on the sheet's clearance isn't known here, so it isn't put in words
    if (a.some((v, i) => Math.abs(v - b[i]) > 1e-9)) return null
    const dirs = [
      ['right', 'left'],
      ['back', 'forward'],
      ['up', 'down'],
    ]
    const words: string[] = []
    a.slice(0, 3).forEach((d, i) => {
      if (Math.abs(d) >= 0.05) words.push(`${d > 0 ? dirs[i][0] : dirs[i][1]} ${Math.abs(d).toFixed(1)} mm`)
    })
    a.slice(3).forEach((d, i) => {
      if (Math.abs(d) >= 0.05) words.push(`turn it ${Math.abs(d).toFixed(1)}° about ${'XYZ'[i]}`)
    })
    return words.length ? `Move the device ${words.join(', ')}` : 'Leave the device where it is'
  } catch {
    return null
  }
}

const changeWords = (fix: ReviewedFix, start: Start) => {
  const text = poseWords(fix.change, start) ?? describeChange(fix.change)
  return text.charAt(0).toUpperCase() + text.slice(1)
}

const sameFix = (a: ReviewedFix | null, b: ReviewedFix) =>
  a !== null && a.issue === b.issue && JSON.stringify(a.change) === JSON.stringify(b.change)

function FixRow({ fix, applied, start }: { fix: ReviewedFix; applied: boolean; start: Start }) {
  const v = fix.skipped
    ? { word: 'Not swept', icon: <IconDash size={16} />, cls: 'text-muted' }
    : (VERDICT[fix.verdict] ?? { word: fix.verdict, icon: null, cls: 'text-secondary' })
  return (
    <li className="flex flex-col gap-1 border-t border-divider py-2.5 first:border-t-0">
      <div className="flex flex-wrap items-center gap-2">
        <span className="rounded-[4px] border border-field-border px-1.5 text-[0.75rem] leading-5 font-medium text-secondary" title="Who proposed this fix">
          {SOURCE[fix.source ?? 'qwen']}
        </span>
        <span
          className={`flex items-center gap-1 text-[0.8125rem] font-semibold ${v.cls}`}
          title={fix.skipped ? 'Not swept: the value is inside the range the first sweep already covered' : undefined}
        >
          {v.icon}
          {v.word}
        </span>
        {applied && <span className="text-[0.8125rem] text-success">· carried on</span>}
      </div>
      <p className="text-[0.875rem] font-medium text-ink">{changeWords(fix, start)}</p>
      {fix.before_after && <p className="num text-[0.8125rem] text-ink">{pretty(fix.before_after)}</p>}
      <p className="text-[0.8125rem] text-secondary">{fix.issue}</p>
      {fix.error && <p className="text-[0.8125rem] text-error">{fix.error}</p>}
      {fix.notes.length > 0 && <p className="text-[0.8125rem] text-muted">{fix.notes.join('; ')}</p>}
    </li>
  )
}

// a note under a round, closed until someone opens it
function Note({ title, text }: { title: string; text: string }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="mt-2">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="flex items-center gap-1 text-[0.8125rem] font-medium text-blue-text">
        <IconChevron open={open} />
        {title}
      </button>
      {open && <p className="mt-1 pl-5 text-[0.8125rem] whitespace-pre-wrap text-secondary">{text}</p>}
    </div>
  )
}

function RoundCard({ round, start }: { round: ReviewRound; start: Start }) {
  return (
    <section className="rounded-[4px] border border-divider bg-surface p-3">
      <h3 className="text-[0.875rem] font-semibold text-ink">
        Round {round.round}
        {round.structural ? <span className="font-normal text-secondary"> · ops changes only</span> : null}
      </h3>
      {round.summary && <p className="mt-1 text-[0.8125rem] text-secondary">{round.summary}</p>}
      <p className="mt-1 text-[0.8125rem] text-muted">Started from: {measureLine(round.baseline)}</p>
      {round.error && <p className="mt-1 text-[0.8125rem] text-error">{round.error}</p>}
      {round.seat_note && <Note title="What seating the device measured" text={round.seat_note} />}
      {round.collision_report && <Note title="Collision report" text={round.collision_report} />}
      {round.fixes.length > 0 ? (
        <ul className="mt-2">
          {round.fixes.map((fix, i) => (
            <FixRow key={i} fix={fix} applied={sameFix(round.applied, fix)} start={start} />
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-[0.8125rem] text-muted">No fixes this round.</p>
      )}
    </section>
  )
}

function Result({ result, twinId, ran, onShowDesign }: { result: ReviewResponse; twinId: string; ran: Start; onShowDesign?: (files: DesignFiles) => void }) {
  // older results carry only round 1, at the top level
  const rounds: ReviewRound[] = result.rounds.length
    ? result.rounds
    : result.fixes.length
      ? [{ round: 1, baseline: result.baseline, summary: result.summary, fixes: result.fixes, applied: null, qwen_calls: result.qwen_calls, error: null }]
      : []
  // round 2 starts from round 1's carried-on fix, and so on
  const starts: Start[] = rounds.map((_, i) =>
    i === 0 ? ran : { template: (rounds[i - 1].applied?.template as DesignTemplate | null) ?? null, dev: ran.dev },
  )
  const hasFiles = result.stl_url !== null || result.png_url !== null
  const parts = result.chain ? result.chain.split('; ') : []
  return (
    <div className="flex flex-col gap-3">
      <div className="rounded-[4px] border border-divider bg-surface p-3">
        {parts.length > 0 && <p className="num text-[1.0625rem] leading-6 font-semibold text-ink">{pretty(parts.slice(0, 2).join(' · '))}</p>}
        {parts.length > 2 && <p className="num mt-0.5 text-[0.8125rem] text-secondary">{pretty(parts.slice(2).join(' · '))}</p>}
        <p className="mt-1.5 text-[0.8125rem] text-ink">Stopped: {result.stopped || 'not given'}</p>
        <p className="num text-[0.8125rem] text-secondary">
          {result.qwen_calls} Qwen call{result.qwen_calls === 1 ? '' : 's'} · {result.seconds} s
          {result.wasted_fixes ? ` · ${result.wasted_fixes} fix${result.wasted_fixes === 1 ? '' : 'es'} not swept` : ''}
        </p>
        <p className="num mt-0.5 text-[0.75rem] text-muted">{result.review_id}</p>
        {result.error && <p className="mt-1 text-[0.8125rem] text-error">{result.error}</p>}
        {hasFiles && onShowDesign && (
          <button
            type="button"
            onClick={() => onShowDesign({ stl_url: result.stl_url, png_url: result.png_url, template: result.best_template, twin_id: twinId })}
            className="mt-2.5 h-9 rounded-[4px] border border-blue bg-surface px-3 text-[0.8125rem] font-semibold text-blue-text hover:bg-blue-soft"
          >
            View best design
          </button>
        )}
      </div>
      {rounds.map((r, i) => (
        <RoundCard key={r.round} round={r} start={starts[i]} />
      ))}
    </div>
  )
}

export default function ReviewPanel({ apiBase = DEFAULT_API_BASE, onShowDesign, onResult, offline = false, incoming = null, voice }: Props) {
  const [twins, setTwins] = useState<TwinOption[]>([])
  const [tasks, setTasks] = useState<TaskOption[]>([])
  const [examples, setExamples] = useState<ReviewExample[]>([])
  const [loadError, setLoadError] = useState<string | null>(null)
  const [templateText, setTemplateText] = useState('')
  const [source, setSource] = useState<string | null>(null)
  const [twinId, setTwinId] = useState('')
  const [task, setTask] = useState('')
  const [startedAt, setStartedAt] = useState<number | null>(null)
  const [elapsed, setElapsed] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<ReviewResponse | null>(null)
  // the twin the shown result was reviewed against (the picker may have changed since)
  const [resultTwin, setResultTwin] = useState('')
  // the design and twin size the shown result started from, for putting moves into words
  const [ran, setRan] = useState<Start>({ template: null, dev: null })
  const [exampleName, setExampleName] = useState('')
  const fileInput = useRef<HTMLInputElement>(null)
  // set once the import dialog has handed a part over, so the examples loading late can't replace it
  const handed = useRef(false)

  useEffect(() => {
    let stopped = false
    Promise.all([getTwins(apiBase), getTasks(apiBase), getExamples(apiBase)])
      .then(([tw, ta, ex]) => {
        if (stopped) return
        setTwins(tw)
        setTasks(ta)
        // the GX10 collision example leads, and is loaded until someone picks something else
        const sorted = [...ex].sort((a, b) => Number(b.name === LEAD) - Number(a.name === LEAD))
        setExamples(sorted)
        const lead = sorted[0]
        if (lead && !handed.current) {
          setTemplateText((cur) => cur || JSON.stringify(lead.template, null, 2))
          setExampleName((cur) => cur || lead.name)
          setSource((cur) => cur ?? `example ${lead.name}: ${lead.about}`)
          setTwinId((cur) => cur || lead.twin_id)
          setTask((cur) => cur || lead.task)
        }
      })
      .catch((err: Error) => {
        if (!stopped) setLoadError(`Couldn't load twins, tasks and examples from ${apiBase}: ${err.message}`)
      })
    return () => {
      stopped = true
    }
  }, [apiBase])

  useEffect(() => {
    onResult?.(result)
  }, [result, onResult])

  // an uploaded part from the import dialog: show it in the form and review it
  useEffect(() => {
    if (!incoming) return
    handed.current = true
    setTemplateText(JSON.stringify(incoming.template, null, 2))
    setExampleName('')
    setSource(incoming.label)
    setTwinId(incoming.twinId)
    setTask(incoming.task)
    // a device saved from a CAD file a moment ago isn't in the list loaded earlier
    getTwins(apiBase).then(setTwins).catch(() => {})
    void run({ template: incoming.template, twinId: incoming.twinId, task: incoming.task })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [incoming?.key])

  // seconds since the review started, while it runs
  useEffect(() => {
    if (startedAt === null) return
    const timer = window.setInterval(() => setElapsed(Math.round((Date.now() - startedAt) / 1000)), 1000)
    return () => window.clearInterval(timer)
  }, [startedAt])

  const loadExample = (name: string) => {
    const ex = examples.find((e) => e.name === name)
    if (!ex) return
    setExampleName(ex.name)
    setTemplateText(JSON.stringify(ex.template, null, 2))
    setSource(`example ${ex.name}: ${ex.about}`)
    setTwinId(ex.twin_id)
    setTask(ex.task)
  }

  const onFile = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    setTemplateText(await file.text())
    setExampleName('')
    setSource(`file ${file.name}`)
    e.target.value = ''
  }

  // a task's sheet is for one device, so picking a task picks its twin
  const onTask = (name: string) => {
    setTask(name)
    const t = tasks.find((x) => x.name === name)
    if (t?.device_id) setTwinId(t.device_id)
  }

  const running = startedAt !== null
  // what the Run review button and the spoken "run it" both need
  const canRun = !offline && !running && !!templateText.trim() && !!twinId && (!!task || isImported(templateText))
  // `given`: a part handed over by the import dialog, reviewed before the pickers' state has caught up
  const run = async (given?: { template: unknown; twinId: string; task: string }) => {
    if (offline) return
    let template: unknown = given?.template
    if (!given) {
      try {
        template = JSON.parse(templateText)
      } catch (err) {
        setError(`The design isn't valid JSON: ${(err as Error).message}`)
        return
      }
    }
    const tid = given ? given.twinId : twinId
    const tk = given ? given.task : task
    setError(null)
    setResult(null)
    setRan({ template: template as DesignTemplate, dev: twins.find((t) => t.id === tid)?.bbox_mm ?? null })
    setElapsed(0)
    setStartedAt(Date.now())
    try {
      setResult(await postReview(apiBase, { template, twin_id: tid, task: tk || null, rounds: ROUNDS }))
      setResultTwin(tid)
    } catch (err) {
      // a 409's message says what's running (a live run or another review)
      setError(err instanceof ApiError ? err.message : `Couldn't reach ${apiBase}: ${(err as Error).message}`)
    } finally {
      setStartedAt(null)
    }
  }

  const field = 'rounded-[4px] border border-field-border bg-surface px-2 py-1.5 text-sm text-ink focus:border-blue focus:outline-none'
  const label = 'flex flex-col gap-1 text-sm font-medium text-secondary'
  return (
    <section aria-label="Review a design" className="flex flex-col gap-4 text-ink">
      <div className="flex flex-col gap-3 rounded-[4px] border border-divider bg-surface p-4">
        <div className="flex flex-wrap items-end gap-3">
          <label className={label}>
            Load example
            <select className={field} value={exampleName} onChange={(e) => loadExample(e.target.value)} disabled={!examples.length}>
              <option value="">{examples.length ? 'Pick a failed design…' : 'No examples'}</option>
              {examples.map((ex) => (
                <option key={ex.name} value={ex.name}>
                  {exampleLabel(ex)}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            onClick={() => fileInput.current?.click()}
            className="rounded-[4px] border border-field-border px-3 py-1.5 text-sm font-medium text-ink hover:bg-panel"
          >
            Upload JSON
          </button>
          <input ref={fileInput} type="file" accept=".json,application/json" onChange={onFile} className="hidden" />
          <label className={label}>
            Twin
            <select className={field} value={twinId} onChange={(e) => setTwinId(e.target.value)}>
              <option value="">Pick a device…</option>
              {twins.map((t) => (
                <option key={t.id} value={t.id} title={approximateNote(t) || undefined}>
                  {twinLabel(t)}
                </option>
              ))}
            </select>
          </label>
          <label className={label}>
            Task
            <select className={field} value={task} onChange={(e) => onTask(e.target.value)}>
              <option value="">Pick a fit task…</option>
              {tasks.map((t) => (
                <option key={t.name} value={t.name}>
                  {t.name}
                </option>
              ))}
            </select>
          </label>
        </div>
        <label className={label}>
          Design (template JSON)
          <textarea
            className={`${field} h-48 resize-y font-mono`}
            value={templateText}
            onChange={(e) => {
              setTemplateText(e.target.value)
              setSource(null)
            }}
            placeholder="Paste a DesignTemplate JSON, upload a file, or load an example"
            spellCheck={false}
          />
        </label>
        {source && <p className="text-sm text-muted">From {source}</p>}
        {task && <p className="text-sm text-muted">{tasks.find((t) => t.name === task)?.request}</p>}
        {!task && isImported(templateText) && (
          <p className="text-sm text-muted">No fit task: the default checks apply (the part holds the device steady and keeps every port clear).</p>
        )}
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={() => run()}
            disabled={offline || running || !templateText.trim() || !twinId || (!task && !isImported(templateText))}
            className="rounded-[4px] bg-blue px-4 py-2 text-sm font-semibold text-white hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {offline ? 'Review runs on the GX10 (offline)' : running ? 'Reviewing…' : 'Run review'}
          </button>
          {running && (
            <p className="text-sm text-secondary" role="status">
              Reviewing… (up to ~3 min) <span className="font-mono">{elapsed}</span> s
            </p>
          )}
          {voice?.({ result, canRun, run: () => run() })}
        </div>
        {(loadError || error) && (
          <p className="text-sm text-error" role="alert">
            {error ?? loadError}
          </p>
        )}
      </div>
      {result && <Result result={result} twinId={resultTwin} ran={ran} onShowDesign={onShowDesign} />}
    </section>
  )
}
