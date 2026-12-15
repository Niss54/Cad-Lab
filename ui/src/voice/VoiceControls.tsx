import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode, type SVGProps } from 'react'
import type { ReviewResponse } from '../review/reviewApi'
import { reviewSentences } from './narrate'
import { speaker } from './speaker'
import { callMe, reviewCommand, transcribe, type CallResult, type VoiceStatus } from './voiceApi'

// the longest spoken request; /voice/transcribe refuses longer ones too
export const MAX_RECORD_S = 30

type IconProps = Omit<SVGProps<SVGSVGElement>, 'children'> & { size?: number }
function Svg({ size = 16, children, ...props }: IconProps & { children: ReactNode }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.75} strokeLinecap="round" strokeLinejoin="round" aria-hidden {...props}>
      {children}
    </svg>
  )
}
export const IconMic = (p: IconProps) => (
  <Svg {...p}>
    <rect x="9" y="3" width="6" height="11" rx="3" />
    <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
  </Svg>
)
export const IconSpeaker = (p: IconProps) => (
  <Svg {...p}>
    <path d="M4 10v4h4l5 4V6L8 10z" />
    <path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12" />
  </Svg>
)
export const IconMute = (p: IconProps) => (
  <Svg {...p}>
    <path d="M4 10v4h4l5 4V6L8 10z" />
    <path d="M17 9l5 6M22 9l-5 6" />
  </Svg>
)
export const IconPhone = (p: IconProps) => (
  <Svg {...p}>
    <path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2z" />
  </Svg>
)

// why this page can't record, or null when it can (browsers only give the mic to https and localhost)
export function micBlocked(): string | null {
  if (!window.isSecureContext) return 'The microphone only works on https or localhost: on the GX10 open http://localhost:8080 (scripts/kiosk.sh does).'
  if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') return "This browser can't record audio."
  return null
}

function recordingType(): string {
  for (const t of ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/webm', 'audio/ogg']) {
    if (MediaRecorder.isTypeSupported?.(t)) return t
  }
  return ''
}

type Mic = { state: 'idle' } | { state: 'recording'; started: number } | { state: 'sending' } | { state: 'error'; message: string }

// records up to 30 s from the mic and hands the transcript to onText
function useRecorder(onText: (text: string) => void) {
  const [mic, setMic] = useState<Mic>({ state: 'idle' })
  const rec = useRef<{ recorder: MediaRecorder; stream: MediaStream; started: number; timer: number } | null>(null)
  const onTextRef = useRef(onText)
  onTextRef.current = onText

  const stop = () => {
    const r = rec.current
    if (r && r.recorder.state !== 'inactive') r.recorder.stop()
  }

  const start = async () => {
    if (rec.current) return
    const blocked = micBlocked()
    if (blocked) {
      setMic({ state: 'error', message: blocked })
      return
    }
    let stream: MediaStream
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    } catch (err) {
      setMic({ state: 'error', message: `No microphone: ${(err as Error).message}` })
      return
    }
    const type = recordingType()
    const recorder = new MediaRecorder(stream, type ? { mimeType: type } : undefined)
    const chunks: Blob[] = []
    const started = Date.now()
    recorder.ondataavailable = (e) => {
      if (e.data.size) chunks.push(e.data)
    }
    recorder.onstop = async () => {
      const r = rec.current
      if (r) window.clearTimeout(r.timer)
      rec.current = null
      stream.getTracks().forEach((t) => t.stop())
      const seconds = (Date.now() - started) / 1000
      // a tap, not a request
      if (seconds < 0.4) {
        setMic({ state: 'idle' })
        return
      }
      setMic({ state: 'sending' })
      try {
        const text = await transcribe(new Blob(chunks, { type: recorder.mimeType || type || 'audio/webm' }), Math.min(seconds, MAX_RECORD_S))
        setMic({ state: 'idle' })
        if (text) onTextRef.current(text)
        else setMic({ state: 'error', message: "Didn't catch any words. Try again." })
      } catch (err) {
        setMic({ state: 'error', message: (err as Error).message })
      }
    }
    recorder.start()
    rec.current = { recorder, stream, started, timer: window.setTimeout(stop, MAX_RECORD_S * 1000) }
    setMic({ state: 'recording', started })
  }

  // the mic is let go if the page goes away mid-recording
  useEffect(
    () => () => {
      const r = rec.current
      if (!r) return
      window.clearTimeout(r.timer)
      r.recorder.onstop = null
      if (r.recorder.state !== 'inactive') r.recorder.stop()
      r.stream.getTracks().forEach((t) => t.stop())
    },
    [],
  )
  return { mic, start, stop }
}

function useTicker(on: boolean): number {
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    if (!on) return
    const t = window.setInterval(() => setNow(Date.now()), 250)
    return () => window.clearInterval(t)
  }, [on])
  return now
}

const typing = () => {
  const el = document.activeElement as HTMLElement | null
  return !!el && (el.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName))
}

// Click to start, click again to stop (30 s at most). With holdKey, holding that key talks too, when no box has focus.
export function MicButton({ onText, label, holdKey, active = true, note }: { onText: (text: string) => void; label: string; holdKey?: string; active?: boolean; note?: string | null }) {
  const { mic, start, stop } = useRecorder(onText)
  const recording = mic.state === 'recording'
  const now = useTicker(recording)
  const holding = useRef(false)

  useEffect(() => {
    if (!holdKey || !active) return
    const down = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() !== holdKey || e.repeat || e.ctrlKey || e.metaKey || e.altKey || typing()) return
      e.preventDefault()
      holding.current = true
      void start()
    }
    const up = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() !== holdKey || !holding.current) return
      holding.current = false
      stop()
    }
    window.addEventListener('keydown', down)
    window.addEventListener('keyup', up)
    return () => {
      window.removeEventListener('keydown', down)
      window.removeEventListener('keyup', up)
    }
  })

  const left = recording ? Math.max(0, MAX_RECORD_S - Math.floor((now - mic.started) / 1000)) : MAX_RECORD_S
  const hint = holdKey ? ` (or hold ${holdKey.toUpperCase()})` : ''
  return (
    <span className="inline-flex min-w-0 items-center gap-2">
      <button
        type="button"
        onClick={() => (recording ? stop() : void start())}
        disabled={mic.state === 'sending'}
        aria-pressed={recording}
        aria-label={recording ? 'Stop recording' : label}
        title={recording ? 'Stop recording' : `${label}${hint}`}
        className={`ctl grid size-7 shrink-0 place-items-center ${recording ? 'border-error text-error' : ''}`}
      >
        <IconMic size={15} />
      </button>
      {recording && (
        <span className="flex items-center gap-1.5 text-[0.75rem] text-error" role="status">
          <span className="size-2 animate-pulse rounded-full bg-error" aria-hidden />
          Listening… <span className="num">{left} s</span>
        </span>
      )}
      {mic.state === 'sending' && (
        <span className="text-[0.75rem] text-secondary" role="status">
          Transcribing…
        </span>
      )}
      {mic.state === 'error' && (
        <span className="min-w-0 text-[0.75rem] text-error" role="alert">
          {mic.message}
        </span>
      )}
      {mic.state === 'idle' && note && <span className="min-w-0 text-[0.75rem] text-secondary">{note}</span>}
    </span>
  )
}

function useSpeaker() {
  const snapshot = useRef({ current: speaker.current, muted: speaker.muted, error: speaker.error })
  return useSyncExternalStore(
    (fn) => speaker.subscribe(fn),
    () => {
      const s = snapshot.current
      if (s.current !== speaker.current || s.muted !== speaker.muted || s.error !== speaker.error) {
        snapshot.current = { current: speaker.current, muted: speaker.muted, error: speaker.error }
      }
      return snapshot.current
    },
  )
}

// the status bar's Narrate toggle (off by default) and Mute, which silences every voice on the page
export function NarrateControl({ on, onChange }: { on: boolean; onChange: (on: boolean) => void }) {
  const { current, muted, error } = useSpeaker()
  return (
    <span className="flex shrink-0 items-center gap-1.5">
      <button
        type="button"
        onClick={() => {
          if (on) speaker.stop()
          onChange(!on)
        }}
        aria-pressed={on}
        title={error ?? (on ? 'Stop narrating the run' : 'Read the run out loud as it goes (ElevenLabs)')}
        className={`ctl flex h-7 items-center gap-1.5 px-2 text-[0.75rem] font-medium ${on ? 'border-blue text-blue-text' : ''}`}
      >
        <IconSpeaker size={15} />
        Narrate
        {current && <span className="size-1.5 animate-pulse rounded-full bg-blue" aria-label="speaking" />}
      </button>
      <button
        type="button"
        onClick={() => speaker.setMuted(!muted)}
        aria-pressed={muted}
        aria-label={muted ? 'Unmute Caliper' : 'Mute Caliper'}
        title={muted ? 'Unmute Caliper' : 'Mute Caliper'}
        className={`ctl grid size-7 place-items-center ${muted ? 'border-warning text-warning' : ''}`}
      >
        {muted ? <IconMute size={15} /> : <IconSpeaker size={15} />}
      </button>
      {error && on && <span className="max-w-[16rem] truncate text-error" title={error}>{error}</span>}
    </span>
  )
}

function loadFlag(key: string): boolean {
  try {
    return window.localStorage.getItem(key) === 'on'
  } catch {
    return false
  }
}
function saveFlag(key: string, on: boolean) {
  try {
    window.localStorage.setItem(key, on ? 'on' : 'off')
  } catch {
    // the setting still holds for this visit
  }
}

// "Call me when it's done" (off by default) and "Call me now" for the last finished run
export function CallMePanel({ status, runId, finished }: { status: VoiceStatus; runId: string | null; finished: boolean }) {
  const [auto, setAuto] = useState(() => loadFlag('caliper.callme'))
  const [state, setState] = useState<{ busy: boolean; result: CallResult | null; error: string | null }>({ busy: false, result: null, error: null })
  // runs this page already asked to call about (or that had finished before the toggle went on)
  const handled = useRef(new Set<string>())

  const ring = async (id: string, isAuto: boolean) => {
    setState({ busy: true, result: null, error: null })
    try {
      const result = await callMe(id, isAuto)
      setState({ busy: false, result, error: null })
    } catch (err) {
      setState({ busy: false, result: null, error: (err as Error).message })
    }
  }

  useEffect(() => {
    if (!auto || !finished || !runId || handled.current.has(runId)) return
    handled.current.add(runId)
    void ring(runId, true)
  }, [auto, finished, runId])

  const toggle = (on: boolean) => {
    // turning it on after a run ended doesn't ring for that run; "Call me now" does
    if (on && finished && runId) handled.current.add(runId)
    setAuto(on)
    saveFlag('caliper.callme', on)
  }

  const r = state.result
  return (
    <section aria-label="Phone call" className="flex flex-col gap-2">
      <label className="flex cursor-pointer items-start gap-3">
        <input type="checkbox" checked={auto} onChange={(e) => toggle(e.target.checked)} className="mt-0.5 size-4 shrink-0 accent-[var(--blue)]" />
        <span className="flex flex-col">
          <span className="text-[0.875rem] font-medium">Call me when it's done</span>
          <span className="text-[0.8125rem] text-secondary">
            Rings <span className="num">{status.phone}</span> once per run. Caliper reads the result and answers questions about it.
          </span>
        </span>
      </label>
      <button
        type="button"
        disabled={!runId || !finished || state.busy}
        onClick={() => runId && ring(runId, false)}
        title={!runId || !finished ? 'Available once a run has finished' : `Call ${status.phone} about ${runId}`}
        className="ctl flex h-8 items-center gap-2 self-start px-3 text-[0.8125rem] font-medium disabled:cursor-not-allowed disabled:text-muted"
      >
        <IconPhone size={15} />
        {state.busy ? 'Calling…' : 'Call me now'}
      </button>
      {r?.called && (
        <p className="text-[0.8125rem] text-secondary" role="status">
          Calling <span className="num">{r.phone}</span>. It opens with: “{r.summary}”
        </p>
      )}
      {r && !r.called && <p className="text-[0.8125rem] text-secondary">No new call: {r.reason}.</p>}
      {state.error && (
        <p className="text-[0.8125rem] text-error" role="alert">
          {state.error}
        </p>
      )}
    </section>
  )
}

// the Review view's mic ("review it", "read it") and Read aloud
export function ReviewVoice({ result, canRun, onRun, active }: { result: ReviewResponse | null; canRun: boolean; onRun: () => void; active: boolean }) {
  const [heard, setHeard] = useState<string | null>(null)
  const read = () => {
    if (!result) return
    speaker.stop()
    void speaker.sayAll(reviewSentences(result))
  }
  const onText = (text: string) => {
    const cmd = reviewCommand(text)
    if (cmd === 'review' && canRun) {
      setHeard(null)
      onRun()
    } else if (cmd === 'read' && result) {
      setHeard(null)
      read()
    } else setHeard(`Heard “${text}”. Say “review it” or “read it”.`)
  }
  return (
    <span className="flex min-w-0 flex-wrap items-center gap-2">
      <MicButton onText={onText} label="Say “review it” or “read it”" holdKey="v" active={active} note={heard} />
      {result && (
        <button type="button" onClick={read} className="ctl flex h-7 items-center gap-1.5 px-2 text-[0.75rem] font-medium">
          <IconSpeaker size={15} />
          Read aloud
        </button>
      )}
    </span>
  )
}

// Settings: what voice is and what leaves the GX10
export function VoiceSettings({ status }: { status: VoiceStatus }) {
  const blocked = micBlocked()
  return (
    <section aria-label="Voice" className="flex flex-col gap-1.5">
      <h3 className="text-[0.875rem] font-medium">Voice</h3>
      <p className="text-[0.8125rem]">{status.privacy}</p>
      <p className="text-[0.8125rem] text-secondary">Hold V to talk when no box has focus. Narrate is in the status bar.</p>
      {blocked && <p className="text-[0.8125rem] text-warning">{blocked}</p>}
    </section>
  )
}
