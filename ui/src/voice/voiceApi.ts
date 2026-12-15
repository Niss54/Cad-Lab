// Calls for Caliper Voice (/voice/* on the API). Voice is optional: the UI shows it only when /voice/status says so.
import { useEffect, useState } from 'react'
import { API_URL } from '../api'

export interface VoiceStatus {
  enabled: boolean
  call_enabled: boolean
  // what leaves the GX10 and what doesn't, in the server's words
  privacy: string
  // the number calls ring, masked: ***-***-8088
  phone: string
  // the Talk to Caliper agent for the browser widget; "" or missing when there is none
  talk_agent?: string
}

export interface CallResult {
  called: boolean
  conversation_id?: string | null
  call_sid?: string | null
  // the first thing Caliper says on the phone
  summary?: string
  phone?: string
  // why an automatic call didn't ring (it already did for this run)
  reason?: string
}

async function failure(res: Response): Promise<Error> {
  const body = await res.json().catch(() => null)
  // FastAPI puts our own reason in `detail`
  const detail = body?.detail
  return new Error(typeof detail === 'string' ? detail : `${res.status} ${res.statusText}`)
}

// asked once per page load; null until it answers, and stays null for an API without /voice
export function useVoiceStatus(): VoiceStatus | null {
  const [status, setStatus] = useState<VoiceStatus | null>(null)
  useEffect(() => {
    const ctrl = new AbortController()
    fetch(`${API_URL}/voice/status`, { signal: ctrl.signal })
      .then((res) => (res.ok ? res.json() : null))
      .then((body: VoiceStatus | null) => setStatus(body))
      .catch(() => {})
    return () => ctrl.abort()
  }, [])
  return status
}

export async function transcribe(audio: Blob, seconds: number): Promise<string> {
  const form = new FormData()
  const ext = audio.type.includes('ogg') ? 'ogg' : audio.type.includes('wav') ? 'wav' : 'webm'
  form.append('audio', audio, `request.${ext}`)
  form.append('duration_s', seconds.toFixed(2))
  const res = await fetch(`${API_URL}/voice/transcribe`, { method: 'POST', body: form })
  if (!res.ok) throw await failure(res)
  return ((await res.json()) as { text: string }).text
}

export async function speak(text: string, signal?: AbortSignal): Promise<Blob> {
  const res = await fetch(`${API_URL}/voice/speak`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text }),
    signal,
  })
  if (!res.ok) throw await failure(res)
  return res.blob()
}

export async function callMe(runId: string, auto: boolean): Promise<CallResult> {
  const res = await fetch(`${API_URL}/voice/call`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ run_id: runId, auto }),
  })
  if (!res.ok) throw await failure(res)
  return res.json()
}

// "run it", "go", "Go ahead." and the like on their own press Run instead of filling the box
const RUN_WORDS = new Set(['run it', 'run', 'go', 'go ahead', 'run it now', 'go go'])
export const isRunCommand = (text: string) => RUN_WORDS.has(text.toLowerCase().replace(/[^a-z ]/g, '').replace(/\s+/g, ' ').trim())

// "review it" and "read it" in the Review view
const REVIEW_WORDS = new Set(['review it', 'review', 'run the review', 'run review', 'run it', 'go'])
const READ_WORDS = new Set(['read it', 'read', 'read it out', 'read it aloud', 'read the review', 'read aloud'])
export function reviewCommand(text: string): 'review' | 'read' | null {
  const t = text.toLowerCase().replace(/[^a-z ]/g, '').replace(/\s+/g, ' ').trim()
  return REVIEW_WORDS.has(t) ? 'review' : READ_WORDS.has(t) ? 'read' : null
}
