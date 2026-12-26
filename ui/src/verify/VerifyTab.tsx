import { useState } from 'react'
import { DEFAULT_VERIFY_API_BASE, runBezierCheck, runPhysicsFit, runSampleCi, runSmsLever } from './verifyApi'

interface Props {
  apiBase?: string
}

export default function VerifyTab({ apiBase = DEFAULT_VERIFY_API_BASE }: Props) {
  const base = apiBase.replace(/\/$/, '')
  const [shaft, setShaft] = useState('p6')
  const [deltaT, setDeltaT] = useState(40)
  const [radius, setRadius] = useState(50)
  const [fitRes, setFitRes] = useState<Record<string, Record<string, unknown>> | null>(null)
  const [bezierRes, setBezierRes] = useState<Record<string, unknown> | null>(null)
  const [smsRes, setSmsRes] = useState<Record<string, unknown> | null>(null)
  const [ciRes, setCiRes] = useState<{ overall: string; exit_code: number; gates: { name: string; status: string; summary: string }[] } | null>(null)
  const [error, setError] = useState<string | null>(null)

  const handleFit = async () => {
    setError(null)
    try {
      setFitRes(await runPhysicsFit(base, { nominal_mm: 50, shaft_class: shaft, delta_t_k: deltaT }))
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const handleBezier = async () => {
    setError(null)
    try {
      setBezierRes(await runBezierCheck(base, radius))
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const handleSms = async () => {
    setError(null)
    try {
      setSmsRes(await runSmsLever(base))
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const handleCi = async () => {
    setError(null)
    try {
      setCiRes(await runSampleCi(base))
    } catch (e) {
      setError((e as Error).message)
    }
  }

  return (
    <section aria-label="Zero-Defect CAD Verification" className="mx-auto flex max-w-6xl flex-col gap-5 p-6 text-ink">
      <header className="border-b border-divider pb-4">
        <h2 className="text-lg font-semibold">Zero-Defect CAD Verification Suite</h2>
        <p className="text-[0.8125rem] text-secondary">
          ISO 286-2 fits, differential thermal expansion, DIN 7190 roughness flattening + Lamé press-fit, PDF Bézier arc error, Skin Model Shapes (SMS) lever clash, and Hardware CI/CD gates.
        </p>
      </header>

      {error && (
        <div role="alert" className="rounded-[4px] border border-error/40 bg-error/10 p-3 text-[0.8125rem] text-error">
          {error}
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        {/* Physics Fit Gate */}
        <div className="flex flex-col gap-3 rounded-[4px] border border-divider bg-surface p-4">
          <h3 className="text-[0.9375rem] font-semibold">1. ISO 286 Ø50 Physics-Fit Gate</h3>
          <div className="flex flex-wrap items-center gap-2 text-[0.8125rem]">
            <select value={shaft} onChange={(e) => setShaft(e.target.value)} className="rounded-[4px] border border-field-border bg-panel px-2 py-1.5">
              <option value="p6">H7/p6</option>
              <option value="s6">H7/s6</option>
              <option value="h6">H7/h6</option>
              <option value="g6">H7/g6</option>
            </select>
            <label className="flex items-center gap-1.5">
              ΔT (K):
              <input type="number" value={deltaT} onChange={(e) => setDeltaT(Number(e.target.value))} className="w-20 rounded-[4px] border border-field-border bg-panel px-2 py-1" />
            </label>
            <button type="button" onClick={() => void handleFit()} className="rounded-[4px] bg-blue px-3 py-1.5 font-medium text-white">
              Evaluate Fit
            </button>
          </div>
          {fitRes && (
            <pre className="overflow-x-auto rounded-[4px] border border-divider bg-panel p-2.5 text-[0.7rem]">
              {JSON.stringify(fitRes, null, 2)}
            </pre>
          )}
        </div>

        {/* PDF Bezier Arc Error */}
        <div className="flex flex-col gap-3 rounded-[4px] border border-divider bg-surface p-4">
          <h3 className="text-[0.9375rem] font-semibold">2. PDF Cubic Bézier Arc Error</h3>
          <div className="flex flex-wrap items-center gap-2 text-[0.8125rem]">
            <label className="flex items-center gap-1.5">
              Radius (mm):
              <input type="number" value={radius} onChange={(e) => setRadius(Number(e.target.value))} className="w-24 rounded-[4px] border border-field-border bg-panel px-2 py-1" />
            </label>
            <button type="button" onClick={() => void handleBezier()} className="rounded-[4px] border border-field-border bg-panel px-3 py-1.5 font-medium">
              Check Error
            </button>
          </div>
          {bezierRes && (
            <pre className="overflow-x-auto rounded-[4px] border border-divider bg-panel p-2.5 text-[0.7rem]">
              {JSON.stringify(bezierRes, null, 2)}
            </pre>
          )}
        </div>

        {/* SMS Lever Clash */}
        <div className="flex flex-col gap-3 rounded-[4px] border border-divider bg-surface p-4">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-[0.9375rem] font-semibold">3. Skin Model Shapes (SMS) Lever Clash</h3>
            <button type="button" onClick={() => void handleSms()} className="rounded-[4px] border border-field-border bg-panel px-3 py-1.5 text-[0.8125rem] font-medium">
              Simulate
            </button>
          </div>
          {smsRes && (
            <pre className="overflow-x-auto rounded-[4px] border border-divider bg-panel p-2.5 text-[0.7rem]">
              {JSON.stringify(smsRes, null, 2)}
            </pre>
          )}
        </div>

        {/* Hardware CI/CD Gates */}
        <div className="flex flex-col gap-3 rounded-[4px] border border-divider bg-surface p-4">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-[0.9375rem] font-semibold">4. Hardware CI/CD Gate Runner</h3>
            <button type="button" onClick={() => void handleCi()} className="rounded-[4px] border border-field-border bg-panel px-3 py-1.5 text-[0.8125rem] font-medium">
              Run Sample CI
            </button>
          </div>
          {ciRes && (
            <div className="flex flex-col gap-1.5 text-[0.75rem]">
              <div>Overall: <strong className="uppercase">{ciRes.overall}</strong> (exit {ciRes.exit_code})</div>
              <ul className="flex flex-col gap-1">
                {ciRes.gates.map((g) => (
                  <li key={g.name} className="rounded-[3px] border border-divider bg-panel px-2.5 py-1.5">
                    <span className="font-mono font-semibold">[{g.status}]</span> {g.name} — <span className="text-secondary">{g.summary}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>
    </section>
  )
}
