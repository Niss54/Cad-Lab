import { useEffect, useState } from 'react'
import { IconMic } from './VoiceControls'

// "Talk to Caliper": ElevenLabs' own agent widget, for a spoken conversation that designs a part live on the GX10.
// ElevenLabs is the voice only; the agent's words come from Qwen on the GX10 and its facts from Caliper's tools.
// The widget's script loads only when someone opens it, so the page talks to nobody else until then.
const WIDGET_SRC = 'https://unpkg.com/@elevenlabs/convai-widget-embed@0.18.2/dist/index.js'

function loadWidget(): Promise<void> {
  if (customElements.get('elevenlabs-convai')) return Promise.resolve()
  return new Promise((resolve, reject) => {
    const s = document.createElement('script')
    s.src = WIDGET_SRC
    s.async = true
    s.onload = () => resolve()
    s.onerror = () => reject(new Error("the voice widget didn't load"))
    document.head.appendChild(s)
  })
}

// agentId: the Caliper Talk agent (GET /voice/status talk_agent, or VITE_TALK_AGENT_ID on the public site)
export default function TalkButton({ agentId, compact }: { agentId: string | null; compact: boolean }) {
  const [open, setOpen] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    loadWidget().catch((e: Error) => {
      setError(e.message)
      setOpen(false)
    })
  }, [open])

  // a microphone only works on https or on the GX10 itself (localhost)
  if (!agentId || !window.isSecureContext) return null
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-pressed={open}
        aria-label="Talk to Caliper"
        title={error ?? 'Talk to Caliper: say what you need and it designs it on the GX10'}
        className={`ctl flex h-8 shrink-0 items-center gap-1.5 px-2 text-[0.8125rem] font-medium ${open ? 'border-blue text-blue-text' : ''}`}
      >
        <IconMic size={16} />
        {!compact && 'Talk to Caliper'}
      </button>
      {open && <elevenlabs-convai agent-id={agentId} variant="expanded" />}
    </>
  )
}

declare module 'react' {
  // eslint-disable-next-line @typescript-eslint/no-namespace
  namespace JSX {
    interface IntrinsicElements {
      'elevenlabs-convai': { 'agent-id': string; variant?: string }
    }
  }
}
