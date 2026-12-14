import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { warmUp, type RunRequest } from '../api'
import type { DeviceTwin, RunQuestion } from '../types'
import { MicButton } from '../voice/VoiceControls'
import { isRunCommand } from '../voice/voiceApi'
import { approximate, approximateNote, twinLabel } from './FeatureTree'
import { IconPlay } from './icons'

// the device list's first choice and the default: no device picked, so the server reads it from the task. No twin
// id can look like this
export const FROM_REQUEST = '@request'

// hints only: a click fills the task box and sets the device back to "From the request", since each sentence says
// what it fits (if anything) itself
const EXAMPLES: { label: string; text: string }[] = [
  { label: 'Screen stand', text: 'A desk stand for my ASUS ZenScreen MB169CK at 70 degrees with the USB-C port open' },
  { label: 'Phone stand', text: 'A desk stand for my phone. The phone is 71 mm wide, 147 mm tall and 8 mm thick.' },
  { label: 'Cable clip', text: 'A clip that holds a 6 mm cable against the edge of a desk' },
  { label: 'Cup', text: 'A small cup with a handle' },
]

// the longest request POST /runs takes (api/main.py RunRequest)
const MAX_REQUEST = 2000

interface Props {
  twins: DeviceTwin[] | null
  twinsError: string | null
  // a twin's id, FROM_REQUEST, or '' until the device list has loaded
  deviceId: string
  onDevice: (id: string) => void
  // send the request; during a run the server stops that run and starts this one
  onRun: (req: RunRequest) => void
  // stop this page's run
  onStop: () => void
  // the POST is on its way, or this page's run is still going
  busy: boolean
  running: boolean
  // what the server asked instead of starting a run, until the next request is sent
  question: RunQuestion | null
  // DEMO_N from GET /status, once it has answered
  demoN: unknown
  // "+ New design" bumps this: the brief empties and takes the focus; the device and designer count stay
  resetKey?: number
  // the GX10 is offline: the recorded run's request, read-only, and a button that plays it again
  replay?: { request: string; n: number | null; onPlay: () => void } | null
  // Caliper Voice is on (GET /voice/status): show the mic; micActive lets holding V talk into this box
  voice?: boolean
  micActive?: boolean
}

type Warm = { state: 'idle' | 'warming' } | { state: 'warm'; seconds: number } | { state: 'failed'; message: string }

// the inspector's inputs: target device, design task, designers, warm-up and Run
export default function RequestForm({ twins, twinsError, deviceId, onDevice, onRun, onStop, busy, running, question, demoN, resetKey = 0, replay = null, voice = false, micActive = false }: Props) {
  // empty: the person says what to make
  const [request, setRequest] = useState('')
  // the one-line answer to the server's question
  const [answer, setAnswer] = useState('')
  // the server's demo setting (DEMO_N, from GET /status) once it answers; 8 until then or if it can't say
  const [n, setN] = useState(8)
  const edited = useRef(false)
  const [warm, setWarm] = useState<Warm>({ state: 'idle' })
  const form = useRef<HTMLFormElement>(null)
  const brief = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    if (!resetKey) return
    setRequest('')
    setAnswer('')
    brief.current?.focus()
  }, [resetKey])

  useEffect(() => {
    if (!edited.current && typeof demoN === 'number' && Number.isInteger(demoN) && demoN >= 1 && demoN <= 64) setN(demoN)
  }, [demoN])

  // a new question starts with an empty answer
  useEffect(() => {
    setAnswer('')
  }, [question])

  const send = (text: string) =>
    onRun({ request: text.trim(), device_id: deviceId === FROM_REQUEST ? null : deviceId, n_designers: n, mode: 'grammar' })

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (replay) return replay.onPlay()
    if (busy || !deviceId || !request.trim()) return
    send(request)
  }

  // Enter runs, like a one-line box; Shift+Enter still adds a line
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      e.currentTarget.form?.requestSubmit()
    }
  }

  // the answer goes on its own line under what was asked; the task box shows both and the request is sent again
  const sendAnswer = () => {
    const a = answer.trim()
    if (busy || !deviceId || !a) return
    const asked = request.trimEnd()
    const combined = asked ? `${asked}\n${a}` : a
    setRequest(combined)
    setAnswer('')
    send(combined)
  }

  // Enter in the answer box sends the answer, not the form as it stands
  const onAnswerKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') {
      e.preventDefault()
      sendAnswer()
    }
  }

  // reads the designers' long shared prompt into Qwen's cache, so the first designs of a run start sooner
  const onWarm = async () => {
    setWarm({ state: 'warming' })
    try {
      const { seconds } = await warmUp()
      setWarm({ state: 'warm', seconds })
    } catch (err) {
      setWarm({ state: 'failed', message: (err as Error).message })
    }
  }

  const fillExample = (ex: (typeof EXAMPLES)[number]) => {
    setRequest(ex.text)
    onDevice(FROM_REQUEST)
  }

  // a spoken request fills the box; "run it" or "go" on its own presses Run
  const onSpoken = (text: string) => {
    if (isRunCommand(text)) form.current?.requestSubmit()
    else setRequest(text.slice(0, MAX_REQUEST))
  }

  const twin = twins?.find((t) => t.id === deviceId) ?? null
  return (
    <form ref={form} onSubmit={submit} className="flex flex-col gap-4">
      <label className="flex flex-col gap-1">
        <span className="label">Target device</span>
        <select
          className="ctl h-8 w-full min-w-0 px-2"
          value={deviceId}
          onChange={(e) => onDevice(e.target.value)}
          disabled={!twins || replay !== null}
          title={approximateNote(twin) || undefined}
        >
          {!twins && <option value="">{twinsError ? 'Backend unreachable' : 'Loading…'}</option>}
          {twins && <option value={FROM_REQUEST}>From the request</option>}
          {twins?.map((t) => (
            <option key={t.id} value={t.id} title={approximateNote(t) || undefined}>
              {twinLabel(t)}
            </option>
          ))}
        </select>
        {twin && (
          <span className="num text-[0.75rem] leading-4 text-secondary" title={approximateNote(twin) || undefined}>
            {twin.bbox_mm.map((v) => Math.round(v)).join(' × ')} mm{approximate(twin) ? ` · approximate: ${approximateNote(twin)}` : ''}
          </span>
        )}
        {twins && deviceId === FROM_REQUEST && (
          <span className="text-[0.75rem] leading-4 text-secondary">Caliper reads the device, or that there is none, from the task.</span>
        )}
        {twinsError && (
          <span className="text-[0.8125rem] text-error" role="alert">
            {twinsError}
          </span>
        )}
      </label>
      <div className="flex flex-col gap-2">
        <label className="flex flex-col gap-1">
          {voice ? (
            <span className="flex min-h-7 items-center justify-between gap-2">
              <span className="label">Design task</span>
              <MicButton onText={onSpoken} label="Speak the design task" holdKey="v" active={micActive} />
            </span>
          ) : (
            <span className="label">Design task</span>
          )}
          <textarea
            ref={brief}
            placeholder="Describe the part: what it holds or does, and any sizes that matter"
            className="ctl w-full resize-none px-2 py-1.5 leading-[1.25rem] [overflow-wrap:anywhere]"
            rows={4}
            value={replay ? replay.request : request}
            readOnly={replay !== null}
            onChange={(e) => setRequest(e.target.value)}
            onKeyDown={onKey}
            maxLength={MAX_REQUEST}
            required
          />
          <span className="text-[0.75rem] leading-4 text-muted">
            {replay ? 'The request this recorded run was given on the GX10.' : 'Enter runs it, Shift+Enter adds a line.'}
          </span>
        </label>
        {question && !replay && (
          <div role="group" aria-label="A question about the task" className="flex flex-col gap-2 rounded-[4px] border border-blue/40 bg-blue-soft p-3 text-[0.8125rem] text-ink">
            <p role="status" className="[overflow-wrap:anywhere]">
              {question.question}
            </p>
            {/* the task and the answer together must still fit in one request */}
            <div className="flex gap-2">
              <input
                className="ctl h-8 min-w-0 flex-1 px-2"
                type="text"
                value={answer}
                onChange={(e) => setAnswer(e.target.value)}
                onKeyDown={onAnswerKey}
                maxLength={Math.max(0, MAX_REQUEST - request.trimEnd().length - 1)}
                placeholder="Your answer"
                aria-label="Your answer"
                autoFocus
              />
              <button type="button" onClick={sendAnswer} disabled={busy || !deviceId || !answer.trim()} className="ctl h-8 shrink-0 px-3 font-medium">
                Answer
              </button>
            </div>
          </div>
        )}
        {!replay && <div className="flex flex-wrap items-center gap-1">
          <span className="mr-1 text-[0.75rem] leading-6 text-muted">Examples</span>
          {EXAMPLES.map((ex) => (
            <button key={ex.label} type="button" title={ex.text} onClick={() => fillExample(ex)} className="ctl h-6 max-w-full truncate px-2 text-[0.75rem] leading-[1.375rem]">
              {ex.label}
            </button>
          ))}
        </div>}
      </div>
      <div className="flex items-end gap-2">
        <label className="flex w-20 shrink-0 flex-col gap-1">
          <span className="label">Designers</span>
          <input
            className="ctl num h-8 w-full px-2"
            type="number"
            min={1}
            max={64}
            value={replay ? (replay.n ?? '') : n}
            readOnly={replay !== null}
            onChange={(e) => {
              edited.current = true
              setN(Math.max(1, Math.min(64, Number(e.target.value) || 1)))
            }}
          />
        </label>
        {!replay && <button
          type="button"
          onClick={onWarm}
          disabled={warm.state === 'warming'}
          title={warm.state === 'failed' ? warm.message : "Load the designers' shared prompt into Qwen's cache before a run"}
          className={`ctl h-8 min-w-0 flex-1 truncate px-2 font-medium ${warm.state === 'failed' ? 'text-error' : ''}`}
        >
          {warm.state === 'warming'
            ? 'Warming up…'
            : warm.state === 'warm'
              ? `Warm (${warm.seconds.toFixed(1)} s)`
              : warm.state === 'failed'
                ? "Couldn't warm up Qwen"
                : 'Warm up'}
        </button>}
      </div>
      {warm.state === 'failed' && (
        <p className="-mt-2 text-[0.8125rem] text-error" role="alert">
          {warm.message}
        </p>
      )}
      {replay ? (
        <button
          type="submit"
          className="flex h-[2.625rem] items-center justify-center gap-2 self-start rounded-[4px] border border-blue bg-surface px-6 text-[0.875rem] font-semibold text-blue-text transition-colors hover:bg-blue-soft"
        >
          <IconPlay size={16} />
          {running ? 'Restart the replay' : 'Replay the recorded run'}
        </button>
      ) : (
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="submit"
          disabled={busy || !deviceId || !request.trim()}
          className="flex h-[2.625rem] items-center justify-center gap-2 rounded-[4px] border border-blue bg-surface px-6 text-[0.875rem] font-semibold whitespace-nowrap text-blue-text transition-colors hover:bg-blue-soft disabled:cursor-not-allowed disabled:border-field-border disabled:text-muted disabled:hover:bg-surface"
        >
          {/* next to Stop the long words don't fit the column: Stop dropped to a second line and the page jumped */}
          {busy && running ? (
            'Reading…'
          ) : (
            <>
              <IconPlay size={16} />
              {busy ? 'Reading the request…' : 'Run'}
            </>
          )}
        </button>
        {running && (
          <button
            type="button"
            onClick={onStop}
            className="flex h-[2.625rem] items-center justify-center rounded-[4px] border border-error bg-surface px-6 text-[0.875rem] font-semibold text-error transition-colors hover:bg-error/10"
          >
            Stop
          </button>
        )}
      </div>
      )}
    </form>
  )
}
