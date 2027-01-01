import { useMemo, useState } from 'react'
import { blockArcPath, getBlockDef } from './blocks'
import {
  boqToCsv,
  buildOpeningSchedule,
  estimateHomeBoq,
  generateRealHomePlan,
  HOME_TYPOLOGIES,
  NBC_STANDARDS,
  scheduleToCsv,
  TOOLKIT_CATALOG,
  type BoqCurrency,
  type FacingDirection,
  type HomeDisciplineFlags,
  type HomePlanResult,
  type HomeTypology,
  type WallSystem,
} from './homeDesignToolkit'
import type { CadDocument, CadEntity } from './types'

interface Props {
  doc: CadDocument
  initialTab?: 'home' | 'boq' | 'browse'
  onApplyHomePlan: (plan: HomePlanResult, openIn3DSplit: boolean) => void
  onPickBlock: (name: string) => void
  onPickHatch: (pattern: NonNullable<CadEntity['hatchPattern']>) => void
  onInsertScheduleTable: (csvTitle: string, rows: string[][]) => void
  onClose: () => void
}

function downloadCsv(filename: string, csv: string) {
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}

function BlockThumb({ name }: { name: string }) {
  const def = getBlockDef(name)
  if (!def) return null
  const pad = Math.max(def.w, def.h) * 0.22
  const vw = def.w + pad * 2
  const vh = def.h + pad * 2
  return (
    <svg viewBox={`${-vw / 2} ${-vh / 2} ${vw} ${vh}`} className="h-8 w-8" stroke="currentColor" strokeWidth={Math.max(0.04, vw * 0.045)} fill="none">
      {def.shapes.map((s, idx) =>
        s.kind === 'rect' ? <rect key={idx} x={s.x} y={s.y} width={s.w} height={s.h} />
          : s.kind === 'circle' ? <circle key={idx} cx={s.cx} cy={s.cy} r={s.r} />
            : s.kind === 'line' ? <line key={idx} x1={s.x1} y1={s.y1} x2={s.x2} y2={s.y2} strokeDasharray={s.dashed ? '0.1 0.08' : undefined} />
              : <path key={idx} d={blockArcPath(s.cx, s.cy, s.r, s.startDeg, s.endDeg)} />,
      )}
    </svg>
  )
}

export function ToolkitsDialog({
  doc,
  initialTab = 'home',
  onApplyHomePlan,
  onPickBlock,
  onPickHatch,
  onInsertScheduleTable,
  onClose,
}: Props) {
  const [tab, setTab] = useState<'home' | 'boq' | 'browse'>(initialTab)
  const [typology, setTypology] = useState<HomeTypology>('3bhk')
  const [units, setUnits] = useState<CadDocument['units']>(doc.units)
  const [plotW, setPlotW] = useState<string>(() => {
    const t = HOME_TYPOLOGIES.find((x) => x.id === '3bhk')!
    return String(doc.units === 'mm' ? t.defaultM[0] * 1000 : doc.units === 'm' ? t.defaultM[0] : t.defaultFt[0])
  })
  const [plotD, setPlotD] = useState<string>(() => {
    const t = HOME_TYPOLOGIES.find((x) => x.id === '3bhk')!
    return String(doc.units === 'mm' ? t.defaultM[1] * 1000 : doc.units === 'm' ? t.defaultM[1] : t.defaultFt[1])
  })
  const [wallSystem, setWallSystem] = useState<WallSystem>('brick')
  const [facing, setFacing] = useState<FacingDirection>('E')
  const [currency, setCurrency] = useState<BoqCurrency>('INR')
  const [open3D, setOpen3D] = useState(true)
  const [search, setSearch] = useState('')
  const [disciplines, setDisciplines] = useState<HomeDisciplineFlags>({
    architecture: true,
    furniture: true,
    electrical: true,
    plumbing: true,
    hvac: true,
    dimensions: true,
    schedule: true,
  })

  const selectTypology = (next: HomeTypology) => {
    setTypology(next)
    const spec = HOME_TYPOLOGIES.find((t) => t.id === next)
    if (!spec) return
    setPlotW(String(units === 'mm' ? spec.defaultM[0] * 1000 : units === 'm' ? spec.defaultM[0] : spec.defaultFt[0]))
    setPlotD(String(units === 'mm' ? spec.defaultM[1] * 1000 : units === 'm' ? spec.defaultM[1] : spec.defaultFt[1]))
  }

  const switchUnits = (u: CadDocument['units']) => {
    setUnits(u)
    const spec = HOME_TYPOLOGIES.find((t) => t.id === typology)
    if (!spec) return
    setPlotW(String(u === 'mm' ? spec.defaultM[0] * 1000 : u === 'm' ? spec.defaultM[0] : spec.defaultFt[0]))
    setPlotD(String(u === 'mm' ? spec.defaultM[1] * 1000 : u === 'm' ? spec.defaultM[1] : spec.defaultFt[1]))
  }

  const previewPlan = useMemo(
    () =>
      generateRealHomePlan({
        typology,
        units,
        plotWidth: Number(plotW) || undefined,
        plotDepth: Number(plotD) || undefined,
        wallSystem,
        facing,
        disciplines,
        currency,
      }),
    [typology, units, plotW, plotD, wallSystem, facing, disciplines, currency],
  )

  const liveSchedule = useMemo(() => {
    const existing = buildOpeningSchedule(doc.entities, doc.units)
    return existing.length > 0 ? existing : previewPlan.openingSchedule
  }, [doc.entities, doc.units, previewPlan.openingSchedule])

  const liveBoq = useMemo(() => {
    const hasWalls = doc.entities.some((e) => e.layerId === 'walls' && e.type === 'rect')
    if (hasWalls && doc.entities.length >= 10) {
      return estimateHomeBoq(doc.entities, previewPlan.rooms, doc.units, wallSystem, currency)
    }
    return previewPlan.boq
  }, [doc.entities, doc.units, previewPlan, wallSystem, currency])

  const filteredCatalog = useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return TOOLKIT_CATALOG
    return TOOLKIT_CATALOG.map((cat) => ({
      ...cat,
      blocks: cat.blocks.filter((b) => b.toLowerCase().includes(q) || cat.label.toLowerCase().includes(q)),
      hatches: cat.hatches.filter((h) => String(h).toLowerCase().includes(q) || cat.label.toLowerCase().includes(q)),
    })).filter((cat) => cat.blocks.length > 0 || cat.hatches.length > 0)
  }, [search])

  const toggleDisc = (k: keyof HomeDisciplineFlags) =>
    setDisciplines((d) => ({ ...d, [k]: !d[k] }))

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/75 p-4" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label="A-to-Z Toolkits & Real Home Design Studio"
        className="flex h-[min(90vh,700px)] w-[min(96vw,880px)] flex-col rounded-xl border border-[#3b475f] bg-[#141923] p-4 text-xs text-[#e2e8f0] shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-3 flex items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-white">A-to-Z Toolkits &amp; Real Home Design Studio</h2>
            <p className="text-[10px] text-[#94a3b8]">NBC-compliant floor plans · Arch + Furniture + Electrical + Plumbing + HVAC · 58 blocks · 19 hatches · BOQ</p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close Toolkits" className="rounded px-2 py-0.5 text-[#94a3b8] hover:bg-[#1f293d] hover:text-white">×</button>
        </div>

        <div className="mb-3 flex gap-1 rounded-lg border border-[#2d374c] bg-[#0b0f17] p-0.5 text-[11px]">
          {([
            ['home', 'Home Design Studio'],
            ['boq', 'BOQ & Door/Window Schedule'],
            ['browse', 'A-to-Z Toolkits (58 Blocks · 19 Hatches)'],
          ] as const).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className={`flex-1 rounded-md px-3 py-1.5 font-medium transition ${tab === id ? 'bg-[#2563eb] text-white' : 'text-[#94a3b8] hover:text-white'}`}
            >
              {label}
            </button>
          ))}
        </div>

        {tab === 'home' && (
          <div className="grid min-h-0 flex-1 grid-cols-1 gap-3 overflow-y-auto md:grid-cols-[1.25fr_1fr]">
            <div className="space-y-3 rounded-lg border border-[#273041] bg-[#0d121c] p-3">
              <div>
                <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-wide text-[#93c5fd]">Typology</div>
                <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-3">
                  {HOME_TYPOLOGIES.map((t) => (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => selectTypology(t.id)}
                      className={`rounded-lg border px-2 py-1.5 text-left transition ${typology === t.id ? 'border-[#3b82f6] bg-[#1e3a5f] text-white' : 'border-[#273041] bg-[#141923] text-[#cbd5e1] hover:border-[#3b475f]'}`}
                    >
                      <div className="text-[11px] font-semibold">{t.label}</div>
                      <div className="truncate text-[9px] text-[#94a3b8]">{units === 'ft' ? `${t.defaultFt[0]}×${t.defaultFt[1]} ft` : `${t.defaultM[0]}×${t.defaultM[1]} m`}</div>
                    </button>
                  ))}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                <label className="space-y-1">
                  <span className="text-[10px] text-[#94a3b8]">Units</span>
                  <select value={units} onChange={(e) => switchUnits(e.target.value as CadDocument['units'])} className="w-full rounded border border-[#2d374c] bg-[#141923] px-2 py-1 text-white">
                    <option value="ft">ft</option>
                    <option value="m">m</option>
                    <option value="mm">mm</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-[10px] text-[#94a3b8]">Plot Width</span>
                  <input value={plotW} onChange={(e) => setPlotW(e.target.value)} type="number" className="w-full rounded border border-[#2d374c] bg-[#141923] px-2 py-1 text-white" />
                </label>
                <label className="space-y-1">
                  <span className="text-[10px] text-[#94a3b8]">Plot Depth</span>
                  <input value={plotD} onChange={(e) => setPlotD(e.target.value)} type="number" className="w-full rounded border border-[#2d374c] bg-[#141923] px-2 py-1 text-white" />
                </label>
                <label className="space-y-1">
                  <span className="text-[10px] text-[#94a3b8]">Facing</span>
                  <select value={facing} onChange={(e) => setFacing(e.target.value as FacingDirection)} className="w-full rounded border border-[#2d374c] bg-[#141923] px-2 py-1 text-white">
                    <option value="E">East</option>
                    <option value="N">North</option>
                    <option value="W">West</option>
                    <option value="S">South</option>
                  </select>
                </label>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <label className="space-y-1">
                  <span className="text-[10px] text-[#94a3b8]">Wall System (NBC/BIS)</span>
                  <select value={wallSystem} onChange={(e) => setWallSystem(e.target.value as WallSystem)} className="w-full rounded border border-[#2d374c] bg-[#141923] px-2 py-1 text-white">
                    <option value="brick">Brick 230mm / 115mm (9" / 4.5")</option>
                    <option value="aac">AAC Block 200mm / 100mm (8" / 4")</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-[10px] text-[#94a3b8]">BOQ Currency</span>
                  <select value={currency} onChange={(e) => setCurrency(e.target.value as BoqCurrency)} className="w-full rounded border border-[#2d374c] bg-[#141923] px-2 py-1 text-white">
                    <option value="INR">INR (₹)</option>
                    <option value="USD">USD ($)</option>
                  </select>
                </label>
              </div>

              <div>
                <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-wide text-[#93c5fd]">Included Disciplines (A-to-Z Layers)</div>
                <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-3">
                  {([
                    ['architecture', 'Architecture & RCC'],
                    ['furniture', 'Furniture & Kitchen'],
                    ['electrical', 'Electrical (MEP-E)'],
                    ['plumbing', 'Plumbing (MEP-P)'],
                    ['hvac', 'HVAC & Exhaust'],
                    ['dimensions', 'Dims, Tags & North'],
                    ['schedule', 'Sheet Summary Box'],
                  ] as [keyof HomeDisciplineFlags, string][]).map(([k, label]) => (
                    <label key={k} className="flex cursor-pointer items-center gap-1.5 rounded border border-[#273041] bg-[#141923] px-2 py-1 text-[10px]">
                      <input type="checkbox" checked={disciplines[k]} onChange={() => toggleDisc(k)} className="accent-[#3b82f6]" />
                      <span>{label}</span>
                    </label>
                  ))}
                </div>
              </div>

              <label className="flex cursor-pointer items-center gap-2 text-[10.5px] text-[#cbd5e1]">
                <input type="checkbox" checked={open3D} onChange={(e) => setOpen3D(e.target.checked)} className="accent-[#3b82f6]" />
                Automatically open <span className="font-semibold text-white">2V Live 3D Split</span> after generating
              </label>

              <button
                type="button"
                onClick={() => onApplyHomePlan(previewPlan, open3D)}
                className="w-full rounded-lg bg-[#16a34a] px-4 py-2 text-xs font-semibold text-white hover:bg-[#15803d]"
              >
                Generate Complete Home Plan ({previewPlan.entities.length} Entities)
              </button>
            </div>

            <div className="flex min-h-0 flex-col gap-2.5 overflow-y-auto rounded-lg border border-[#273041] bg-[#0d121c] p-3">
              <div className="grid grid-cols-2 gap-2">
                <div className="rounded border border-[#273041] bg-[#141923] p-2">
                  <div className="text-[9.5px] text-[#94a3b8]">Gross / Carpet Area</div>
                  <div className="text-sm font-semibold text-white">{previewPlan.grossAreaSqft} / {previewPlan.carpetAreaSqft} sf</div>
                  <div className="text-[9px] text-[#94a3b8]">{previewPlan.carpetAreaSqm} m² usable</div>
                </div>
                <div className="rounded border border-[#273041] bg-[#141923] p-2">
                  <div className="text-[9.5px] text-[#94a3b8]">Rough Est. Cost</div>
                  <div className="text-sm font-semibold text-[#4ade80]">{previewPlan.boq.symbol}{previewPlan.boq.totalAmount.toLocaleString()}</div>
                  <div className="text-[9px] text-[#94a3b8]">{previewPlan.boq.symbol}{previewPlan.boq.costPerSqft}/sf</div>
                </div>
              </div>

              <div>
                <div className="mb-1 flex items-center justify-between text-[10px] font-semibold text-[#93c5fd]">
                  <span>NBC Residential Audit</span>
                  <span className="text-[#4ade80]">{previewPlan.nbcPassCount}/{previewPlan.nbcAudit.length} PASS</span>
                </div>
                <div className="space-y-1">
                  {previewPlan.nbcAudit.map((a, i) => (
                    <div key={i} className="flex items-start justify-between gap-2 rounded border border-[#273041] bg-[#141923] px-2 py-1 text-[9.5px]">
                      <div>
                        <div className="font-medium text-white">{a.room}</div>
                        <div className="text-[#94a3b8]">{a.actual}</div>
                      </div>
                      <span className={`shrink-0 rounded px-1.5 py-0.5 font-semibold ${a.status === 'PASS' ? 'bg-[#14532d] text-[#86efac]' : a.status === 'WARN' ? 'bg-[#713f12] text-[#fde047]' : 'bg-[#7f1d1d] text-[#fca5a5]'}`}>
                        {a.status}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              <div className="rounded border border-[#273041] bg-[#141923] p-2 text-[9.5px] text-[#cbd5e1]">
                <div className="mb-1 font-semibold text-[#fde047]">Orientation &amp; Planning Notes ({facing}-Facing)</div>
                <ul className="list-disc space-y-0.5 pl-4">
                  {previewPlan.vastuTips.map((tip, i) => <li key={i}>{tip}</li>)}
                </ul>
              </div>
            </div>
          </div>
        )}

        {tab === 'boq' && (
          <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto">
            <div className="grid grid-cols-1 gap-3 md:grid-cols-[1.35fr_1fr]">
              <div className="rounded-lg border border-[#273041] bg-[#0d121c] p-3">
                <div className="mb-2 flex items-center justify-between gap-2">
                  <div>
                    <div className="text-xs font-semibold text-white">Estimated Construction BOQ ({liveBoq.currency})</div>
                    <div className="text-[9.5px] text-[#94a3b8]">Rough planning estimates based on wall area, rooms &amp; MEP fixture counts.</div>
                  </div>
                  <div className="flex gap-1.5">
                    <button type="button" onClick={() => downloadCsv('cadlab-boq.csv', boqToCsv(liveBoq))} className="rounded border border-[#2d374c] bg-[#1a2232] px-2.5 py-1 text-[10px] hover:text-white">CSV</button>
                    <button
                      type="button"
                      onClick={() =>
                        onInsertScheduleTable(
                          `BOQ ESTIMATE (${liveBoq.currency})`,
                          [['Item', 'Qty', 'Unit', 'Amount'], ...liveBoq.items.map((x) => [x.item.slice(0, 22), String(x.qty), x.unit, `${liveBoq.symbol}${x.amount.toLocaleString()}`]), ['TOTAL', '', '', `${liveBoq.symbol}${liveBoq.totalAmount.toLocaleString()}`]],
                        )
                      }
                      className="rounded bg-[#2563eb] px-2.5 py-1 text-[10px] font-medium text-white hover:bg-[#1d4ed8]"
                    >
                      Insert Table
                    </button>
                  </div>
                </div>
                <table className="w-full text-left text-[10px]">
                  <thead className="border-b border-[#273041] text-[#94a3b8]">
                    <tr><th className="py-1">Item</th><th>Qty</th><th>Rate</th><th className="text-right">Amount</th></tr>
                  </thead>
                  <tbody>
                    {liveBoq.items.map((it) => (
                      <tr key={it.key} className="border-b border-[#1c2433]">
                        <td className="py-1 text-[#e2e8f0]">{it.item}</td>
                        <td className="text-[#cbd5e1]">{it.qty} {it.unit}</td>
                        <td className="text-[#94a3b8]">{liveBoq.symbol}{it.rate}</td>
                        <td className="text-right font-mono text-[#86efac]">{liveBoq.symbol}{it.amount.toLocaleString()}</td>
                      </tr>
                    ))}
                  </tbody>
                  <tfoot>
                    <tr className="font-semibold text-white">
                      <td colSpan={3} className="pt-2">Total Rough Estimate ({liveBoq.carpetAreaSqft} sf · {liveBoq.symbol}{liveBoq.costPerSqft}/sf)</td>
                      <td className="pt-2 text-right font-mono text-[#4ade80]">{liveBoq.symbol}{liveBoq.totalAmount.toLocaleString()}</td>
                    </tr>
                  </tfoot>
                </table>
              </div>

              <div className="rounded-lg border border-[#273041] bg-[#0d121c] p-3">
                <div className="mb-2 flex items-center justify-between gap-2">
                  <div className="text-xs font-semibold text-white">Door &amp; Window Schedule</div>
                  <div className="flex gap-1.5">
                    <button type="button" onClick={() => downloadCsv('cadlab-openings.csv', scheduleToCsv(liveSchedule))} className="rounded border border-[#2d374c] bg-[#1a2232] px-2 py-1 text-[10px]">CSV</button>
                    <button
                      type="button"
                      onClick={() =>
                        onInsertScheduleTable(
                          'DOOR / WINDOW SCHEDULE',
                          [['Mark', 'Type', 'Size', 'Qty'], ...liveSchedule.map((r) => [r.mark, r.kind, r.size, String(r.qty)])],
                        )
                      }
                      className="rounded bg-[#2563eb] px-2 py-1 text-[10px] text-white"
                    >
                      Insert
                    </button>
                  </div>
                </div>
                <table className="w-full text-left text-[10px]">
                  <thead className="border-b border-[#273041] text-[#94a3b8]">
                    <tr><th className="py-1">Mark</th><th>Type</th><th>Size</th><th className="text-right">Qty</th></tr>
                  </thead>
                  <tbody>
                    {liveSchedule.map((r) => (
                      <tr key={r.mark + r.size} className="border-b border-[#1c2433]">
                        <td className="py-1 font-semibold text-[#93c5fd]">{r.mark}</td>
                        <td>{r.kind}</td>
                        <td className="text-[#cbd5e1]">{r.size}</td>
                        <td className="text-right font-mono text-white">{r.qty}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <div className="mt-3 rounded border border-[#273041] bg-[#141923] p-2 text-[9.5px] text-[#94a3b8]">
                  <div className="mb-1 font-semibold text-white">NBC Quick Reference</div>
                  <div>Walls: Brick {NBC_STANDARDS.brickExtMm}/{NBC_STANDARDS.brickIntMm} mm · AAC {NBC_STANDARDS.aacExtMm}/{NBC_STANDARDS.aacIntMm} mm</div>
                  <div>Min Height: {NBC_STANDARDS.minCeilingHeightM} m · Stair: ≥{NBC_STANDARDS.stairMinWidthM} m (riser ≤{NBC_STANDARDS.stairMaxRiserMm} mm)</div>
                  <div>Living ≥{NBC_STANDARDS.livingMinAreaSqm} m² · Bed ≥{NBC_STANDARDS.bedroomMinAreaSqm} m² · Kitchen ≥{NBC_STANDARDS.kitchenMinAreaSqm} m²</div>
                </div>
              </div>
            </div>
          </div>
        )}

        {tab === 'browse' && (
          <div className="flex min-h-0 flex-1 flex-col gap-2">
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search blocks, electrical symbols, plumbing fixtures, hatches..."
              aria-label="Search toolkits"
              className="rounded-lg border border-[#2d374c] bg-[#0b0f17] px-3 py-1.5 text-[11px] text-white outline-none focus:border-[#3b82f6]"
            />
            <div className="grid min-h-0 flex-1 grid-cols-1 gap-2 overflow-y-auto md:grid-cols-2">
              {filteredCatalog.map((cat) => (
                <div key={cat.id} className="rounded-lg border border-[#273041] bg-[#0d121c] p-2.5">
                  <div className="flex items-center justify-between">
                    <div className="font-semibold text-white">{cat.label}</div>
                    <span className="rounded bg-[#1a2232] px-1.5 py-0.5 text-[9px] text-[#93c5fd]">layer: {cat.layerId}</span>
                  </div>
                  <div className="mb-2 text-[9.5px] text-[#94a3b8]">{cat.description}</div>
                  <div className="flex flex-wrap gap-1">
                    {cat.blocks.map((b) => (
                      <button
                        key={b}
                        type="button"
                        onClick={() => { onPickBlock(b); onClose() }}
                        className="flex items-center gap-1 rounded border border-[#273041] bg-[#141923] px-1.5 py-1 text-[9.5px] text-[#e2e8f0] hover:border-[#3b82f6] hover:bg-[#1e3a5f]"
                      >
                        <BlockThumb name={b} />
                        <span>{b}</span>
                      </button>
                    ))}
                  </div>
                  {cat.hatches.length > 0 && (
                    <div className="mt-2 flex flex-wrap items-center gap-1 text-[9px]">
                      <span className="text-[#64748b]">Hatches:</span>
                      {cat.hatches.map((h) => h && (
                        <button
                          key={h}
                          type="button"
                          onClick={() => { onPickHatch(h); onClose() }}
                          className="rounded border border-[#2d374c] bg-[#141923] px-1.5 py-0.5 uppercase text-[#93c5fd] hover:border-[#3b82f6]"
                        >
                          {h}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
