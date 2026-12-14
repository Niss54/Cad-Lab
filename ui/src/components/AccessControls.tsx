import { useEffect, useState } from 'react'
import { probeStatus, switchTo, type Backend } from '../backend'
import type { Recording } from '../replay'

const when = (iso: string) => {
  const d = new Date(iso)
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZoneName: 'short' })
}

// asks /status every 30 s while the tab shows; true once the GX10 answers again
function useGx10Back(watch: boolean): boolean {
  const [back, setBack] = useState(false)
  useEffect(() => {
    if (!watch || back) return
    let stopped = false
    const ask = async () => {
      if (document.hidden) return
      const status = await probeStatus()
      if (!stopped && status) setBack(true)
    }
    const timer = window.setInterval(ask, 30000)
    const onShow = () => !document.hidden && ask()
    document.addEventListener('visibilitychange', onShow)
    return () => {
      stopped = true
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', onShow)
    }
  }, [watch, back])
  return back
}

// the line across the top of the viewport: why this is a replay, and the way back to live
export function BackendBanner({ backend, recording, lost }: { backend: Backend; recording: Recording | null; lost: boolean }) {
  const [hidden, setHidden] = useState(false)
  const replay = backend.mode === 'replay'
  const back = useGx10Back(replay)
  if ((!replay && !lost) || (hidden && !back)) return null

  const action = (label: string, onClick: () => void) => (
    <button type="button" onClick={onClick} className="shrink-0 rounded-[4px] border border-current px-2 py-0.5 font-semibold hover:bg-surface/60">
      {label}
    </button>
  )
  const run = recording ? `${recording.runId}, ${when(recording.startedAt)}` : 'loading the recording…'
  // placed clear of the viewport's own controls: under the row with the picture switch, right of the view rail and
  // left of (on a phone, under) the view cube; a phone's drawers open over it
  return (
    <div role="status" className="absolute top-[6.5rem] right-2 left-[4.5rem] z-[15] flex sm:top-14 sm:right-36 sm:left-20 flex-wrap items-center gap-x-3 gap-y-1.5 rounded-[4px] border border-warning/40 bg-surface/95 px-3 py-2 text-[0.8125rem] text-ink shadow-[var(--popover-shadow)]">
      <p className="min-w-0 flex-1 basis-64">
        {replay ? (
          backend.why === 'offline' ? (
            <>
              <span className="font-semibold text-warning">The GX10 is offline:</span> showing a replay of a real run recorded on it ({run}). Live
              design runs locally on the GX10.
            </>
          ) : (
            <>
              <span className="font-semibold text-warning">Replay:</span> a real run recorded on the GX10 ({run}). Live design runs locally on the
              GX10.
            </>
          )
        ) : (
          <>
            <span className="font-semibold text-error">The GX10 stopped answering.</span> It may be restarting; this page keeps trying.
          </>
        )}
      </p>
      {replay && (back || backend.why === 'asked') && action(back ? 'GX10 is back: switch to live' : 'Switch to live', () => switchTo('live'))}
      {!replay && action('Show the replay', () => switchTo('replay'))}
      {replay && !back && (
        <button type="button" onClick={() => setHidden(true)} aria-label="Hide this message" className="shrink-0 px-1 text-secondary hover:text-ink">
          ✕
        </button>
      )}
    </div>
  )
}
