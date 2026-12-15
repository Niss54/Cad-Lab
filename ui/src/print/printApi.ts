// GET /designs/{id}/print and /reviews/{id}/print: the print checks on a passed design's STL (api/print.py).
// Types mirror checks/print_ready.py's PrintReport.

import { API_URL, apiUrl } from '../backend'

// the same rule as src/api.ts: VITE_API_URL wins; a built UI served by the API itself talks to its own origin
export const DEFAULT_API_BASE: string = API_URL

export interface PrintReport {
  stl: string
  design_id: string | null
  part_type: string | null
  material: string
  density_g_cm3: number
  watertight: boolean
  is_volume: boolean
  open_edges: number
  bodies: number
  faces: number
  degenerate_faces: number
  volume_mm3: number
  grams: number
  // the checker's own estimate for the same design, when known
  grams_est: number | null
  grams_agree: boolean | null
  bbox_mm: number[]
  moved_mm: number[]
  bed_mm: number[]
  bed_margin_mm: number
  fits_bed: boolean
  bed_contact_mm2: number
  min_bed_contact_mm2: number
  bed_contact_ok: boolean
  overhang_frac: number
  max_overhang_frac: number
  overhang_frac_check: number | null
  needs_supports: boolean
  limits_from: 'sheet' | 'defaults'
  sheet_from: string | null
  print_ready: boolean
  reasons: string[]
  twin_id: string | null
  twin_name: string | null
  // null when nobody knows which twin the design was made for
  placeholder_twin: boolean | null
  // "estimated": a real body size with a guessed port position; missing on reports made before the field
  twin_accuracy?: 'placeholder' | 'estimated' | 'measured' | null
  twin_newer_than_design: boolean | null
  three_mf: boolean
  three_mf_note: string | null
  slicer: 'sliced' | 'failed' | 'not sliced'
  slicer_time: string | null
  slicer_grams: number | null
  slicer_version: string | null
  slicer_error: string | null
  slicer_settings: Record<string, string> | null
}

// a passed design from a run, or the best design a review found
export interface PrintTarget {
  designId?: string
  reviewId?: string
}

export function printPath(target: PrintTarget): string | null {
  if (target.designId) return `/designs/${encodeURIComponent(target.designId)}`
  if (target.reviewId) return `/reviews/${encodeURIComponent(target.reviewId)}`
  return null
}

export const printFileUrl = (base: string, target: PrintTarget, kind: 'stl' | '3mf') =>
  apiUrl(`${printPath(target)}/print.${kind}`, base)

export async function getPrintReport(base: string, target: PrintTarget): Promise<PrintReport> {
  const res = await fetch(apiUrl(`${printPath(target)}/print`, base))
  if (!res.ok) {
    // FastAPI puts the reason in `detail`, e.g. "no STL for this design: only passed designs have meshes"
    const body = await res.json().catch(() => null)
    throw new Error(typeof body?.detail === 'string' ? body.detail : `${res.status} ${res.statusText}`)
  }
  return res.json() as Promise<PrintReport>
}
