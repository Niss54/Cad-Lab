import type { DesignTemplate } from '../types'
import { IconParam, OpIcon } from './icons'

const num = (v: number, digits = 2) => v.toLocaleString('en-US', { maximumFractionDigits: digits })

// "polygon_extrude" -> "Polygon extrude"
const opName = (kind: string) => (kind.charAt(0).toUpperCase() + kind.slice(1)).replace(/_/g, ' ')

export type TwinAccuracy = 'placeholder' | 'estimated' | 'measured' | 'from_cad'

type Named = { name: string; id?: string }

// a device built from the numbers in the person's request: its id starts with "tmp_" and its own name says so
export const fromNumbers = (twin: Named | null): boolean =>
  !!twin && ((typeof twin.id === 'string' && twin.id.startsWith('tmp_')) || /from your numbers/i.test(twin.name))

// how far a twin's numbers can be trusted: GET /twins sends it as "accuracy" (twins/accuracy.py)
export function twinAccuracy(twin: Named | null): TwinAccuracy {
  if (!twin) return 'measured'
  const sent = (twin as unknown as Record<string, unknown>).accuracy
  if (sent === 'placeholder' || sent === 'estimated' || sent === 'measured' || sent === 'from_cad') return sent
  // an API from before the field: the same rule, read from the name
  return /placeholder/i.test(twin.name) ? 'placeholder' : /estimated/i.test(twin.name) ? 'estimated' : 'measured'
}

// what was done to a CAD-file twin's mesh so the checks could use it ("" when nothing)
const shapeNote = (twin: Named | null) => String((twin as unknown as Record<string, unknown> | null)?.shape_note ?? '')

// a twin that isn't measured gets "· approximate" wherever its name shows; a CAD-file twin only when its mesh
// had to become its convex hull; a device from the person's numbers has its own words instead
export function approximate(twin: Named | null): boolean {
  if (fromNumbers(twin)) return false
  const accuracy = twinAccuracy(twin)
  if (accuracy === 'from_cad') return /convex hull/.test(shapeNote(twin))
  return accuracy !== 'measured'
}

// the tooltip that goes with "· approximate"; empty for a measured twin
export function approximateNote(twin: Named | null): string {
  if (fromNumbers(twin)) return ''
  const accuracy = twinAccuracy(twin)
  if (accuracy === 'from_cad') return shapeNote(twin) ? `From your CAD file; checks use a ${shapeNote(twin)} shape` : 'From your CAD file'
  return accuracy === 'estimated' ? 'USB-C position estimated, not measured' : accuracy === 'placeholder' ? 'Placeholder numbers, not measured' : ''
}

// the short words after a twin's name, with their tooltip when there is more to say
export function twinQualifier(twin: Named | null): { word: string; note: string } | null {
  if (fromNumbers(twin)) return { word: 'from your numbers', note: '' }
  return approximate(twin) ? { word: 'approximate', note: approximateNote(twin) } : null
}

// how a device reads in a picker: its name, then where its numbers come from
export function twinLabel(twin: Named): string {
  if (twinAccuracy(twin) === 'from_cad') return `${twin.name} · from your CAD file${approximate(twin) ? ', approximate' : ''}`
  return `${twin.name}${approximate(twin) ? ' · approximate' : ''}`
}

const row = 'flex min-h-7 items-center gap-2 pr-2 text-[0.8125rem]'

// the part's real ops (the result op marked) and its parameters, nested under the part in the scene list
export default function PartFeatures({ template, params, indent }: { template: DesignTemplate; params: Record<string, number>; indent: string }) {
  // an op type or a field this page doesn't know still gets its row: the id and the type's name
  const ops = (Array.isArray(template.ops) ? template.ops : []).map((o) => {
    const f = (o ?? {}) as { op?: unknown; id?: unknown }
    return { kind: typeof f.op === 'string' && f.op ? f.op : 'op', id: typeof f.id === 'string' ? f.id : '' }
  })
  return (
    <div className="pb-1">
      <p className={`${indent} pt-1 text-[0.8125rem] font-semibold text-secondary`}>Features · {ops.length}</p>
      {ops.map((o, i) => (
        <div key={`${o.id}-${i}`} className={`${row} ${indent}`}>
          <OpIcon kind={o.kind} size={15} className="shrink-0 text-secondary" />
          <span className="num min-w-0 truncate">{o.id}</span>
          <span className="ml-auto shrink-0 text-secondary">{opName(o.kind)}</span>
          {o.id !== '' && o.id === template.output && <span className="shrink-0 rounded-[4px] bg-blue-soft px-1 text-[0.75rem] font-medium text-blue-text">result</span>}
        </div>
      ))}
      <p className={`${indent} pt-1.5 text-[0.8125rem] font-semibold text-secondary`}>Parameters · {template.params.length}</p>
      {template.params.map((p) => (
        <div key={p.name} className={`${row} ${indent}`} title={`${p.name}: ${num(p.min)} to ${num(p.max)} ${p.unit}`}>
          <IconParam size={15} className="shrink-0 text-secondary" />
          <span className="num min-w-0 truncate">{p.name}</span>
          <span className="num ml-auto shrink-0">
            = {num(params[p.name] ?? p.default)} {p.unit === 'deg' ? '°' : 'mm'}
          </span>
        </div>
      ))}
    </div>
  )
}
