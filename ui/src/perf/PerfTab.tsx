import { useCallback, useEffect, useState } from 'react'
import {
  DEFAULT_PERF_API_BASE,
  analyzePerfSample,
  analyzePerfUpload,
  getPerfHealth,
  getPerfSamples,
  runTaskAwareLod,
  type AnalyzeResponse,
  type LodResponse,
  type PerfHealth,
  type PerfSampleItem,
  type Severity,
} from './perfApi'

interface Props {
  apiBase?: string
}

const SEV_BADGE: Record<Severity, string> = {
  low: 'border-divider bg-panel text-secondary',
  medium: 'border-warning/40 bg-warning/10 text-warning',
  high: 'border-error/40 bg-error/10 text-error',
  critical: 'border-error bg-error/20 text-error font-semibold',
  unknown: 'border-divider bg-panel text-secondary',
}

const DEFAULT_LOD_SCENE = [
  { component_id: 'active_bracket', triangles: 24000, camera_distance: 150, is_selected: true, is_mating_surface: false, is_related_assembly: false, is_visible: true },
  { component_id: 'mating_plate', triangles: 18000, camera_distance: 220, is_selected: false, is_mating_surface: true, is_related_assembly: false, is_visible: true },
  { component_id: 'fastener_group', triangles: 32000, camera_distance: 400, is_selected: false, is_mating_surface: false, is_related_assembly: true, is_visible: true },
  { component_id: 'distant_housing', triangles: 64000, camera_distance: 2100, is_selected: false, is_mating_surface: false, is_related_assembly: false, is_visible: true },
  { component_id: 'hidden_internals', triangles: 48000, camera_distance: 300, is_selected: false, is_mating_surface: false, is_related_assembly: false, is_visible: false },
]

const fmtBytes = (b: number) =>
  b >= 1024 * 1024 ? `${(b / (1024 * 1024)).toFixed(2)} MB` : b >= 1024 ? `${(b / 1024).toFixed(1)} KB` : `${b} B`

export default function PerfTab({ apiBase = DEFAULT_PERF_API_BASE }: Props) {
  const base = apiBase.replace(/\/$/, '')
  const [health, setHealth] = useState<PerfHealth | null>(null)
  const [samples, setSamples] = useState<PerfSampleItem[]>([])
  const [selectedSample, setSelectedSample] = useState<string>('')
  const [analysis, setAnalysis] = useState<AnalyzeResponse | null>(null)
  const [lod, setLod] = useState<LodResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const refreshMeta = useCallback(async () => {
    setError(null)
    try {
      const [h, s] = await Promise.all([getPerfHealth(base), getPerfSamples(base)])
      setHealth(h)
      setSamples(s.samples)
      setSelectedSample((prev) => prev || s.samples[0]?.path || '')
    } catch (err) {
      setError(`Couldn't reach /perf API at ${base}: ${(err as Error).message}`)
    }
  }, [base])

  useEffect(() => {
    void refreshMeta()
  }, [refreshMeta])

  const handleAnalyzeSample = async () => {
    if (!selectedSample) return
    setLoading(true)
    setError(null)
    try {
      setAnalysis(await analyzePerfSample(base, selectedSample))
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setLoading(false)
    }
  }

  const handleUpload = async (file: File | undefined) => {
    if (!file) return
    setLoading(true)
    setError(null)
    try {
      setAnalysis(await analyzePerfUpload(base, file))
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setLoading(false)
    }
  }

  const handleLodPreview = async () => {
    setLoading(true)
    setError(null)
    try {
      setLod(await runTaskAwareLod(base, DEFAULT_LOD_SCENE))
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <section aria-label="CAD Performance Profiler" className="mx-auto flex max-w-6xl flex-col gap-5 p-6 text-ink">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-divider pb-4">
        <div>
          <h2 className="text-lg font-semibold">Adaptive CAD Performance Profiler</h2>
          <p className="text-[0.8125rem] text-secondary">
            Read-only 6-layer diagnostics, IEEE 754 float32 precision check, Task-Aware LOD planning, and reversible optimization plans. Original CAD files are never modified.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void refreshMeta()}
          className="rounded-[4px] border border-field-border bg-surface px-3 py-1.5 text-[0.8125rem] font-medium hover:bg-panel"
        >
          Refresh
        </button>
      </header>

      {error && (
        <div role="alert" className="rounded-[4px] border border-error/40 bg-error/10 p-3 text-[0.8125rem] text-error">
          {error}
        </div>
      )}

      {/* Health watchdog */}
      {health && (
        <div className="flex flex-wrap items-center gap-4 rounded-[4px] border border-divider bg-surface p-4 text-[0.8125rem]">
          <span className="font-semibold">Runtime Watchdog:</span>
          <span className="rounded-[4px] border border-divider bg-panel px-2 py-0.5 uppercase tracking-wide">
            {health.overall_status}
          </span>
          {health.metrics.ram_percent !== null && (
            <span className="num text-secondary">RAM: {health.metrics.ram_percent.toFixed(1)}%</span>
          )}
          {health.warnings.length > 0 && (
            <ul className="w-full list-disc pl-5 text-warning">
              {health.warnings.map((w, i) => (
                <li key={i}>
                  <strong>{w.metric}</strong> ({w.level}): {w.advice}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {/* Profiler controls */}
      <div className="grid gap-4 rounded-[4px] border border-divider bg-surface p-4 md:grid-cols-2">
        <div className="flex flex-col gap-2">
          <label htmlFor="perf-sample" className="text-[0.8125rem] font-medium">
            Inspect bundled sample (read-only)
          </label>
          <div className="flex gap-2">
            <select
              id="perf-sample"
              value={selectedSample}
              onChange={(e) => setSelectedSample(e.target.value)}
              className="min-w-0 flex-1 rounded-[4px] border border-field-border bg-panel px-2.5 py-1.5 text-[0.8125rem]"
            >
              {samples.map((s) => (
                <option key={s.path} value={s.path}>
                  {s.path} ({fmtBytes(s.size_bytes)})
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={() => void handleAnalyzeSample()}
              disabled={loading || !selectedSample}
              className="rounded-[4px] bg-blue px-3 py-1.5 text-[0.8125rem] font-medium text-white disabled:opacity-50"
            >
              {loading ? 'Analyzing…' : 'Analyze'}
            </button>
          </div>
        </div>

        <div className="flex flex-col gap-2">
          <label htmlFor="perf-upload" className="text-[0.8125rem] font-medium">
            Or profile local CAD file (STL, OBJ, 3MF, STEP, DXF, DWG, JSON)
          </label>
          <input
            id="perf-upload"
            type="file"
            accept=".stl,.obj,.3mf,.step,.stp,.dxf,.dwg,.json"
            onChange={(e) => {
              void handleUpload(e.target.files?.[0])
              e.target.value = ''
            }}
            className="text-[0.8125rem] file:mr-3 file:rounded-[4px] file:border file:border-field-border file:bg-panel file:px-3 file:py-1 file:text-[0.8125rem] file:font-medium"
          />
        </div>
      </div>

      {/* Report */}
      {analysis && (
        <div className="flex flex-col gap-4">
          <div className="rounded-[4px] border border-divider bg-surface p-4">
            <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
              <h3 className="text-[0.9375rem] font-semibold">
                {analysis.report.filename}{' '}
                <span className="num text-[0.8125rem] font-normal text-secondary">
                  ({analysis.report.format.toUpperCase()} · {fmtBytes(analysis.report.size_bytes)} · read {analysis.report.read_time_ms} ms · parse {analysis.report.parse_time_ms} ms)
                </span>
              </h3>
              <span className="num text-[0.75rem] text-secondary" title={analysis.report.source_sha256}>
                SHA-256: {analysis.report.source_sha256.slice(0, 16)}… · read-only
              </span>
            </div>

            <div className="grid gap-2 md:grid-cols-2 lg:grid-cols-3">
              {analysis.report.layers.map((l) => (
                <article key={l.layer} className="flex flex-col gap-1 rounded-[4px] border border-divider bg-panel p-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[0.75rem] font-semibold uppercase tracking-wide">{l.layer.replace(/_/g, ' ')}</span>
                    <span className={`rounded-[3px] border px-1.5 py-0.5 text-[0.6875rem] uppercase ${SEV_BADGE[l.severity]}`}>
                      {l.severity}
                    </span>
                  </div>
                  <p className="text-[0.75rem] text-secondary">{l.summary}</p>
                  <span className="text-[0.6875rem] text-secondary/80">Basis: {l.basis.replace(/_/g, ' ')}</span>
                </article>
              ))}
            </div>

            <p className="mt-3 rounded-[4px] border border-divider bg-panel px-3 py-2 text-[0.75rem]">
              <strong>Precision Risk ({analysis.report.precision_risk.risk.toUpperCase()}):</strong>{' '}
              {analysis.report.precision_risk.note}
            </p>
          </div>

          {/* Reversible Optimization Plan */}
          <div className="rounded-[4px] border border-divider bg-surface p-4">
            <h3 className="mb-2 text-[0.9375rem] font-semibold">Reversible Optimization Plan (Approval Required)</h3>
            {analysis.plan.length === 0 ? (
              <p className="text-[0.8125rem] text-secondary">No optimization actions flagged.</p>
            ) : (
              <ul className="flex flex-col gap-2">
                {analysis.plan.map((a) => (
                  <li key={a.id} className="rounded-[4px] border border-divider bg-panel p-3 text-[0.8125rem]">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-medium">{a.title}</span>
                      <span className="text-[0.6875rem] uppercase text-secondary">
                        {a.risk.replace(/_/g, ' ')} · exact geometry preserved
                      </span>
                    </div>
                    <p className="mt-1 text-[0.75rem] text-secondary">{a.rationale}</p>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}

      {/* Task-Aware LOD Demo */}
      <div className="rounded-[4px] border border-divider bg-surface p-4">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-[0.9375rem] font-semibold">Task-Aware LOD Planner Preview</h3>
            <p className="text-[0.75rem] text-secondary">
              Demonstrates viewport-only quality allocation prioritizing active task &amp; mating surfaces over camera distance alone.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void handleLodPreview()}
            disabled={loading}
            className="rounded-[4px] border border-field-border bg-panel px-3 py-1.5 text-[0.8125rem] font-medium hover:bg-surface disabled:opacity-50"
          >
            Simulate Assembly LOD
          </button>
        </div>

        {lod && (
          <div className="mt-3 flex flex-col gap-2 text-[0.8125rem]">
            <p className="text-secondary">
              Authority: <strong className="text-ink">{lod.authority}</strong> · Original:{' '}
              <span className="num">{lod.original_triangles.toLocaleString()}</span> tris → Estimated Display:{' '}
              <span className="num">{lod.estimated_display_triangles.toLocaleString()}</span> tris ({lod.estimated_triangle_reduction_pct}% reduction estimate)
            </p>
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-[0.75rem]">
                <thead>
                  <tr className="border-b border-divider text-secondary">
                    <th className="py-1.5 pr-3">Component</th>
                    <th className="py-1.5 pr-3">LOD Tier</th>
                    <th className="py-1.5 pr-3">Priority</th>
                    <th className="py-1.5 pr-3">Orig → Est Tris</th>
                    <th className="py-1.5">Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {lod.decisions.map((d) => (
                    <tr key={d.component_id} className="border-b border-divider/60">
                      <td className="py-1.5 pr-3 font-medium">{d.component_id}</td>
                      <td className="py-1.5 pr-3 font-mono">{d.tier}</td>
                      <td className="py-1.5 pr-3 num">{d.priority_score.toFixed(2)}</td>
                      <td className="py-1.5 pr-3 num">
                        {d.original_triangles.toLocaleString()} → {d.estimated_display_triangles.toLocaleString()}
                      </td>
                      <td className="py-1.5 text-secondary">{d.reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </section>
  )
}
