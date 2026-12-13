// Which backend this page talks to, decided once on load: the GX10 live, or the replay bundled with the site.

// VITE_API_URL wins; a built UI served by the API itself talks to its own origin
export const API_URL: string = (
  import.meta.env.VITE_API_URL || (import.meta.env.DEV ? 'http://169.233.72.176:8080' : window.location.origin)
).replace(/\/$/, '')

// what GET /status says; host, machine and call_allowed are optional (older backends don't send them)
export interface ServerStatus {
  live_run?: string | null
  review?: string | null
  replay?: boolean
  demo?: { n?: unknown }
  host?: unknown
  hostname?: unknown
  machine?: unknown
  arch?: unknown
  // whether this client may ask for a phone call: true only on the GX10 itself or its local network
  call_allowed?: boolean
}

export type Mode = 'live' | 'replay'

export interface Backend {
  mode: Mode
  // the GX10's /status when live
  status: ServerStatus | null
  // why it's a replay: the GX10 didn't answer, or the page was opened with #replay
  why: 'offline' | 'asked' | null
}

let current: Backend = { mode: 'live', status: null, why: null }

export const backend = (): Backend => current

export const isReplay = () => current.mode === 'replay'

// where the build put the static copies (ui/scripts/build_static_data.mjs)
const STATIC = `${import.meta.env.BASE_URL}static`

// the bundled copy of a read-only API path, or null when only the GX10 can answer it
export function staticUrl(path: string): string | null {
  const p = path.split('?')[0]
  let m: RegExpMatchArray | null
  if (p === '/twins') return `${STATIC}/twins.json`
  if (p === '/tasks') return `${STATIC}/tasks.json`
  if (p === '/review/examples') return `${STATIC}/review_examples.json`
  if (p === '/results') return `${STATIC}/results.json`
  if ((m = p.match(/^\/results\/files\/([^/]+)$/))) return `${STATIC}/results/${m[1]}`
  if ((m = p.match(/^\/designs\/([^/]+)\/(png|stl)$/))) return `${STATIC}/designs/${m[1]}.${m[2]}`
  if ((m = p.match(/^\/designs\/([^/]+)\/print$/))) return `${STATIC}/print/${m[1]}.json`
  if ((m = p.match(/^\/designs\/([^/]+)\/print\.(stl|3mf|md)$/))) return `${STATIC}/print/${m[1]}_print.${m[2]}`
  if ((m = p.match(/^\/designs\/([^/]+)\/(report\.json|template\.json|dims\.csv)$/))) return `${STATIC}/designs/${m[1]}.${m[2]}`
  if (p === '/runs') return `${STATIC}/runs.json`
  // the one recorded run is the only run a replay knows
  if (/^\/runs\/[^/]+$/.test(p)) return `${STATIC}/run.json`
  return null
}

// a path on the API, or its bundled copy during a replay; base lets a panel point at another backend when live
export function apiUrl(path: string, base: string = API_URL): string {
  if (current.mode === 'replay') return staticUrl(path) ?? `${base.replace(/\/$/, '')}${path}`
  return `${base.replace(/\/$/, '')}${path}`
}

// on Vercel, VITE_STATUS_PROXY=/api/gx10: a same-origin function asks the tunnel, so an offline GX10 is a plain
// {"online": false} instead of a failed cross-origin request (ui/api/gx10.js)
const STATUS_PROXY: string = import.meta.env.VITE_STATUS_PROXY || ''

// GET /status, or null when the GX10 doesn't answer in time (offline, tunnel down, asleep)
export async function probeStatus(timeoutMs = 4000): Promise<ServerStatus | null> {
  if (STATUS_PROXY) {
    try {
      const res = await fetch(STATUS_PROXY, { signal: AbortSignal.timeout(timeoutMs + 1000), cache: 'no-store' })
      const body = res.ok ? await res.json() : null
      if (body && typeof body.online === 'boolean') return body.online ? (body.status as ServerStatus) : null
    } catch {
      // the function is missing or broken: ask the GX10 directly below
    }
  }
  try {
    const res = await fetch(`${API_URL}/status`, { signal: AbortSignal.timeout(timeoutMs), cache: 'no-store' })
    if (!res.ok) return null
    const body = await res.json()
    return body && typeof body === 'object' && 'live_run' in body ? (body as ServerStatus) : null
  } catch {
    return null
  }
}

export async function decideBackend(): Promise<Backend> {
  if (window.location.hash === '#replay') current = { mode: 'replay', status: null, why: 'asked' }
  else {
    const status = await probeStatus()
    current = status ? { mode: 'live', status, why: null } : { mode: 'replay', status: null, why: 'offline' }
  }
  return current
}

// switching reloads the page, so every panel starts again on the other backend
export function switchTo(mode: Mode) {
  const url = new URL(window.location.href)
  url.hash = mode === 'replay' ? 'replay' : ''
  window.history.replaceState(null, '', url.toString().replace(/#$/, ''))
  window.location.reload()
}
