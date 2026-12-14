// bring your own CAD: the /imports and /twins/from-import routes (api/imports.py)
import type { DeviceTwin, Face, Port } from '../types'

export type Units = 'mm' | 'cm' | 'in'

export interface ImportMeta {
  id: string
  name: string
  suffix: string
  kind: 'solid' | 'mesh'
  bbox_mm: number[]
  bbox: Record<Units, number[]>
  watertight: boolean
  bodies: number
  triangles: number
  units: Units
  units_assumed: string
  // what was done so the checks could use it: "", "repaired (holes filled)", "approximate (convex hull)", ...
  check_note: string
  stl_url: string
  step_url: string | null
}

export const ACCEPT = '.step,.stp,.stl,.3mf,.obj'
export const FORMATS = 'STEP, STL, 3MF or OBJ'

async function detail(res: Response | { status: number; text: string }): Promise<string> {
  const text = 'text' in res && typeof res.text === 'string' ? res.text : await (res as Response).text()
  try {
    const body = JSON.parse(text)
    return typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
  } catch {
    return text || `HTTP ${res.status}`
  }
}

// XMLHttpRequest, not fetch: only it reports upload progress
export function uploadCad(base: string, file: File, onProgress: (fraction: number) => void, units: Units = 'mm'): Promise<ImportMeta> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `${base.replace(/\/$/, '')}/imports`)
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total)
    xhr.onload = async () => {
      if (xhr.status >= 200 && xhr.status < 300) return resolve(JSON.parse(xhr.responseText))
      const why = await detail({ status: xhr.status, text: xhr.responseText })
      reject(new Error(why))
    }
    xhr.onerror = () => reject(new Error(`Couldn't reach ${base}`))
    const form = new FormData()
    form.append('file', file)
    form.append('units', units)
    xhr.send(form)
  })
}

export async function setUnits(base: string, id: string, units: Units): Promise<ImportMeta> {
  const res = await fetch(`${base.replace(/\/$/, '')}/imports/${id}/units`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ units }),
  })
  if (!res.ok) throw new Error(await detail(res))
  return res.json()
}

export async function twinFromImport(
  base: string,
  body: { import_id: string; name: string; down_face: Face; ports: Port[]; mass_g: number | null },
): Promise<DeviceTwin> {
  const res = await fetch(`${base.replace(/\/$/, '')}/twins/from-import`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!res.ok) throw new Error(await detail(res))
  return res.json()
}

// the turn (world X, then Y, in degrees) that puts each face of the upload on the desk (api/imports.py DOWN_TURNS)
export const DOWN_TURNS: Record<Face, [number, number]> = {
  '-Z': [0, 0],
  '+Z': [180, 0],
  '-Y': [90, 0],
  '+Y': [-90, 0],
  '-X': [0, -90],
  '+X': [0, 90],
}

// the device's size once that face is down: X stays width for ±Z and ±Y; ±Y swaps Y and Z; ±X swaps X and Z
export function turnedSize(size: number[], down: Face): [number, number, number] {
  const [x, y, z] = size
  if (down[1] === 'Y') return [x, z, y]
  if (down[1] === 'X') return [z, y, x]
  return [x, y, z]
}

// the review template for an uploaded part: op 0 is the part, the device at the given pose
export function importedTemplate(meta: ImportMeta, at: number[], rotateDeg: number[]) {
  return {
    strategy: `uploaded part: ${meta.name}`.slice(0, 120),
    params: [],
    device_pose: { at, rotate_deg: rotateDeg },
    ops: [{ op: 'imported', id: 'part', import_id: meta.id }],
    output: 'part',
  }
}
