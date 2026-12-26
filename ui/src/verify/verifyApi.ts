// Client for Zero-Defect CAD Verification endpoints (/verify/* in api/verify.py)

import { API_URL, apiUrl } from '../backend'

export const DEFAULT_VERIFY_API_BASE: string = API_URL

async function parseJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    const detail = body?.detail
    throw new Error(typeof detail === 'string' ? detail : `${res.status} ${res.statusText}`)
  }
  return res.json() as Promise<T>
}

export const runPhysicsFit = (
  base: string,
  opts: { nominal_mm: 25 | 50; shaft_class: string; delta_t_k: number },
) =>
  fetch(apiUrl('/verify/physics-fit', base), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(opts),
  }).then((r) => parseJson<Record<string, Record<string, unknown>>>(r))

export const runBezierCheck = (base: string, radiusMm: number) =>
  fetch(apiUrl('/verify/bezier', base), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ radius_mm: radiusMm }),
  }).then((r) => parseJson<Record<string, unknown>>(r))

export const runSmsLever = (base: string) =>
  fetch(apiUrl('/verify/sms-lever', base)).then((r) => parseJson<Record<string, unknown>>(r))

export const runSampleCi = (base: string) =>
  fetch(apiUrl('/verify/sample-ci', base)).then((r) => parseJson<{ overall: string; exit_code: number; gates: { name: string; status: string; summary: string }[] }>(r))
