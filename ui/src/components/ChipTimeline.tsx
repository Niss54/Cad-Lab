import { useEffect, useRef, useState } from 'react'
import type { Mark, Sample } from '../useTelemetryHistory'

// colors come from the theme tokens, so the chart follows light and dark mode
const GPU = 'var(--blue)'
const CPU = '#8b5cf6'
const BUSY = 'var(--secondary)'
const MARK = { template: 'var(--secondary)', passed: 'var(--success)', done: 'var(--ink)' }
const TEXT = 'var(--secondary)'

const AXIS = 24
// a light outline so lane labels stay readable over the lines
const HALO = { stroke: 'var(--panel)', strokeWidth: 4, paintOrder: 'stroke' } as const
const GAP = 6
const PAD = 10

// "GPU and CPU were both busy for X% of the run": samples where both rates are above zero
export function bothBusy(samples: Sample[]): { pct: number; both: number; n: number } | null {
  if (samples.length < 10) return null
  const both = samples.filter((s) => s.tok_per_s > 0 && s.checks_per_s > 0).length
  return { pct: (both / samples.length) * 100, both, n: samples.length }
}

export function BothBusySentence({ samples, done }: { samples: Sample[]; done: boolean }) {
  const r = bothBusy(samples)
  if (!r) return <span className="text-secondary">Not enough data yet</span>
  const pct = r.both > 0 && r.pct < 1 ? '<1' : Math.round(r.pct).toString()
  return (
    <span>
      GPU and CPU {done ? 'were' : 'have been'} both busy for <span className="num font-semibold">{pct}%</span> of the run
      {done ? '' : ' so far'} <span className="text-secondary">({r.both} of {r.n} samples)</span>
    </span>
  )
}

// The axis top is the largest sample, unless a few spikes dwarf the rest: then 1.25 x the 95th percentile of the
// non-zero samples, and the spikes are pinned to the top edge with a marker (their real value is in the hover).
function axisTop(values: number[]) {
  const max = Math.max(0, ...values)
  const nz = values.filter((v) => v > 0).sort((a, b) => a - b)
  const p95 = nz.length ? nz[Math.floor(0.95 * (nz.length - 1))] : 0
  const top = p95 > 0 && max > 2.5 * p95 ? 1.25 * p95 : max
  return { top: Math.max(1, top), max, above: values.filter((v) => v > Math.max(1, top)).length }
}

// "While the CPU was checking, the GPU was also busy Y% of the time": of the samples with checks/s above zero, the
// share that also had tokens/s above zero; shown from 10 such samples
export function CpuOverlapSentence({ samples }: { samples: Sample[] }) {
  const checking = samples.filter((s) => s.checks_per_s > 0)
  if (checking.length < 10) return null
  const both = checking.filter((s) => s.tok_per_s > 0).length
  return (
    <span>
      While the CPU was checking, the GPU was also busy <span className="num font-semibold">{Math.round((both / checking.length) * 100)}%</span> of the
      time <span className="text-secondary">({both} of {checking.length} samples)</span>
    </span>
  )
}

// a round tick step that gives at most ~`most` ticks
function step(end: number, most: number) {
  for (const s of [1, 2, 5, 10, 15, 20, 30, 60, 120, 300, 600]) if (end / s <= most) return s
  return 1200
}

interface Props {
  samples: Sample[]
  marks: Mark[]
  // seconds since the run started that the axis runs to
  end: number
  laneHeight: number
}

export default function ChipTimeline({ samples, marks, end, laneHeight }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const [w, setW] = useState(0)
  useEffect(() => {
    const el = box.current
    if (!el) return
    const ro = new ResizeObserver(() => setW(el.clientWidth))
    ro.observe(el)
    setW(el.clientWidth)
    return () => ro.disconnect()
  }, [])

  const height = laneHeight * 2 + GAP + AXIS
  const span = Math.max(end, ...samples.map((s) => s.t), ...marks.map((m) => m.t), 1)
  const x = (t: number) => PAD + (t / span) * Math.max(1, w - 2 * PAD)
  const cores = samples.reduce((a, s) => Math.max(a, s.cores), 0)
  const tok = axisTop(samples.map((s) => s.tok_per_s))
  const chk = axisTop(samples.map((s) => s.checks_per_s))

  // a lane's line and the area under it, through the samples as they came; spikes above the axis sit on its top edge
  const lane = (top: number, value: (s: Sample) => number, axis: number) => {
    const base = top + laneHeight
    const y = (v: number) => base - (Math.min(v, axis) / axis) * (laneHeight - 22)
    const pts = samples.map((s) => `${x(s.t).toFixed(1)},${y(value(s)).toFixed(1)}`)
    const spikes = samples.filter((s) => value(s) > axis).map((s) => ({ t: s.t, v: value(s), x: x(s.t), y: y(axis) }))
    if (!pts.length) return { line: '', area: '', spikes }
    const first = x(samples[0].t).toFixed(1)
    const last = x(samples[samples.length - 1].t).toFixed(1)
    return { line: pts.join(' '), area: `M${first},${base} L${pts.join(' L')} L${last},${base} Z`, spikes }
  }
  const gpu = lane(0, (s) => s.tok_per_s, tok.top)
  const cpuTop = laneHeight + GAP
  const cpu = lane(cpuTop, (s) => s.checks_per_s, chk.top)
  const scaleNote = (a: { top: number; max: number; above: number }, digits: number) =>
    a.above
      ? `axis to ${a.top.toFixed(digits)}, ${a.above} spike${a.above === 1 ? '' : 's'} above (highest ${a.max.toFixed(digits)})`
      : `peak ${a.max.toFixed(digits)}`
  // cores busy as a thin step line on its own scale, 0 to all cores
  const busyY = (v: number) => cpuTop + laneHeight - (v / Math.max(1, cores)) * (laneHeight - 22)
  const busy = samples
    .map((s, i) => (i === 0 ? `M${x(s.t).toFixed(1)},${busyY(s.cpu_busy).toFixed(1)}` : `H${x(s.t).toFixed(1)} V${busyY(s.cpu_busy).toFixed(1)}`))
    .join(' ')

  // a lane's name and its note share one line; where the chart is too narrow for both, the note makes way
  // (7 px a letter is a little more than this text takes)
  const gpuName = 'GPU: Qwen writing designs'
  const gpuNote = `tokens/s, ${scaleNote(tok, 0)}`
  const cpuName = `CPU: ${cores || '–'} Arm cores checking designs`
  const cpuNote = `checks/s, ${scaleNote(chk, 1)}`
  const busyNote = `- - cores busy (of ${cores || '–'})`
  const fits = (name: string, note: string) => (name.length + note.length) * 7 + 3 * PAD <= w

  const axisY = laneHeight * 2 + GAP
  const tickStep = step(span, Math.max(2, Math.floor(w / 90)))
  const ticks: number[] = []
  for (let t = 0; t <= span + 1e-9; t += tickStep) ticks.push(t)

  return (
    <div ref={box} className="relative w-full" style={{ height }}>
      {w > 0 && (
        <svg width={w} height={height} role="img" aria-label="GPU tokens per second and CPU checks per second over the run" className="block">
          <rect x={0} y={0} width={w} height={laneHeight} style={{ fill: 'var(--panel)' }} />
          <rect x={0} y={cpuTop} width={w} height={laneHeight} style={{ fill: 'var(--panel)' }} />
          <path d={gpu.area} style={{ fill: GPU }} fillOpacity={0.15} />
          <polyline points={gpu.line} fill="none" style={{ stroke: GPU }} strokeWidth={1.75} strokeLinejoin="round" />
          <path d={cpu.area} style={{ fill: CPU }} fillOpacity={0.15} />
          <polyline points={cpu.line} fill="none" style={{ stroke: CPU }} strokeWidth={1.75} strokeLinejoin="round" />
          {busy && <path d={busy} fill="none" style={{ stroke: BUSY }} strokeWidth={1} strokeDasharray="3 2" />}
          {[
            { l: gpu, color: GPU, unit: 'tokens/s', digits: 0 },
            { l: cpu, color: CPU, unit: 'checks/s', digits: 1 },
          ].map(({ l, color, unit, digits }) =>
            l.spikes.map((p, i) => (
              <path key={`${unit}${i}`} d={`M${p.x - 3},${p.y - 5} L${p.x + 3},${p.y - 5} L${p.x},${p.y} Z`} style={{ fill: color }}>
                <title>{`${p.v.toFixed(digits)} ${unit} at ${p.t.toFixed(1)} s`}</title>
              </path>
            )),
          )}

          <text x={PAD} y={16} fontSize={13} {...HALO} fontWeight={600} style={{ fill: GPU }}>
            {gpuName}
          </text>
          {fits(gpuName, gpuNote) && (
            <text x={w - PAD} y={16} fontSize={13} {...HALO} textAnchor="end" style={{ fill: TEXT }}>
              {gpuNote}
            </text>
          )}
          <text x={PAD} y={cpuTop + 16} fontSize={13} {...HALO} fontWeight={600} style={{ fill: CPU }}>
            {cpuName}
          </text>
          {fits(cpuName, `${cpuNote} · ${busyNote}`) && (
            <text x={w - PAD} y={cpuTop + 16} fontSize={13} {...HALO} textAnchor="end" style={{ fill: TEXT }}>
              {cpuNote} · <tspan style={{ fill: BUSY }}>{busyNote}</tspan>
            </text>
          )}

          <line x1={0} x2={w} y1={axisY + 0.5} y2={axisY + 0.5} style={{ stroke: 'var(--field-border)' }} />
          {ticks.map((t) => (
            <g key={t}>
              <line x1={x(t)} x2={x(t)} y1={axisY} y2={axisY + 4} style={{ stroke: 'var(--muted)' }} />
              <text x={x(t)} y={axisY + 18} fontSize={12} className="num" textAnchor={t === 0 ? 'start' : 'middle'} style={{ fill: TEXT }}>
                {t} s
              </text>
            </g>
          ))}
          {/* events on the axis; hover for what happened */}
          {marks.map((m, i) => (
            <g key={i}>
              <title>{`${m.label}, ${m.t.toFixed(1)} s`}</title>
              <line x1={x(m.t)} x2={x(m.t)} y1={0} y2={axisY} style={{ stroke: MARK[m.kind] }} strokeOpacity={0.25} />
              <rect x={x(m.t) - 1.5} y={axisY - 9} width={3} height={13} style={{ fill: MARK[m.kind] }} />
              <rect x={x(m.t) - 6} y={axisY - 12} width={12} height={18} fill="transparent" />
            </g>
          ))}
        </svg>
      )}
      {samples.length === 0 && (
        // in the first lane, under its name, so it never lands on a label
        <p className="absolute inset-x-0 grid place-items-center text-[0.8125rem] text-secondary" style={{ top: 22, height: laneHeight - 22 }}>
          No telemetry from this run yet.
        </p>
      )}
    </div>
  )
}
