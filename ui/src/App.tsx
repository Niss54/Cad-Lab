import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { API_URL, apiUrl, cancelRun, fetchRun, fetchRunTwin, fetchTwins, startRun, type RunRequest } from './api'
import { backend, isReplay } from './backend'
import { BackendBanner } from './components/AccessControls'
import Suggestions from './components/Suggestions'
import ChipDashboard, { hostLabel, useServerStatus, useTelemetry } from './components/ChipDashboard'
import ChipTimeline, { BothBusySentence, CpuOverlapSentence } from './components/ChipTimeline'
import DesignGrid from './components/DesignGrid'
import { IconLogo, IconPanel } from './components/icons'
import ReportPanel from './components/ReportPanel'
import DownloadMenu from './components/DownloadMenu'
import RecentRuns from './components/RecentRuns'
import RequestForm, { FROM_REQUEST } from './components/RequestForm'
import RunLog from './components/RunLog'
import RunSummary from './components/RunSummary'
import SpecLine from './components/SpecLine'
import SceneList from './components/SceneList'
import Viewer3D, { type Layers, type Preset, type SceneItem, type Subject, type ViewRequest } from './components/Viewer3D'
import CollabTab from './collab/CollabTab'
import InteropTab from './interop/InteropTab'
import PerfTab from './perf/PerfTab'
import AuthModal, { type LocalUser } from './stitch/AuthModal'
import { parseDesignPrompt } from './stitch/floorplanEngine'
import StitchLanding from './stitch/StitchLanding'
import StitchStudio from './stitch/StitchStudio'
import VerifyTab from './verify/VerifyTab'
import PrintPanel from './print/PrintPanel'
import ResultsTab from './results/ResultsTab'
import ReviewPanel, { type DesignFiles } from './review/ReviewPanel'
import type { ReviewResponse } from './review/reviewApi'
import { loadRecording, startPlay, type Recording } from './replay'
import { sortedDesigners } from './run'
import { NO_DEVICE, type CheckReport, type DesignTemplate, type DeviceTwin, type RunInfo, type RunQuestion } from './types'
import ImportDialog from './imports/ImportDialog'
import { ACCEPT, FORMATS, uploadCad, type ImportMeta } from './imports/importApi'
import { useRunSocket, type Link } from './useRunSocket'
import { useTelemetryHistory } from './useTelemetryHistory'
import { useNarration } from './voice/useNarration'
import TalkButton from './voice/TalkButton'
import { CallMePanel, NarrateControl, ReviewVoice, VoiceSettings } from './voice/VoiceControls'
import { useVoiceStatus } from './voice/voiceApi'

type View = 'studio' | 'design' | 'review' | 'results' | 'perf' | 'collab' | 'interop' | 'verify'
type Theme = 'system' | 'light' | 'dark'
// wide >= 1280, mid 1024-1279, drawer 768-1023, narrow below that (also what 200% zoom gives)
type Mode = 'wide' | 'mid' | 'drawer' | 'narrow'
type MobileTab = 'scene' | 'brief' | 'checks' | 'proposals'

const VIEWS: { id: View; label: string }[] = [
  { id: 'studio', label: 'Studio' },
  { id: 'design', label: 'Design' },
  { id: 'review', label: 'Review' },
  { id: 'results', label: 'Results' },
  { id: 'perf', label: 'Perf' },
  { id: 'collab', label: 'Collab' },
  { id: 'interop', label: 'Interop' },
  { id: 'verify', label: 'Verify' },
]

const LINK_TEXT: Record<Link, string> = {
  idle: '',
  connecting: 'connecting…',
  open: 'connected',
  retrying: 'retrying…',
  closed: 'finished',
}

// which designs have their STL and render on the server, from the run record read after `upTo` had passed
interface Files {
  upTo: number
  stl: Record<string, boolean>
  png: Record<string, boolean>
}
const NO_FILES: Files = { upTo: -1, stl: {}, png: {} }

const defaults = (t: DesignTemplate | null) => Object.fromEntries((t?.params ?? []).map((p) => [p.name, p.default]))

// small saved settings; private windows can refuse storage, so every read and write is guarded
function load<T extends string>(key: string, fallback: T, allowed: readonly T[]): T {
  try {
    const v = window.localStorage.getItem(key) as T | null
    return v && allowed.includes(v) ? v : fallback
  } catch {
    return fallback
  }
}
function save(key: string, value: string) {
  try {
    window.localStorage.setItem(key, value)
  } catch {
    // the setting still holds for this visit
  }
}

function useMode(): Mode {
  const pick = (): Mode => {
    const w = window.innerWidth
    return w >= 1280 ? 'wide' : w >= 1024 ? 'mid' : w >= 768 ? 'drawer' : 'narrow'
  }
  const [mode, setMode] = useState<Mode>(pick)
  useEffect(() => {
    const on = () => setMode(pick())
    window.addEventListener('resize', on)
    return () => window.removeEventListener('resize', on)
  }, [])
  return mode
}

// the theme actually showing: the saved choice, or the system's when it's "system"
function useDark(theme: Theme): boolean {
  const query = '(prefers-color-scheme: dark)'
  const [systemDark, setSystemDark] = useState(() => window.matchMedia(query).matches)
  useEffect(() => {
    const mq = window.matchMedia(query)
    const on = () => setSystemDark(mq.matches)
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [])
  return theme === 'dark' || (theme === 'system' && systemDark)
}

function Switch({ on, onChange, label, hint }: { on: boolean; onChange: (on: boolean) => void; label: string; hint: string }) {
  return (
    <label className="flex cursor-pointer items-start gap-3">
      <input type="checkbox" checked={on} onChange={(e) => onChange(e.target.checked)} className="mt-0.5 size-4 shrink-0 accent-[var(--blue)]" />
      <span className="flex flex-col">
        <span className="text-[0.875rem] font-medium">{label}</span>
        <span className="text-[0.8125rem] text-secondary">{hint}</span>
      </span>
    </label>
  )
}

export default function App() {
  const [view, setView] = useState<View>('design')
  const [inspectorTab, setInspectorTab] = useState<'caliper' | 'settings'>('caliper')
  const [twins, setTwins] = useState<DeviceTwin[] | null>(null)
  const [twinsError, setTwinsError] = useState<string | null>(null)
  const [deviceId, setDeviceId] = useState('')
  // ?run=<id> opens a run this page didn't start, live or finished (the server resends its events),
  // e.g. one started from another screen
  const [runId, setRunId] = useState<string | null>(() => {
    // a replay plays its one recorded run; a ?run= link is for the GX10
    if (isReplay()) return null
    try {
      const id = new URLSearchParams(window.location.search).get('run')
      return id && /^run_[0-9a-f]{4,32}$/.test(id) ? id : null
    } catch {
      return null
    }
  })
  // what this page's run was started with: a twin's id, or FROM_REQUEST until the run's sheet names the device
  const [runDevice, setRunDevice] = useState<string | null>(null)
  // the run's own device when the library doesn't list it (built from the person's numbers); twin is null if the server has none
  const [ownTwin, setOwnTwin] = useState<{ runId: string; twin: DeviceTwin | null } | null>(null)
  // what was asked, for the document name until the run record says it back
  const [runRequest, setRunRequest] = useState<string | null>(null)
  const [info, setInfo] = useState<RunInfo | null>(null)
  const [busy, setBusy] = useState(false)
  const [startError, setStartError] = useState<string | null>(null)
  // what the server asked instead of starting a run, until the next request is sent
  const [question, setQuestion] = useState<RunQuestion | null>(null)
  // the run that took a going run's place, for a note that shows for a few seconds
  const [replacedBy, setReplacedBy] = useState<string | null>(null)
  // the designer whose design, render and report are shown
  const [picked, setPicked] = useState<number | null>(null)
  const [files, setFiles] = useState<Files>(NO_FILES)
  // the camera buttons and the layers; the twin follows the part (hidden once a mesh is in) until someone toggles it
  const [viewReq, setViewReq] = useState<ViewRequest>({ preset: 'iso', n: 0 })
  const [twinChoice, setTwinChoice] = useState<boolean | null>(null)
  // true while the twin is on only because a reviewed design is showing
  const [twinForReview, setTwinForReview] = useState(false)
  const [shown, setShown] = useState({ part: true, keepouts: false, grid: true })
  // the scene row picked by hand; null follows the part
  const [sceneChoice, setSceneChoice] = useState<SceneItem | null>(null)
  // a review's best design, shown in the viewport after "View best design" until a proposal is clicked
  const [reviewed, setReviewed] = useState<(DesignFiles & { id: string }) | null>(null)
  // the Review view mounts on its first visit and then stays mounted, so a ~3 min review keeps going
  const [reviewVisited, setReviewVisited] = useState(false)
  const [present, setPresent] = useState(() => load('caliper.present', 'off', ['on', 'off'] as const) === 'on')
  // Stitch dark-only mode
  const [theme, setTheme] = useState<Theme>('dark')
  // Stitch landing gate + local workspace auth
  const [showLanding, setShowLanding] = useState(true)
  const [studioPrompt, setStudioPrompt] = useState<string | undefined>(undefined)
  const [authModal, setAuthModal] = useState<'signin' | 'signup' | null>(null)
  const [user, setUser] = useState<LocalUser | null>(() => {
    try {
      const raw = window.localStorage.getItem('cadlab_user')
      return raw ? (JSON.parse(raw) as LocalUser) : null
    } catch {
      return null
    }
  })
  const [activityOpen, setActivityOpen] = useState(false)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [mobileTab, setMobileTab] = useState<MobileTab | null>(null)
  const mode = useMode()
  // the inspector's scroll box; switching tabs or views starts it at the top
  const inspector = useRef<HTMLDivElement>(null)
  const dark = useDark(theme)
  const { run, link } = useRunSocket(runId)
  const history = useTelemetryHistory(runId)
  const { reading, reach } = useTelemetry()
  const status = useServerStatus()
  const host = hostLabel(status)
  // the review the Review view last finished, for its print panel
  const [reviewResult, setReviewResult] = useState<ReviewResponse | null>(null)
  // "+ New design": bumping resetKey empties and focuses the brief; confirmNew asks before stopping a run
  const [resetKey, setResetKey] = useState(0)
  const [confirmNew, setConfirmNew] = useState(false)
  // live on the GX10, or the recorded run played here (decided once on load, see main.tsx)
  const backendState = backend()
  const replay = backendState.mode === 'replay'
  const [recording, setRecording] = useState<Recording | null>(null)
  // bring your own CAD: the upload in progress, the dialog for a finished one, "View only" bodies, a part to review
  const [uploading, setUploading] = useState<{ name: string; progress: number } | null>(null)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)
  const [imported, setImported] = useState<ImportMeta | null>(null)
  const [references, setReferences] = useState<{ id: string; name: string; stlUrl: string; visible: boolean }[]>([])
  const [reviewIncoming, setReviewIncoming] = useState<{ key: number; template: unknown; twinId: string; task: string; label: string } | null>(null)
  const cadInput = useRef<HTMLInputElement>(null)
  // Caliper Voice: hidden unless the API has an ElevenLabs key; Narrate starts off on every visit
  const voice = useVoiceStatus()
  const voiceOn = voice?.enabled === true
  const [narrate, setNarrate] = useState(false)

  useEffect(() => {
    inspector.current?.scrollTo({ top: 0 })
  }, [inspectorTab, view])

  useEffect(() => {
    document.documentElement.dataset.present = present ? 'true' : 'false'
    save('caliper.present', present ? 'on' : 'off')
  }, [present])
  useEffect(() => {
    if (theme === 'system') delete document.documentElement.dataset.theme
    else document.documentElement.dataset.theme = theme
    save('caliper.theme', theme)
  }, [theme])

  // P toggles presentation mode, unless someone is typing
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() !== 'p' || e.ctrlKey || e.metaKey || e.altKey) return
      const el = document.activeElement as HTMLElement | null
      if (el && (el.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName))) return
      setPresent((on) => !on)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  useEffect(() => {
    const ctrl = new AbortController()
    fetchTwins(ctrl.signal)
      .then((list) => {
        setTwins(list)
        // no device until the person picks one: the request says what the part fits, if anything
        setDeviceId((cur) => cur || FROM_REQUEST)
      })
      .catch((err: Error) => {
        if (!ctrl.signal.aborted) setTwinsError(`Couldn't load devices from ${replay ? 'the replay' : API_URL}: ${err.message}`)
      })
    return () => ctrl.abort()
  }, [replay])

  // plays the recorded run from its start; a new play is a new socket, so the run state starts over
  const playRecording = (rec: Recording) => {
    setInfo(null)
    setPicked(null)
    setFiles(NO_FILES)
    setReviewed(null)
    setRunDevice(rec.deviceId)
    setRunRequest(rec.request)
    setRunId(null)
    startPlay(rec.runId)
    window.setTimeout(() => setRunId(rec.runId), 0)
  }

  // a replay starts playing as soon as the page opens
  useEffect(() => {
    if (!replay) return
    let stopped = false
    loadRecording().then(
      (rec) => {
        if (stopped) return
        setRecording(rec)
        setDeviceId(rec.deviceId)
        playRecording(rec)
      },
      (err: Error) => !stopped && setStartError(`Couldn't load the recorded run: ${err.message}`),
    )
    return () => {
      stopped = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [replay])

  // the run record says live or replay, which designs have files on the server, and why a run stopped;
  // read it again whenever a design passes and when the run ends, a few times in case the store is slow
  const passedCount = run.designs.length
  const finished = run.winners !== null
  const running = runId !== null && !finished
  // a message from pressing Run during this run is stale once it ends
  useEffect(() => {
    if (finished) setStartError(null)
  }, [finished])
  useEffect(() => {
    if (replacedBy === null) return
    const timer = window.setTimeout(() => setReplacedBy(null), 5000)
    return () => window.clearTimeout(timer)
  }, [replacedBy])
  useEffect(() => {
    if (!runId) return
    let stopped = false
    const ask = async (tries: number) => {
      try {
        const record = await fetchRun(runId)
        if (stopped) return
        setInfo(record.run)
        setFiles({
          upTo: passedCount,
          stl: Object.fromEntries(record.designs.map((d) => [d.id, d.has_stl === true])),
          png: Object.fromEntries(record.designs.map((d) => [d.id, d.has_png === true])),
        })
      } catch {
        if (!stopped && tries > 1) window.setTimeout(() => ask(tries - 1), 1000)
      }
    }
    ask(3)
    return () => {
      stopped = true
    }
  }, [runId, passedCount, finished])

  // how many fixes a designer's iterations have tried, for its tile's badge
  const fixesFor = (designerId: number) => (history.tries[designerId] ?? []).reduce((n, r) => n + r.tries.length, 0)

  // POST /runs/{id}/cancel: the run's lineages stop and run_done follows on the socket
  // the address bar names the open run (?run=<id>), so a reload or a shared link opens it again
  const setUrlRun = (id: string | null) => {
    try {
      const url = new URL(window.location.href)
      if (id) url.searchParams.set('run', id)
      else url.searchParams.delete('run')
      window.history.replaceState(null, '', url)
    } catch {
      // an address the browser won't let us change; the run still opens
    }
  }

  // what any run shows: no selection, no files, no review on top
  const clearShown = () => {
    setPicked(null)
    setFiles(NO_FILES)
    setInfo(null)
    setRunRequest(null)
    setRunDevice(null)
    setStartError(null)
    setReviewed(null)
    setSceneChoice(null)
    setTwinChoice(null)
    setTwinForReview(false)
  }

  // open another run, live or finished (Recent runs)
  const openRun = (id: string) => {
    clearShown()
    setRunId(id)
    setUrlRun(id)
    setView('design')
  }

  // "+ New design": a clean workspace and an empty brief; the device and the designer count stay
  const newDesign = async (stopFirst: boolean) => {
    setConfirmNew(false)
    if (stopFirst) await onStop()
    clearShown()
    setRunId(null)
    setUrlRun(null)
    setQuestion(null)
    setView('design')
    // on a phone the brief lives in a drawer: open it, so the empty brief is there to type in
    if (mode === 'narrow') setMobileTab('brief')
    setResetKey((k) => k + 1)
  }

  // read a CAD file the person dropped or picked; the dialog opens once the server has measured it
  const startUpload = async (file: File) => {
    setUploadError(null)
    if (!/\.(step|stp|stl|3mf|obj)$/i.test(file.name)) {
      setUploadError(`${file.name}: Caliper reads ${FORMATS} files.`)
      return
    }
    setUploading({ name: file.name, progress: 0 })
    try {
      const meta = await uploadCad(API_URL, file, (progress) => setUploading({ name: file.name, progress }))
      setImported(meta)
    } catch (e) {
      // the server's refusals already start with the file's name
      const why = (e as Error).message
      setUploadError(why.startsWith(file.name) ? why : `${file.name}: ${why}`)
    } finally {
      setUploading(null)
    }
  }
  const onImportCad = () => cadInput.current?.click()
  const reloadTwins = async (select?: string) => {
    try {
      const list = await fetchTwins()
      setTwins(list)
      if (select) setDeviceId(select)
    } catch (e) {
      setTwinsError(`Couldn't load devices from ${API_URL}: ${(e as Error).message}`)
    }
  }

  const onStop = async () => {
    if (!runId || replay) return
    try {
      await cancelRun(runId)
    } catch {
      // the run's own socket says what happened next
    }
  }

  // nothing about the run on screen changes until the server answers with a run id
  const onRun = async (req: RunRequest) => {
    // the server stops a run that is going and starts this one in its place
    const replacing = running
    setBusy(true)
    setStartError(null)
    setQuestion(null)
    try {
      const res = await startRun(req)
      if ('question' in res) {
        // no run started: the form shows the question and sends the request again with the answer
        setQuestion(res)
        return
      }
      setInfo(null)
      setPicked(null)
      setFiles(NO_FILES)
      setRunDevice(req.device_id ?? FROM_REQUEST)
      setRunRequest(req.request)
      setRunId(res.run_id)
      setUrlRun(res.run_id)
      setReplacedBy(replacing ? res.run_id : null)
    } catch (err) {
      setStartError(`Couldn't start the run: ${(err as Error).message}`)
    } finally {
      setBusy(false)
    }
  }

  // show the first designer that passes until someone clicks another
  const firstPassed = sortedDesigners(run).find((d) => d.status === 'passed')?.id ?? null
  const selectedId = picked ?? firstPassed
  const designer = selectedId !== null ? (run.designers[selectedId] ?? null) : null
  const design = designer ? (run.designs.find((d) => d.designerId === designer.id) ?? null) : null
  const known = files.upTo >= run.designs.length

  // a winner shows its mesh and render; a designer still at work shows its latest render and best report
  let subject: Subject | null = null
  let report: CheckReport | null = null
  let template: DesignTemplate | null = null
  let heading = 'Checks'
  if (design) {
    template = design.template
    report = design.report
    const hasPng = files.png[design.id] ?? false
    subject = {
      id: design.id,
      title: design.hint,
      template,
      params: report.params,
      stlUrl: design.stlUrl,
      pngUrl: hasPng ? `/designs/${design.id}/png` : null,
    }
  } else if (designer) {
    const last = designer.last
    template = designer.template
    report = last?.report ?? null
    heading = last ? `Best so far, iteration ${last.iteration}` : heading
    const pngUrl = last?.pngUrls[0] ?? null
    subject = {
      id: pngUrl?.match(/^\/designs\/([^/]+)\/png$/)?.[1] ?? `designer ${String(designer.id).padStart(2, '0')}`,
      title: designer.hint || 'designer',
      template,
      params: last?.report.params ?? defaults(template),
      stlUrl: null,
      pngUrl,
      caption:
        designer.status === 'dead'
          ? 'Stopped without passing'
          : designer.status === 'fixing'
            ? `Qwen is fixing it, iteration ${designer.iteration}`
            : designer.status === 'generating'
              ? 'Writing its first design'
              : last
                ? 'Not passing yet'
                : 'Checking its first design',
    }
  }
  const hasStl = design ? (files.stl[design.id] ?? (known ? false : null)) : null

  if (reviewed) {
    const reviewedTemplate = (reviewed.template as DesignTemplate | null) ?? null
    subject = {
      id: reviewed.id,
      title: 'Reviewed design',
      // the server builds the review's mesh at the template's defaults, so the device sits where those put it
      template: reviewedTemplate,
      params: defaults(reviewedTemplate),
      stlUrl: reviewed.stl_url,
      pngUrl: reviewed.png_url,
      caption: "The review's best patched design",
    }
    report = null
    template = reviewedTemplate
    heading = 'Checks'
  }
  const shownHasStl = reviewed ? reviewed.stl_url !== null : hasStl

  // the run's device: its sheet names it once the spec is known, and "none" means the part fits no device
  const sheetDevice = run.sheet?.device_id ?? null
  const freestanding = sheetDevice === NO_DEVICE
  const runDeviceId = sheetDevice ?? runDevice ?? deviceId
  const libraryTwin = twins?.find((t) => t.id === runDeviceId) ?? null
  // a device the library doesn't list was built from the person's numbers: the run has it
  const wantsOwnTwin = sheetDevice !== null && !freestanding && !libraryTwin && (twins !== null || twinsError !== null)
  useEffect(() => {
    if (!runId || !wantsOwnTwin) return
    const ctrl = new AbortController()
    let timer: number | undefined
    const ask = async (tries: number) => {
      try {
        const twin = await fetchRunTwin(runId, ctrl.signal)
        if (!ctrl.signal.aborted) setOwnTwin({ runId, twin })
      } catch {
        if (ctrl.signal.aborted) return
        if (tries > 1) timer = window.setTimeout(() => ask(tries - 1), 1000)
        else setOwnTwin({ runId, twin: null })
      }
    }
    ask(3)
    return () => {
      ctrl.abort()
      window.clearTimeout(timer)
    }
  }, [runId, wantsOwnTwin])
  const own = ownTwin?.runId === runId ? ownTwin : null
  const runTwin = freestanding ? null : (libraryTwin ?? own?.twin ?? null)
  // a reviewed design shows the twin it was reviewed against
  const twin = reviewed?.twin_id ? (twins?.find((t) => t.id === reviewed.twin_id) ?? null) : runTwin
  const noDevice = !reviewed && freestanding
  // one line that says what the run's part is for, once the spec is known
  const runLabel =
    sheetDevice === null
      ? null
      : freestanding
        ? 'Freestanding part: checked for printability'
        : runTwin
          ? `Fits: ${runTwin.name}`
          : own
            ? `Fits: ${sheetDevice.startsWith('tmp_') ? 'a device from your numbers' : sheetDevice}`
            : null

  // Export STL: the selected design's mesh, or why there isn't one
  const stl = reviewed
    ? reviewed.stl_url
      ? { href: apiUrl(reviewed.stl_url), name: `${reviewed.id}.stl` }
      : { reason: 'No STL for this review' }
    : design && hasStl
      ? { href: apiUrl(design.stlUrl), name: `${design.id}.stl` }
      : { reason: design && hasStl === null ? 'Checking whether the server has the mesh…' : design ? 'No STL on the server for this design' : 'Only passed designs have a mesh' }

  const partLoaded = Boolean(subject?.stlUrl && shownHasStl)
  // with no device there is no twin and no keep-out to show, whatever the toggles were left at
  const layers: Layers = noDevice ? { ...shown, twin: false, keepouts: false } : { ...shown, twin: twinChoice ?? (subject !== null && !partLoaded) }
  const onLayers = (next: Layers) => {
    if (noDevice) {
      setShown({ ...shown, part: next.part, grid: next.grid })
      return
    }
    if (next.twin !== layers.twin) {
      setTwinChoice(next.twin)
      setTwinForReview(false)
    }
    setShown({ part: next.part, keepouts: next.keepouts, grid: next.grid })
  }
  const designerName = designer ? designer.hint.split(':')[0].trim() || `Design d${String(designer.id).padStart(2, '0')}` : null
  const partLabel = reviewed ? `Reviewed design · ${reviewed.id}` : designer ? `${designerName} · d${String(designer.id).padStart(2, '0')}` : null
  const sceneSelected: SceneItem | null = sceneChoice ?? (partLabel ? 'part' : null)

  const onView = (preset: Preset) => setViewReq((v) => ({ preset, n: v.n + 1 }))
  const showReviewed = (files: DesignFiles) => {
    const id = (files.stl_url ?? files.png_url ?? '').match(/^\/reviews\/([^/]+)\//)?.[1] ?? 'review'
    setReviewed({ ...files, id })
    // the twin shows for a reviewed design, so the fixed pose is visible against the part
    setTwinChoice(true)
    setTwinForReview(true)
    setSceneChoice(null)
    setView('design')
  }
  const selectDesigner = (id: number) => {
    // back to a proposal: the twin follows the part again, unless someone switched it on themselves
    if (twinForReview) {
      setTwinChoice(null)
      setTwinForReview(false)
    }
    setPicked(id)
    setReviewed(null)
    setSceneChoice(null)
    setView('design')
  }
  // the checker's render for a designer's latest design, when the server has one
  const pngFor = (id: number) => {
    const d = run.designers[id]
    const passedDesign = run.designs.find((x) => x.designerId === id)
    if (passedDesign && files.png[passedDesign.id]) return `/designs/${passedDesign.id}/png`
    return d?.last?.pngUrls[0] ?? null
  }

  // the twin's name without its notes and brand, to say out loud ("ZenScreen MB169CK")
  const spokenName = (id: string) => (twins?.find((t) => t.id === id)?.name ?? id).replace(/\s*\(.*\)\s*$/, '').replace(/^ASUS\s+/, '')
  useNarration(runId, voiceOn && narrate, spokenName)
  const telemetry = running && run.telemetry ? run.telemetry : reading
  const asked = info?.request ?? runRequest
  const docName = asked ? (asked.length > 60 ? `${asked.slice(0, 60).trimEnd()}…` : asked) : 'New design'
  const connection = replay
    ? runId && !finished ? 'replaying…' : runId ? 'finished' : ''
    : runId ? LINK_TEXT[link] : reach === 'ok' ? 'connected' : reach === 'down' ? 'disconnected' : 'connecting…'
  const narrow = mode === 'narrow'
  // from 1024 px the header has room for the run id, the long badge and the connection word
  const roomy = mode === 'wide' || mode === 'mid'
  const narrowLabel = (wide: string, short: string) => (roomy ? wide : short)
  // one honest badge: live on an aarch64 GX10 by its own /status, live on something else, or a replay
  const badge =
    replay || status?.replay === true
      ? { text: 'Replay', tone: 'border-warning/40 text-warning', title: 'A run recorded on the GX10, played back' }
      : host.gx10
        ? { text: narrowLabel(`Live on GX10 · ${host.host}`, 'Live'), tone: 'border-success/40 text-success', title: `GET /status: ${host.host}, aarch64` }
        : { text: narrowLabel(`Live · ${host.host}`, 'Live'), tone: 'border-divider text-secondary', title: `Not a GX10: ${host.host}` }
  // the replay's status bar names the machine that recorded it
  const barHost = replay ? (recording?.recordedOn ? { name: 'GX10', host: recording.recordedOn.host } : { name: 'Replay', host: '' }) : host
  const stackShown = mode === 'wide' || mode === 'mid' || (mode === 'drawer' && drawerOpen) || (narrow && mobileTab !== null && mobileTab !== 'proposals')

  const grid: CSSProperties = {
    gridTemplateColumns:
      mode === 'wide'
        ? 'minmax(0,1fr) clamp(256px, 20.5vw, 344px)'
        : mode === 'mid'
          ? 'minmax(0,1fr) 296px'
          : mode === 'drawer'
            ? `minmax(0,1fr) ${drawerOpen ? 'min(30vw, 300px)' : '0px'}`
            : 'minmax(0,1fr)',
    gridTemplateRows: narrow ? '47px minmax(0,1fr) 44px 48px' : '47px minmax(0,1fr) 117px 48px',
  }

  const timeline = (laneHeight: number) => (
    <ChipTimeline samples={history.samples} marks={history.marks} end={run.t} laneHeight={laneHeight} />
  )

  const tab = (active: boolean, onClick: () => void, children: ReactNode, extra = '') => (
    <button
      type="button"
      onClick={onClick}
      aria-current={active ? 'page' : undefined}
      className={`h-8 rounded-[4px] px-3 text-[0.8125rem] font-medium transition-colors ${active ? 'bg-blue-soft text-blue-text' : 'text-secondary hover:bg-panel hover:text-ink'} ${extra}`}
    >
      {children}
    </button>
  )

  // narrow screens show one part of the right stack at a time, as a drawer over the viewport
  const part = (p: MobileTab) => (narrow && mobileTab !== p ? 'hidden' : '')

  if (showLanding) {
    return (
      <>
        <StitchLanding
          user={user}
          onOpenAuth={(m) => setAuthModal(m)}
          onSignOut={() => {
            setUser(null)
            try { window.localStorage.removeItem('cadlab_user') } catch {}
          }}
          onEnterStudio={() => {
            setStudioPrompt(undefined)
            setView('studio')
            setShowLanding(false)
          }}
          onSubmitPrompt={(p) => {
            const parsed = parseDesignPrompt(p)
            if (parsed.isMechanical) {
              setView('design')
            } else {
              setStudioPrompt(p)
              setView('studio')
            }
            setShowLanding(false)
          }}
        />
        {authModal && <AuthModal mode={authModal} onClose={() => setAuthModal(null)} onAuth={setUser} />}
      </>
    )
  }

  return (
    <div className="relative grid h-full overflow-hidden bg-canvas text-ink" style={grid}>
      {/* cut sideways only, so the menus that drop out of it still show and nothing can push the page sideways;
          below 390 px the gaps and edges tighten once more, so the lock still fits a 360 px phone */}
      <header className={`col-span-full row-start-1 flex min-w-0 items-center overflow-x-clip border-b border-divider bg-chrome px-4 max-[389px]:gap-1 max-[389px]:px-2 ${narrow ? 'gap-2' : 'gap-3'}`}>
        <button
          type="button"
          onClick={() => setShowLanding(true)}
          title="Back to Cad-Lab prompt landing"
          className="flex shrink-0 items-center gap-2 hover:opacity-85"
        >
          <IconLogo size={20} className="text-blue" />
          {/* a phone's header holds the logo, the badge, the views and the lock; the request is under Brief */}
          <span className={`text-[1rem] leading-6 font-medium ${narrow ? 'sr-only' : ''}`}>Cad-Lab</span>
        </button>
        <span className={`h-5 w-px shrink-0 bg-divider ${narrow ? 'hidden' : ''}`} aria-hidden />
        <span className={`min-w-0 items-baseline gap-2 ${narrow ? 'hidden' : 'flex'}`}>
          <span className="truncate text-[1rem] leading-6 font-medium" title={asked ?? undefined}>
            {docName}
          </span>
          {runId && roomy && <span className="num shrink-0 text-[0.8125rem] text-secondary">{runId}</span>}
        </span>
        {!replay && <span className="relative shrink-0">
          <button
            type="button"
            onClick={() => (running ? setConfirmNew(true) : newDesign(false))}
            aria-expanded={running ? confirmNew : undefined}
            aria-label="New design"
            className={`ctl h-8 font-medium ${narrow ? 'px-2' : 'px-2.5'}`}
          >
            {narrow ? '+ New' : '+ New design'}
          </button>
          {confirmNew && (
            <span
              role="dialog"
              aria-label="Stop the current run?"
              className="absolute left-0 z-40 mt-1 flex w-72 flex-col gap-2 rounded-[4px] border border-divider bg-surface p-3"
              style={{ boxShadow: 'var(--popover-shadow)' }}
            >
              <span className="text-[0.875rem] font-medium">Stop the current run?</span>
              <span className="text-[0.8125rem] text-secondary">It stops for everyone watching it. Its designs so far stay in Recent runs.</span>
              <span className="flex gap-2">
                <button type="button" onClick={() => newDesign(true)} className="ctl h-8 border-error px-2.5 font-medium text-error">
                  Stop and start new
                </button>
                <button type="button" onClick={() => setConfirmNew(false)} className="ctl h-8 px-2.5">
                  Keep it running
                </button>
              </span>
            </span>
          )}
        </span>}
        {!narrow && !replay && <RecentRuns apiBase={API_URL} current={runId} onOpen={openRun} />}
        {/* the GX10 names its agent when voice is on; the public site's replay is told at build time */}
        <TalkButton agentId={(voiceOn && voice?.talk_agent) || (replay ? import.meta.env.VITE_TALK_AGENT_ID || null : null)} compact={mode !== 'wide'} />
        {(replay || status) && (
          <span title={badge.title} className={`shrink-0 rounded-[4px] border px-1.5 text-[0.75rem] leading-5 font-medium whitespace-nowrap ${badge.tone}`}>
            {badge.text}
          </span>
        )}
        <nav aria-label="View" className="ml-auto flex shrink-0 items-center gap-1">
          {VIEWS.map((v) =>
            tab(
              view === v.id,
              () => {
                setView(v.id)
                if (v.id === 'review') setReviewVisited(true)
              },
              v.label,
              narrow ? 'px-1.5!' : '',
            ),
          )}
        </nav>
        {mode === 'drawer' && (
          <button
            type="button"
            onClick={() => setDrawerOpen(!drawerOpen)}
            aria-expanded={drawerOpen}
            aria-label="Scene and inspector"
            className={`ctl grid size-8 shrink-0 place-items-center ${drawerOpen ? 'border-blue text-blue-text' : ''}`}
          >
            <IconPanel size={18} />
          </button>
        )}
        {roomy && (
          <span className={`w-[5.5rem] shrink-0 text-right text-[0.75rem] ${['connected', 'finished', 'replaying…', ''].includes(connection) ? 'text-secondary' : 'text-warning'}`}>
            {connection}
          </span>
        )}
      </header>

      <main
        className={`relative row-start-2 min-h-0 min-w-0 ${(view === 'studio' || view === 'results' || view === 'perf' || view === 'collab' || view === 'interop' || view === 'verify') ? 'col-span-full' : 'col-start-1'} ${(view === 'studio' || view === 'results' || view === 'perf' || view === 'collab' || view === 'interop' || view === 'verify') && !narrow ? 'row-end-4' : ''}`}
        onDragOver={(e) => {
          if (view === 'studio' || view === 'results' || view === 'perf' || view === 'collab' || view === 'interop' || view === 'verify' || !e.dataTransfer.types.includes('Files')) return
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={(e) => e.currentTarget === e.target && setDragging(false)}
        onDrop={(e) => {
          if (!e.dataTransfer.files.length) return
          e.preventDefault()
          setDragging(false)
          void startUpload(e.dataTransfer.files[0])
        }}
      >
        <input
          ref={cadInput}
          type="file"
          accept={ACCEPT}
          className="hidden"
          aria-label="Import CAD file"
          onChange={(e) => {
            const file = e.target.files?.[0]
            e.target.value = ''
            if (file) void startUpload(file)
          }}
        />
        {dragging && (
          <div className="pointer-events-none absolute inset-3 z-30 grid place-items-center rounded-[6px] border-2 border-dashed border-blue bg-blue-soft/70 text-[1rem] font-semibold text-blue-text">
            Drop a {FORMATS} file to import it
          </div>
        )}
        {/* on a phone both boxes sit under the view cube and right of the view rail, like the replay banner */}
        {uploading && (
          <div role="status" aria-label="Upload" className="absolute top-14 left-1/2 z-30 flex w-80 -translate-x-1/2 flex-col gap-1.5 rounded-[4px] border border-divider bg-surface p-3 text-[0.8125rem] max-sm:top-[6.5rem] max-sm:right-2 max-sm:left-[4.5rem] max-sm:w-auto max-sm:translate-x-0" style={{ boxShadow: 'var(--popover-shadow)' }}>
            <span className="truncate">
              {uploading.progress < 1 ? `Uploading ${uploading.name}…` : `Reading the geometry of ${uploading.name}…`}
            </span>
            <span className="h-1.5 overflow-hidden rounded-full bg-panel">
              <span className="block h-full bg-blue transition-[width]" style={{ width: `${Math.round(uploading.progress * 100)}%` }} />
            </span>
            <span className="num text-secondary">{Math.round(uploading.progress * 100)}%</span>
          </div>
        )}
        {uploadError && (
          <div role="alert" className="absolute top-14 left-1/2 z-30 flex w-[28rem] max-w-[calc(100%-2rem)] -translate-x-1/2 items-start gap-2 rounded-[4px] border border-error/40 bg-surface p-3 text-[0.8125rem] text-error max-sm:top-[6.5rem] max-sm:right-2 max-sm:left-[4.5rem] max-sm:w-auto max-sm:max-w-none max-sm:translate-x-0" style={{ boxShadow: 'var(--popover-shadow)' }}>
            <span className="min-w-0 flex-1">{uploadError}</span>
            <button type="button" className="ctl h-7 px-2 text-ink" onClick={() => setUploadError(null)}>
              OK
            </button>
          </div>
        )}
        {(view === 'design' || view === 'review') && (
          <BackendBanner backend={backendState} recording={recording} lost={!replay && reach === 'down'} />
        )}
        {view === 'studio' ? (
          <div className="h-full min-h-0">
            <StitchStudio initialPrompt={studioPrompt} onBackHome={() => setShowLanding(true)} />
          </div>
        ) : view === 'verify' ? (
          <div className="h-full overflow-y-auto bg-panel">
            <VerifyTab apiBase={API_URL} />
          </div>
        ) : view === 'interop' ? (
          <div className="h-full overflow-y-auto bg-panel">
            <InteropTab apiBase={API_URL} />
          </div>
        ) : view === 'collab' ? (
          <div className="h-full overflow-y-auto bg-panel">
            <CollabTab apiBase={API_URL} />
          </div>
        ) : view === 'perf' ? (
          <div className="h-full overflow-y-auto bg-panel">
            <PerfTab apiBase={API_URL} />
          </div>
        ) : view === 'results' ? (
          <div className="h-full overflow-y-auto bg-panel">
            <ResultsTab apiBase={API_URL} />
            {history.samples.length > 0 && (
              <section aria-label="On-chip activity for this run" className="mx-4 mb-6 rounded-[4px] border border-divider bg-surface p-4">
                <h3 className="pane-title">
                  On-chip activity, <span className="num font-normal text-secondary">{runId}</span>
                </h3>
                <p className="mb-3 text-[0.8125rem]">
                  <BothBusySentence samples={history.samples} done={history.tally.doneT !== null} />
                </p>
                {timeline(present ? 80 : 64)}
              </section>
            )}
          </div>
        ) : (
          <Viewer3D
            subject={subject}
            hasStl={shownHasStl}
            twin={twin}
            sheet={reviewed ? null : run.sheet}
            report={report}
            request={viewReq}
            onView={onView}
            layers={layers}
            onLayers={onLayers}
            selected={sceneSelected}
            stl={stl}
            empty={!runId && !reviewed}
            dark={dark}
            frameAll={reviewed !== null}
            noDevice={noDevice}
            references={references}
            onImport={onImportCad}
          />
        )}
      </main>

      {/* the right stack: scene list on top, inspector below, each scrolling on its own */}
      <aside
        aria-label="Scene and inspector"
        className={`flex min-h-0 min-w-0 flex-col overflow-hidden border-l border-divider bg-panel ${
          narrow ? 'absolute inset-x-0 bottom-[92px] z-20 max-h-[65%] border-t shadow-[var(--popover-shadow)]' : 'col-start-2 row-start-2 row-end-4'
        } ${stackShown && (view === 'design' || view === 'review') ? '' : 'hidden'}`}
      >
        <SceneList
          className={part('scene')}
          partLabel={partLabel}
          template={template}
          params={subject?.params ?? {}}
          twin={twin}
          layers={layers}
          onLayers={onLayers}
          selected={sceneSelected}
          onSelect={(item) => setSceneChoice(item)}
          references={references}
          onReference={(id, visible) =>
            setReferences((rs) => (visible === null ? rs.filter((r) => r.id !== id) : rs.map((r) => (r.id === id ? { ...r, visible } : r))))
          }
        />
        <div className={`flex min-h-0 flex-1 flex-col ${narrow && mobileTab === 'scene' ? 'hidden' : ''}`}>
          {view === 'review' ? (
            <h2 className="pane-title border-b border-divider px-4 py-2">Review a design</h2>
          ) : (
            <div role="tablist" aria-label="Inspector" className="flex gap-1 border-b border-divider px-3 py-1.5">
              {tab(inspectorTab === 'caliper', () => setInspectorTab('caliper'), 'Caliper')}
              {tab(inspectorTab === 'settings', () => setInspectorTab('settings'), 'Settings')}
            </div>
          )}
          <div ref={inspector} className="min-h-0 flex-1 overflow-y-auto p-4">
            {/* every pane stays mounted, so the brief, the device and a running review survive switching */}
            <div className={`flex flex-col gap-5 ${view === 'review' || inspectorTab !== 'caliper' ? 'hidden' : ''}`}>
              <div className={`flex flex-col gap-5 ${part('brief')}`}>
                <RequestForm twins={twins} twinsError={twinsError} deviceId={deviceId} onDevice={setDeviceId} onRun={onRun} onStop={onStop} busy={busy} running={running} question={question} demoN={status?.demo?.n} resetKey={resetKey} replay={replay ? { request: recording?.request ?? '', n: recording?.n ?? null, onPlay: () => recording && playRecording(recording) } : null} voice={voiceOn} micActive={view === 'design' && inspectorTab === 'caliper'} />
                {replacedBy !== null && replacedBy === runId && (
                  <p role="status" className="-mt-3 text-[0.8125rem] text-secondary">
                    Stopped the previous run and started this one.
                  </p>
                )}
                {(startError || info?.error) && (
                  <p role="alert" className="-mt-3 text-[0.8125rem] text-error">
                    {startError ?? `The run stopped early: ${info?.error}`}
                  </p>
                )}
                <SpecLine sheet={run.sheet} twin={runTwin} />
                <RunSummary tally={history.tally} source={info?.source} gx10={host.gx10} label={runLabel} />
                {voice?.call_enabled && <CallMePanel status={voice} runId={runId} finished={finished} />}
              </div>
              <Suggestions
                rounds={designer && !reviewed ? (history.tries[designer.id] ?? []) : []}
                passed={designer?.status === 'passed'}
                hasDesigner={!!designer && !reviewed}
              />
              <div className={part('checks')}>
                <ReportPanel
                  report={report}
                  template={template}
                  heading={heading}
                  designer={reviewed ? null : designer}
                  sheet={reviewed ? null : run.sheet}
                  repairs={designer && !reviewed ? (history.repairs[designer.id] ?? []) : []}
                  emptyNote={reviewed ? "The review's own measurements are in the Review view." : undefined}
                />
              </div>
              {(designer || reviewed) && (
                <DownloadMenu
                  apiBase={API_URL}
                  designId={
                    reviewed
                      ? null
                      : design
                        ? design.id
                        : designer?.last && runId
                          ? // the loop's own name for a designer's best design after an iteration (api/recorder.py)
                            `${runId}-d${String(designer.id).padStart(2, '0')}i${designer.last.iteration}`
                          : null
                  }
                  passed={!reviewed && !!design}
                  stl={stl}
                  review={reviewed ? { id: reviewed.id, template: reviewed.template, stlUrl: reviewed.stl_url } : null}
                />
              )}
              {/* print checks only exist for a mesh: a passed design, or a review's best design */}
              {reviewed?.stl_url ? (
                <PrintPanel apiBase={API_URL} reviewId={reviewed.id} />
              ) : design && hasStl === true ? (
                <PrintPanel apiBase={API_URL} designId={design.id} />
              ) : (
                <p className="text-[0.8125rem] text-secondary">Print files are made for passing designs.</p>
              )}
              <RunLog events={history.events} onSelect={selectDesigner} selected={reviewed ? null : selectedId} />
            </div>
            <div className={`flex flex-col gap-5 ${view !== 'review' && inspectorTab === 'settings' ? '' : 'hidden'}`}>
              <Switch on={present} onChange={setPresent} label="Present mode" hint="Bigger type for the ZenScreen read from about 2 m. Key: P." />
              <Switch on={activityOpen} onChange={setActivityOpen} label="On-chip activity" hint="GPU and CPU over the run, above the status bar." />
              <fieldset className="flex flex-col gap-1.5">
                <legend className="mb-1 text-[0.875rem] font-medium">Theme</legend>
                {(['light', 'dark', 'system'] as const).map((t) => (
                  <label key={t} className="flex cursor-pointer items-center gap-2 text-[0.8125rem]">
                    <input type="radio" name="theme" checked={theme === t} onChange={() => setTheme(t)} className="size-4 accent-[var(--blue)]" />
                    {t === 'system' ? 'Same as the system' : t === 'light' ? 'Light' : 'Dark'}
                  </label>
                ))}
              </fieldset>
              {voice && voiceOn && <VoiceSettings status={voice} />}
            </div>
            {reviewVisited && (
              <div className={`min-w-0 [&_label]:max-w-full [&_select]:max-w-full ${view === 'review' ? '' : 'hidden'}`}>
                <ReviewPanel apiBase={API_URL} onShowDesign={showReviewed} onResult={setReviewResult} offline={replay} incoming={reviewIncoming}
                  voice={voiceOn ? ({ result, canRun, run }) => <ReviewVoice result={result} canRun={canRun} onRun={run} active={view === 'review'} /> : undefined} />
                {reviewResult && (
                  <div className="mt-4">
                    <DownloadMenu
                      apiBase={API_URL}
                      designId={null}
                      passed={false}
                      stl={{ reason: 'No STL for this review' }}
                      review={{ id: reviewResult.review_id, template: reviewResult.best_template, stlUrl: reviewResult.stl_url }}
                    />
                  </div>
                )}
                <div className="mt-5">
                  {reviewResult?.stl_url ? (
                    <PrintPanel apiBase={API_URL} reviewId={reviewResult.review_id} />
                  ) : (
                    <p className="text-[0.8125rem] text-secondary">Print files are made for passing designs.</p>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      </aside>

      {!narrow && view !== 'results' && (
        <div className="col-start-1 row-start-3 min-h-0 min-w-0">
          <DesignGrid run={run} selected={reviewed ? null : selectedId} onSelect={selectDesigner} started={runId !== null} pngFor={pngFor} fixesFor={fixesFor} />
        </div>
      )}

      {narrow && (
        <>
          {mobileTab === 'proposals' && (
            <div className="absolute inset-x-0 bottom-[92px] z-20 h-[117px] shadow-[var(--popover-shadow)]">
              <DesignGrid run={run} selected={reviewed ? null : selectedId} onSelect={selectDesigner} started={runId !== null} pngFor={pngFor} fixesFor={fixesFor} />
            </div>
          )}
          <nav aria-label="Panels" className="col-start-1 row-start-3 flex items-center justify-around border-t border-divider bg-chrome">
            {(['scene', 'brief', 'checks', 'proposals'] as const).map((p) =>
              tab(mobileTab === p, () => setMobileTab(mobileTab === p ? null : p), p.charAt(0).toUpperCase() + p.slice(1)),
            )}
          </nav>
        </>
      )}

      <div className="col-span-full row-start-4 min-w-0">
        <ChipDashboard
          telemetry={telemetry}
          reach={reach}
          host={barHost}
          replay={replay || status?.replay === true || info?.source === 'replay'}
          elapsed={runId ? run.t : null} activityOpen={activityOpen} onActivity={() => setActivityOpen(!activityOpen)}
          voice={voiceOn ? <NarrateControl on={narrate} onChange={setNarrate} /> : undefined} />
      </div>

      {activityOpen && (
        <section
          aria-label="On-chip activity"
          className="absolute right-4 bottom-[52px] z-30 w-[min(960px,calc(100%-2rem))] rounded-[4px] border border-divider bg-surface p-3"
          style={{ boxShadow: 'var(--popover-shadow)' }}
        >
          <div className="mb-2 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
            <h2 className="pane-title">On-chip activity</h2>
            <div className="flex flex-col items-end text-[0.8125rem]">
              {runId ? (
                <>
                  <BothBusySentence samples={history.samples} done={history.tally.doneT !== null} />
                  <CpuOverlapSentence samples={history.samples} />
                </>
              ) : (
                <span className="text-secondary">Start a run to see the GPU and CPU over time.</span>
              )}
            </div>
          </div>
          {runId && timeline(present ? 72 : 56)}
        </section>
      )}

      {/* outside the right stack: on a phone or a closed tablet drawer that stack is hidden, and so was this */}
      {imported && (
        <ImportDialog
          apiBase={API_URL}
          meta={imported}
          twins={twins}
          onMeta={setImported}
          onClose={() => setImported(null)}
          onTwin={(t) => {
            setImported(null)
            void reloadTwins(t.id)
            setView('design')
          }}
          onReview={(job) => {
            setImported(null)
            setReviewIncoming({ key: Date.now(), ...job })
            setReviewVisited(true)
            setView('review')
          }}
          onReference={(ref) => {
            setImported(null)
            setReferences((rs) => [...rs.filter((r) => r.id !== ref.id), { ...ref, visible: true }])
          }}
        />
      )}
    </div>
  )
}
