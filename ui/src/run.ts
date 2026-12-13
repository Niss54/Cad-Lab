import type { CheckReport, ConstraintSheet, DesignTemplate, RecommendationSet, RunEvent, Telemetry } from './types'

export type Status = 'generating' | 'sweeping' | 'fixing' | 'passed' | 'dead'

export interface IterationResult {
  iteration: number
  // the lineage's best report after this iteration
  report: CheckReport
  pngUrls: string[]
  kept: boolean
}

export interface Designer {
  id: number
  hint: string
  status: Status
  // 0 = the designer's own template, then one per fix
  iteration: number
  evaluated: number
  passed: number
  total: number
  // latest failure (compile error, failure summary or why it died); cleared on pass
  failure: string | null
  template: DesignTemplate | null
  // the latest recommendations and, once that iteration is done, its result
  recs: { iteration: number; set: RecommendationSet } | null
  last: IterationResult | null
  // run time t when it passed, for ordering
  passedAt: number | null
}

export interface Design {
  id: string
  designerId: number
  hint: string
  template: DesignTemplate | null
  report: CheckReport
  stlUrl: string
}

export interface RunState {
  sheet: ConstraintSheet | null
  designers: Record<number, Designer>
  designs: Design[]
  winners: string[] | null
  // latest event time seen, in run seconds
  t: number
  telemetry: Telemetry | null
}

export const emptyRun: RunState = { sheet: null, designers: {}, designs: [], winners: null, t: 0, telemetry: null }

const blank = (id: number, hint = ''): Designer => ({
  id,
  hint,
  status: 'generating',
  iteration: 0,
  evaluated: 0,
  passed: 0,
  total: 0,
  failure: null,
  template: null,
  recs: null,
  last: null,
  passedAt: null,
})

// passed and dead are final; late sweep numbers still update the counts
const settled = (d: Designer) => d.status === 'passed' || d.status === 'dead'

// in a live run a fix sweeps every recommended patch while the tile still reads "fixing";
// older recordings have no recommendations, and their next template starts a plain sweep
const stillFixing = (d: Designer) => d.status === 'fixing' && d.recs?.iteration === d.iteration

export function applyEvent(state: RunState, e: RunEvent): RunState {
  const t = Math.max(state.t, e.t)
  if (e.type === 'telemetry') {
    const { gpu_util, tok_per_s, cpu_cores, checks_per_s, mem_used_gb } = e
    return { ...state, t, telemetry: { gpu_util, tok_per_s, cpu_cores, checks_per_s, mem_used_gb } }
  }
  if (e.type === 'spec_ready') return { ...state, t, sheet: e.sheet }
  if (e.type === 'run_done') return { ...state, t, winners: e.winners }

  const prev = state.designers[e.designer_id] ?? blank(e.designer_id)
  const keep = (status: Status): Status => (settled(prev) ? prev.status : stillFixing(prev) ? 'fixing' : status)
  let next: Designer = prev
  let designs = state.designs
  switch (e.type) {
    case 'designer_started':
      next = blank(e.designer_id, e.hint)
      break
    case 'template_ready':
      // a new template starts a fresh sweep
      next = { ...prev, template: e.template, evaluated: 0, passed: 0, status: keep('sweeping') }
      break
    case 'sweep_progress':
      next = { ...prev, evaluated: e.evaluated, passed: e.passed, total: e.total, status: keep('sweeping') }
      break
    case 'compile_failed':
      next = { ...prev, failure: e.error }
      break
    case 'repair_started':
      next = { ...prev, status: 'fixing', failure: e.summary, iteration: e.attempt }
      break
    case 'recommendations_ready':
      next = { ...prev, status: settled(prev) ? prev.status : 'fixing', iteration: e.iteration, recs: { iteration: e.iteration, set: e.recs } }
      break
    case 'iteration_done':
      next = { ...prev, last: { iteration: e.iteration, report: e.report, pngUrls: e.png_urls, kept: e.kept } }
      break
    case 'designer_dead':
      next = { ...prev, status: 'dead', failure: e.reason }
      break
    case 'candidate_passed':
      next = { ...prev, status: 'passed', failure: null, passedAt: prev.passedAt ?? e.t }
      designs = [
        ...designs.filter((d) => d.id !== e.design_id),
        { id: e.design_id, designerId: e.designer_id, hint: prev.hint, template: prev.template, report: e.report, stlUrl: e.stl_url },
      ]
      break
  }
  return { ...state, t, designs, designers: { ...state.designers, [e.designer_id]: next } }
}

// passed tiles first, in the order they passed; then everyone else by id
export function sortedDesigners(state: RunState): Designer[] {
  return Object.values(state.designers).sort((a, b) => {
    if (a.passedAt !== null || b.passedAt !== null) {
      if (a.passedAt === null) return 1
      if (b.passedAt === null) return -1
      return a.passedAt - b.passedAt
    }
    return a.id - b.id
  })
}

// what a change does, in a few words
export function describeChange(change: { action: string; [k: string]: unknown }): string {
  const c = change as Record<string, any>
  switch (change.action) {
    case 'set_param':
      return `set ${c.name} to ${c.value}`
    case 'set_range':
      return `let ${c.name} range ${c.min} to ${c.max}`
    case 'add_param':
      return `add a parameter ${c.param?.name ?? ''}`.trim()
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
