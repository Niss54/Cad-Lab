// Client for Adaptive CAD Performance Platform endpoints (/perf/* in api/perf.py)

import { API_URL, apiUrl } from '../backend'

export const DEFAULT_PERF_API_BASE: string = API_URL

export type Severity = 'low' | 'medium' | 'high' | 'critical' | 'unknown'
export type EvidenceBasis = 'measured' | 'heuristic_estimate' | 'needs_runtime_profiling'

export interface LayerAssessment {
  layer: string
  severity: Severity
  basis: EvidenceBasis
  summary: string
  metrics: Record<string, unknown>
}

export interface PerformanceReport {
  path: string
  filename: string
  format: string
  size_bytes: number
  source_sha256: string
  read_only: boolean
  read_time_ms: number
  parse_time_ms: number
  geometry_metrics: Record<string, unknown>
  precision_risk: {
    max_abs_coord: number | null
    unit: string
    float32_ulp: number | null
    float32_ulp_mm_est?: number
    risk: Severity
    basis: EvidenceBasis
    note: string
  }
  duplicate_signals: Record<string, unknown>
  layers: LayerAssessment[]
  notes: string[]
}

export interface OptimizationAction {
  id: string
  title: string
  layer: string
  action_type: string
  risk: 'safe_reversible' | 'requires_review'
  rationale: string
  preserves_exact_geometry: boolean
  reversible: boolean
  requires_approval: boolean
}

export interface AnalyzeResponse {
  report: PerformanceReport
  plan: OptimizationAction[]
}

export interface PerfSampleItem {
  path: string
  name: string
  size_bytes: number
  suffix: string
}

export interface PerfHealth {
  overall_status: 'normal' | 'elevated' | 'high' | 'critical'
  metrics: {
    ram_percent: number | null
    vram_percent: number | null
    gdi_objects: number | null
    longest_op_s: number | null
  }
  warnings: { metric: string; level: string; advice: string }[]
}

export interface LodDecision {
  component_id: string
  tier: 'FULL' | 'HIGH' | 'MEDIUM' | 'LOW' | 'PROXY'
  priority_score: number
  original_triangles: number
  estimated_display_triangles: number
  authority: 'viewport_only'
  exact_geometry_preserved: boolean
  reason: string
}

export interface LodResponse {
  authority: 'viewport_only'
  exact_geometry_preserved: boolean
  basis: string
  original_triangles: number
  estimated_display_triangles: number
  estimated_triangle_reduction_pct: number
  decisions: LodDecision[]
}

async function parseOrThrow<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    const detail = body?.detail
    throw new Error(typeof detail === 'string' ? detail : `${res.status} ${res.statusText}`)
  }
  return res.json() as Promise<T>
}

export const getPerfHealth = (base: string) =>
  fetch(apiUrl('/perf/health', base)).then((r) => parseOrThrow<PerfHealth>(r))

export const getPerfSamples = (base: string) =>
  fetch(apiUrl('/perf/samples', base)).then((r) => parseOrThrow<{ samples: PerfSampleItem[] }>(r))

export const analyzePerfSample = (base: string, samplePath: string) =>
  fetch(apiUrl('/perf/analyze-sample', base), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ sample_path: samplePath }),
  }).then((r) => parseOrThrow<AnalyzeResponse>(r))

export const analyzePerfUpload = (base: string, file: File) => {
  const form = new FormData()
  form.append('file', file)
  return fetch(apiUrl('/perf/analyze', base), {
    method: 'POST',
    body: form,
  }).then((r) => parseOrThrow<AnalyzeResponse>(r))
}

export const runTaskAwareLod = (
  base: string,
  components: {
    component_id: string
    triangles: number
    camera_distance: number
    is_selected: boolean
    is_mating_surface: boolean
    is_related_assembly: boolean
    is_visible: boolean
  }[],
) =>
  fetch(apiUrl('/perf/lod', base), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ components }),
  }).then((r) => parseOrThrow<LodResponse>(r))
