// Client for Loss-Aware Multi-CAD Interoperability endpoints (/interop/* in api/interop.py)

import { API_URL, apiUrl } from '../backend'

export const DEFAULT_INTEROP_API_BASE: string = API_URL

export type WorkflowIntent = 'viewing' | 'editing' | 'manufacturing' | 'archival'

export interface RouteRecommendation {
  source_app: string
  target_app: string
  intent: WorkflowIntent
  recommended_format: string
  fallback_format: string
  same_kernel_family: boolean
  rationale: string[]
  target_version_note: string
  caveats: string[]
}

export interface PreflightResult {
  source_format: string
  target_format: string
  overall_expected: string
  basis: string
  capabilities: Record<string, { status: string; reason: string }>
  recommended_action: string
}

export interface LedgerEntry {
  information: string
  original: string
  converted: string
  status: string
  evidence: string
  note: string
}

export interface FidelityReport {
  source_filename: string
  converted_filename: string
  overall_status: string
  bbox_max_delta: number | null
  units_match: boolean
  ledger: LedgerEntry[]
  warnings: string[]
  caveat: string
}

async function parseJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    const detail = body?.detail
    throw new Error(typeof detail === 'string' ? detail : `${res.status} ${res.statusText}`)
  }
  return res.json() as Promise<T>
}

export const getRouteRecommendation = (base: string, sourceApp: string, targetApp: string, intent: WorkflowIntent) =>
  fetch(apiUrl('/interop/route', base), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ source_app: sourceApp, target_app: targetApp, intent }),
  }).then((r) => parseJson<RouteRecommendation>(r))

export const getPreflight = (
  base: string,
  sourceFormat: string,
  targetFormat: string,
  opts: { has_pmi: boolean; has_feature_history: boolean; has_assembly: boolean },
) =>
  fetch(apiUrl('/interop/preflight', base), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ source_format: sourceFormat, target_format: targetFormat, ...opts }),
  }).then((r) => parseJson<PreflightResult>(r))

export const compareInteropSamples = (base: string, sourcePath: string, convertedPath: string) =>
  fetch(apiUrl('/interop/compare-samples', base), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ source_path: sourcePath, converted_path: convertedPath }),
  }).then((r) => parseJson<{ fidelity: FidelityReport }>(r))
