import { useState } from 'react'
import {
  DEFAULT_INTEROP_API_BASE,
  compareInteropSamples,
  getPreflight,
  getRouteRecommendation,
  type FidelityReport,
  type PreflightResult,
  type RouteRecommendation,
  type WorkflowIntent,
} from './interopApi'

interface Props {
  apiBase?: string
}

const APPS = ['solidworks', 'nx', 'creo', 'catia', 'inventor', 'fusion', 'autocad', 'onshape', 'freecad', 'rhino', 'caliper']
const FORMATS = ['step', 'ap242', 'iges', 'parasolid_xt', 'dwg', 'dxf', 'stl', '3mf', 'obj', 'gltf']

export default function InteropTab({ apiBase = DEFAULT_INTEROP_API_BASE }: Props) {
  const base = apiBase.replace(/\/$/, '')
  const [srcApp, setSrcApp] = useState('solidworks')
  const [dstApp, setDstApp] = useState('freecad')
  const [intent, setIntent] = useState<WorkflowIntent>('editing')
  const [route, setRoute] = useState<RouteRecommendation | null>(null)

  const [srcFmt, setSrcFmt] = useState('step')
  const [dstFmt, setDstFmt] = useState('stl')
  const [hasPmi, setHasPmi] = useState(true)
  const [hasHistory, setHasHistory] = useState(true)
  const [hasAsm, setHasAsm] = useState(true)
  const [preflight, setPreflight] = useState<PreflightResult | null>(null)

  const [fidelity, setFidelity] = useState<FidelityReport | null>(null)
  const [error, setError] = useState<string | null>(null)

  const runRoute = async () => {
    setError(null)
    try {
      setRoute(await getRouteRecommendation(base, srcApp, dstApp, intent))
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const runPreflight = async () => {
    setError(null)
    try {
      setPreflight(await getPreflight(base, srcFmt, dstFmt, { has_pmi: hasPmi, has_feature_history: hasHistory, has_assembly: hasAsm }))
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const runSampleCompare = async () => {
    setError(null)
    try {
      const res = await compareInteropSamples(base, 'docs/print/mb169ck_stand/part.step', 'docs/print/mb169ck_stand/part.stl')
      setFidelity(res.fidelity)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  return (
    <section aria-label="Multi-CAD Interoperability" className="mx-auto flex max-w-6xl flex-col gap-5 p-6 text-ink">
      <header className="border-b border-divider pb-4">
        <h2 className="text-lg font-semibold">Loss-Aware Multi-CAD Interoperability</h2>
        <p className="text-[0.8125rem] text-secondary">
          Target-version &amp; kernel-aware format routing, pre-translation loss prediction, Canonical CAD-IR inspection, and the CAD Information Loss Ledger.
        </p>
      </header>

      {error && (
        <div role="alert" className="rounded-[4px] border border-error/40 bg-error/10 p-3 text-[0.8125rem] text-error">
          {error}
        </div>
      )}

      {/* Format Router */}
      <div className="flex flex-col gap-3 rounded-[4px] border border-divider bg-surface p-4">
        <h3 className="text-[0.9375rem] font-semibold">1. Adaptive Format Router</h3>
        <div className="flex flex-wrap items-center gap-2 text-[0.8125rem]">
          <select value={srcApp} onChange={(e) => setSrcApp(e.target.value)} className="rounded-[4px] border border-field-border bg-panel px-2.5 py-1.5">
            {APPS.map((a) => <option key={a} value={a}>{a}</option>)}
          </select>
          <span>→</span>
          <select value={dstApp} onChange={(e) => setDstApp(e.target.value)} className="rounded-[4px] border border-field-border bg-panel px-2.5 py-1.5">
            {APPS.map((a) => <option key={a} value={a}>{a}</option>)}
          </select>
          <select value={intent} onChange={(e) => setIntent(e.target.value as WorkflowIntent)} className="rounded-[4px] border border-field-border bg-panel px-2.5 py-1.5">
            <option value="viewing">Viewing</option>
            <option value="editing">Editing</option>
            <option value="manufacturing">Manufacturing / Inspection</option>
            <option value="archival">Archival</option>
          </select>
          <button type="button" onClick={() => void runRoute()} className="rounded-[4px] bg-blue px-3 py-1.5 font-medium text-white">
            Recommend Route
          </button>
        </div>
        {route && (
          <div className="rounded-[4px] border border-divider bg-panel p-3 text-[0.8125rem]">
            <div><strong>Recommended:</strong> {route.recommended_format} <span className="text-secondary">(fallback: {route.fallback_format})</span></div>
            <div className="mt-1 text-secondary">{route.target_version_note}</div>
            <ul className="mt-1 list-disc pl-5 text-[0.75rem] text-secondary">
              {route.rationale.map((r, i) => <li key={i}>{r}</li>)}
              {route.caveats.map((c, i) => <li key={`c-${i}`}>{c}</li>)}
            </ul>
          </div>
        )}
      </div>

      {/* Preflight Compatibility */}
      <div className="flex flex-col gap-3 rounded-[4px] border border-divider bg-surface p-4">
        <h3 className="text-[0.9375rem] font-semibold">2. Preflight Compatibility Predictor</h3>
        <div className="flex flex-wrap items-center gap-3 text-[0.8125rem]">
          <select value={srcFmt} onChange={(e) => setSrcFmt(e.target.value)} className="rounded-[4px] border border-field-border bg-panel px-2.5 py-1.5">
            {FORMATS.map((f) => <option key={f} value={f}>{f}</option>)}
          </select>
          <span>→</span>
          <select value={dstFmt} onChange={(e) => setDstFmt(e.target.value)} className="rounded-[4px] border border-field-border bg-panel px-2.5 py-1.5">
            {FORMATS.map((f) => <option key={f} value={f}>{f}</option>)}
          </select>
          <label className="flex items-center gap-1.5 text-[0.75rem]"><input type="checkbox" checked={hasPmi} onChange={(e) => setHasPmi(e.target.checked)} /> PMI</label>
          <label className="flex items-center gap-1.5 text-[0.75rem]"><input type="checkbox" checked={hasHistory} onChange={(e) => setHasHistory(e.target.checked)} /> Feature history</label>
          <label className="flex items-center gap-1.5 text-[0.75rem]"><input type="checkbox" checked={hasAsm} onChange={(e) => setHasAsm(e.target.checked)} /> Assembly</label>
          <button type="button" onClick={() => void runPreflight()} className="rounded-[4px] border border-field-border bg-panel px-3 py-1.5 font-medium">
            Predict Loss
          </button>
        </div>
        {preflight && (
          <table className="w-full border-collapse text-left text-[0.75rem]">
            <thead>
              <tr className="border-b border-divider text-secondary">
                <th className="py-1.5 pr-3">Information</th>
                <th className="py-1.5 pr-3">Expected</th>
                <th className="py-1.5">Reason</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(preflight.capabilities).map(([k, v]) => (
                <tr key={k} className="border-b border-divider/60">
                  <td className="py-1.5 pr-3 font-medium">{k.replace(/_/g, ' ')}</td>
                  <td className="py-1.5 pr-3 font-mono uppercase">{v.status}</td>
                  <td className="py-1.5 text-secondary">{v.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Information Loss Ledger */}
      <div className="flex flex-col gap-3 rounded-[4px] border border-divider bg-surface p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-[0.9375rem] font-semibold">3. CAD Information Loss Ledger (STEP → STL Sample)</h3>
            <p className="text-[0.75rem] text-secondary">Compares repo sample `part.step` vs `part.stl` through Canonical CAD-IR.</p>
          </div>
          <button type="button" onClick={() => void runSampleCompare()} className="rounded-[4px] border border-field-border bg-panel px-3 py-1.5 text-[0.8125rem] font-medium">
            Compare STEP vs STL
          </button>
        </div>
        {fidelity && (
          <div className="flex flex-col gap-2 text-[0.75rem]">
            <div>
              Overall: <strong className="uppercase">{fidelity.overall_status}</strong> · BBox delta:{' '}
              <span className="num">{fidelity.bbox_max_delta ?? 'n/a'} mm</span>
            </div>
            <table className="w-full border-collapse text-left">
              <thead>
                <tr className="border-b border-divider text-secondary">
                  <th className="py-1.5 pr-3">Information</th>
                  <th className="py-1.5 pr-3">Original</th>
                  <th className="py-1.5 pr-3">Converted</th>
                  <th className="py-1.5 pr-3">Status</th>
                  <th className="py-1.5">Evidence</th>
                </tr>
              </thead>
              <tbody>
                {fidelity.ledger.map((e) => (
                  <tr key={e.information} className="border-b border-divider/60">
                    <td className="py-1.5 pr-3 font-medium">{e.information}</td>
                    <td className="py-1.5 pr-3">{e.original}</td>
                    <td className="py-1.5 pr-3">{e.converted}</td>
                    <td className="py-1.5 pr-3 font-mono uppercase">{e.status}</td>
                    <td className="py-1.5 text-secondary">{e.evidence}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="text-secondary">{fidelity.caveat}</p>
          </div>
        )}
      </div>
    </section>
  )
}
