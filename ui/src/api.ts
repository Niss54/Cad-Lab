import { API_URL, apiUrl, isReplay } from './backend'
import { ReplaySocket } from './replay'
import type { DeviceTwin, RunInfo, RunStart } from './types'

// VITE_API_URL wins; a built UI served by the API itself talks to its own origin (see backend.ts)
export { API_URL, apiUrl }

// an https API gives wss://
export const wsUrl = (path: string) => API_URL.replace(/^http/, 'ws') + path

// a run's event stream: the GX10's socket, or the recorded run played in the browser
export const openRunSocket = (runId: string): WebSocket =>
  isReplay()
    ? (new ReplaySocket(runId) as unknown as WebSocket)
    : new WebSocket(wsUrl(`/ws/runs/${encodeURIComponent(runId)}`))

async function getJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(apiUrl(path), init)
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    // FastAPI puts the reason in `detail`: a sentence for our own errors, a list for validation errors
    const detail = body?.detail
    const message = typeof detail === 'string' ? detail : detail ? `${res.status}: ${JSON.stringify(detail)}` : `${res.status} ${res.statusText}`
    throw new Error(message)
  }
  return res.json() as Promise<T>
}

export const fetchTwins = (signal?: AbortSignal) => getJson<DeviceTwin[]>('/twins', { signal })

export interface RunRequest {
  request: string
  // null: the server works out the device, or that there is none, from the request
  device_id: string | null
  n_designers: number
  // left out: the server picks the budget (180 s for a live run)
  time_budget_s?: number
  mode: 'grammar' | 'freeform'
}

// starts a run, replacing one that is going; or comes back with a question and starts nothing.
// The server reads the request with the LLM first, so this can take several seconds
export async function startRun(body: RunRequest): Promise<RunStart> {
  // read loosely: a server that sends both fields with one of them null still gets understood
  const res = await getJson<{ run_id?: string | null; question?: string | null; missing_info?: string[] | null }>('/runs', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (typeof res.run_id === 'string' && res.run_id) return { run_id: res.run_id }
  if (typeof res.question === 'string' && res.question) {
    return { question: res.question, missing_info: Array.isArray(res.missing_info) ? res.missing_info : [] }
  }
  throw new Error('the server sent neither a run nor a question')
}

// the run's own device, which GET /twins doesn't list when it was built from the person's numbers;
// null when the run has no device (404)
export async function fetchRunTwin(runId: string, signal?: AbortSignal): Promise<DeviceTwin | null> {
  // a recorded run is about a library device, which GET /twins already gave
  if (isReplay()) return null
  const res = await fetch(apiUrl(`/runs/${encodeURIComponent(runId)}/twin`), { signal })
  if (res.status === 404) return null
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
  return res.json() as Promise<DeviceTwin>
}

// POST /runs/{id}/cancel: the run's lineages stop and run_done follows on its socket; 409 if it isn't running
export const cancelRun = (runId: string) =>
  getJson<{ run_id: string; stopped: boolean }>(`/runs/${encodeURIComponent(runId)}/cancel`, { method: 'POST' })

export interface RunRecord {
  run: RunInfo
  // has_stl / has_png: the server has this design's mesh / render
  designs: { id: string; has_stl?: boolean; has_png?: boolean }[]
}

export const fetchRun = (runId: string) => getJson<RunRecord>(`/runs/${encodeURIComponent(runId)}`)

// warms Qwen's prompt cache with the designers' shared prompt; seconds it took
export const warmUp = () => getJson<{ seconds: number; prompt_tokens: number }>('/warmup', { method: 'POST' })
