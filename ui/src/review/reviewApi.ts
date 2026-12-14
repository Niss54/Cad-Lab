// Calls and types for the review panel (POST /review and its pickers). Types mirror search/review.py and api/main.py.

import { API_URL, apiUrl } from '../backend'

// the same rule as src/api.ts: VITE_API_URL wins; a built UI served by the API itself talks to its own origin
export const DEFAULT_API_BASE: string = API_URL

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function call<T>(base: string, path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(apiUrl(path, base), init)
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    // FastAPI puts the reason in `detail`: a sentence for our own errors, a list for validation errors
    const detail = body?.detail
    const message = typeof detail === 'string' ? detail : detail ? `${res.status}: ${JSON.stringify(detail)}` : `${res.status} ${res.statusText}`
    throw new ApiError(res.status, message)
  }
  return res.json() as Promise<T>
}

export interface TwinOption {
  id: string
  name: string
  bbox_mm: number[]
}

export interface TaskOption {
  name: string
  device_id: string
  request: string
  part_type: string
}

// a real failed design from grammar/examples/review/, with the twin and task it came from
export interface ReviewExample {
  name: string
  twin_id: string
  task: string
  about: string
  template: unknown
}

// the best sample of one sweep
export interface Measure {
  checks_passed: number
  checks_total: number
  // a check name, or "passed"
  first_failure: string
  // the miss in `unit`; null when it passed or the check has no number
  violation: number | null
  unit: string
  reason: string
  pieces: number | null
  grams: number | null
  samples_passed: number
  samples: number
  params: Record<string, number>
}

export type Verdict = 'proven_fix' | 'improves' | 'no_gain' | 'bad_patch'

export interface ReviewedFix {
  kind: string
  issue: string
  evidence: string
  expected: string
  confidence: number
  change: { action: string; [field: string]: unknown }
  verdict: Verdict
  before_after: string
  after: Measure | null
  error: string | null
  notes: string[]
  template: unknown | null
  // not swept: a set_param inside the param's range, which the sweep already covered
  skipped: boolean
  // who proposed it: Qwen, the sweep's own samples, or the seat (the device moved along Z onto the part, measured)
  source?: 'qwen' | 'sweep' | 'seat' | 'bridge' | 'pose' | 'cut'
}

export interface ReviewRound {
  round: number
  baseline: Measure
  summary: string
  fixes: ReviewedFix[]
  // the fix carried on into the next round, or as the chain's last step
  applied: ReviewedFix | null
  qwen_calls: number
  error: string | null
  // the escalation round after one with no gain: ops changes only
  structural?: boolean
  // which pieces overlap the device, where and by how much (what Qwen was told)
  collision_report?: string | null
  // what seating the device along Z measured
  seat_note?: string | null
}

export interface ReviewResponse {
  review_id: string
  baseline: Measure
  summary: string
  fixes: ReviewedFix[]
  best_template: unknown | null
  seconds: number
  qwen_calls: number
  error: string | null
  rounds: ReviewRound[]
  final: Measure | null
  // e.g. "collision 16,202 mm3 -> passes (92.8 g); checks passed 2/10 -> 10/10; round 1: proven_fix (seat)"
  chain: string
  // "passes", "no fix improved", "time limit", "rounds used up" or "recommender failed"
  stopped: string
  // fixes never swept because the sweep had already covered them; 0 is the goal
  wasted_fixes?: number
  // the best patched design's mesh and render, as paths on the API (null when no fix improved it)
  stl_url: string | null
  png_url: string | null
}

export interface ReviewRequest {
  template: unknown
  twin_id: string
  task: string | null
  rounds?: number
}

export const getTwins = (base: string) => call<TwinOption[]>(base, '/twins')
export const getTasks = (base: string) => call<TaskOption[]>(base, '/tasks')
export const getExamples = (base: string) => call<ReviewExample[]>(base, '/review/examples')

// waits for the whole review (minutes): no timeout of our own
export const postReview = (base: string, body: ReviewRequest) =>
  call<ReviewResponse>(base, '/review', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })

// a patch op in a few words; every value is the op's own
export function describeChange(change: { action: string; [field: string]: unknown }): string {
  const c = change as Record<string, any>
  switch (change.action) {
    case 'set_param':
      return `set ${c.name} to ${c.value}`
    case 'set_range':
      return `let ${c.name} range ${c.min} to ${c.max}`
    case 'add_param':
      return `add parameter ${c.param?.name ?? ''}`.trim()
    case 'replace_op':
      return `rebuild ${c.id} as a ${c.op?.op ?? 'new op'}`
    case 'insert_ops':
      return `add ${(c.ops ?? []).map((o: { op: string; id: string }) => `${o.op} ${o.id}`).join(', ')} after ${c.after_id}`
    case 'remove_op':
      return `remove ${c.id}`
    case 'set_pose':
      return 'move the device'
    default:
      return change.action
  }
}

// one line for a sweep's best sample, from its own numbers
export function measureLine(m: Measure): string {
  const head = m.first_failure === 'passed' ? 'passes every check' : `first failure: ${m.first_failure}`
  const parts = [head, `${m.checks_passed}/${m.checks_total} checks`]
  // a step with no sweep has no samples to count
  if (m.samples > 0) parts.push(`${m.samples_passed}/${m.samples} samples pass`)
  // rounded for reading; the unrounded value is in the result
  if (m.violation !== null) parts.push(`miss ${m.violation.toLocaleString('en-US', { maximumFractionDigits: 1 })} ${m.unit}`.trim())
  if (m.pieces !== null) parts.push(`${m.pieces} pieces`)
  if (m.grams !== null) parts.push(`${m.grams} g`)
  return parts.join(', ')
}
