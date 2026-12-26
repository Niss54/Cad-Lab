// Pure TypeScript Stitch-style Floor Plan Planner, Live Element Model,
// Double-Click Inline Mini-Agent Editor & DXF R2000 Exporter.

export type ElementKind = 'wall' | 'column' | 'room' | 'door' | 'window' | 'furniture'

export interface PlanElement {
  id: string
  kind: ElementKind
  layer: string
  label: string
  x: number
  y: number
  w: number
  h: number
  color: string
  fill: string
  meta?: Record<string, string | number>
}

export interface FloorPlanModel {
  title: string
  bhk: number
  widthMm: number
  depthMm: number
  wallT: number
  innerWallT: number
  elements: PlanElement[]
  planSteps: string[]
  grossAreaSqm: number
  carpetAreaSqm: number
  carpetAreaSqft: number
  wallDeductionSqm: number
}

export interface ParsedPrompt {
  bhk: number
  widthMm: number
  depthMm: number
  title: string
  hasBalcony: boolean
  isMechanical: boolean
}

export function parseDesignPrompt(raw: string): ParsedPrompt {
  const text = raw.toLowerCase()
  const isMechanical = /\b(bracket|stand|mount|enclosure|holder|zenscreen|gx10|tray|case|jig)\b/.test(text)
  const bhkMatch = text.match(/(\d)\s*bhk/)
  const bhk = bhkMatch ? Math.max(1, Math.min(5, Number(bhkMatch[1]))) : text.includes('studio') ? 1 : 3

  const defaults: Record<number, [number, number]> = {
    1: [9000, 7000],
    2: [12000, 9000],
    3: [15000, 11000],
    4: [18000, 12000],
    5: [21000, 13000],
  }
  let [widthMm, depthMm] = defaults[bhk] ?? [15000, 11000]

  // Match e.g. "15m x 11m", "15000 x 11000", "14x10m"
  const mMatch = text.match(/(\d+(?:\.\d+)?)\s*(mm|m|ft)?\s*[x×by]+\s*(\d+(?:\.\d+)?)\s*(mm|m|ft)?/)
  if (mMatch) {
    const u1 = mMatch[2] || mMatch[4] || (Number(mMatch[1]) < 100 ? 'm' : 'mm')
    const u2 = mMatch[4] || mMatch[2] || (Number(mMatch[3]) < 100 ? 'm' : 'mm')
    const toMm = (v: number, u: string) => (u === 'm' ? v * 1000 : u === 'ft' ? v * 304.8 : v)
    const w = toMm(Number(mMatch[1]), u1)
    const d = toMm(Number(mMatch[3]), u2)
    if (w >= 6000 && d >= 5000) {
      widthMm = Math.round(w)
      depthMm = Math.round(d)
    }
  }

  return {
    bhk,
    widthMm,
    depthMm,
    title: `${bhk}BHK Residence`,
    hasBalcony: /\bbalcony|terrace|sitout|deck\b/.test(text),
    isMechanical,
  }
}

export function recalcMetrics(model: FloorPlanModel): FloorPlanModel {
  const gross = Number(((model.widthMm * model.depthMm) / 1e6).toFixed(2))
  const rooms = model.elements.filter((e) => e.kind === 'room')
  const carpet = Number(rooms.reduce((acc, r) => acc + (r.w * r.h) / 1e6, 0).toFixed(2))
  return {
    ...model,
    grossAreaSqm: gross,
    carpetAreaSqm: carpet,
    carpetAreaSqft: Number((carpet * 10.7639).toFixed(1)),
    wallDeductionSqm: Number(Math.max(0, gross - carpet).toFixed(2)),
  }
}

export function buildFloorPlan(prompt: string): FloorPlanModel {
  const parsed = parseDesignPrompt(prompt)
  const { bhk, widthMm: W, depthMm: D, hasBalcony } = parsed
  const wt = 230
  const it = 115
  const els: PlanElement[] = []

  // Exterior walls
  els.push(
    { id: 'wall_s', kind: 'wall', layer: 'A-WALL', label: 'South Exterior Wall', x: 0, y: 0, w: W, h: wt, color: '#94a3b8', fill: '#1e293b' },
    { id: 'wall_n', kind: 'wall', layer: 'A-WALL', label: 'North Exterior Wall', x: 0, y: D - wt, w: W, h: wt, color: '#94a3b8', fill: '#1e293b' },
    { id: 'wall_w', kind: 'wall', layer: 'A-WALL', label: 'West Exterior Wall', x: 0, y: wt, w: wt, h: D - 2 * wt, color: '#94a3b8', fill: '#1e293b' },
    { id: 'wall_e', kind: 'wall', layer: 'A-WALL', label: 'East Exterior Wall', x: W - wt, y: wt, w: wt, h: D - 2 * wt, color: '#94a3b8', fill: '#1e293b' },
  )

  const splitX = Math.round(W * (bhk >= 3 ? 0.44 : 0.52))
  const midY = Math.round(D * 0.5)
  els.push(
    { id: 'wall_split_v', kind: 'wall', layer: 'A-WALL', label: 'Core Partition Wall', x: splitX, y: wt, w: it, h: D - 2 * wt, color: '#94a3b8', fill: '#1e293b' },
    { id: 'wall_split_hl', kind: 'wall', layer: 'A-WALL', label: 'Living/Kitchen Wall', x: wt, y: midY, w: splitX - wt, h: it, color: '#94a3b8', fill: '#1e293b' },
  )

  // Left wing rooms
  const livW = splitX - wt
  const livD = midY - wt
  els.push({ id: 'room_living', kind: 'room', layer: 'A-TEXT', label: 'Living & Dining', x: wt, y: wt, w: livW, h: livD, color: '#38bdf8', fill: 'rgba(56,189,248,0.06)' })

  const bathW = Math.min(2800, Math.round(livW * 0.40))
  const kitW = livW - bathW - it
  const upperD = D - midY - it - wt
  els.push(
    { id: 'wall_bath', kind: 'wall', layer: 'A-WALL', label: 'Bath Partition', x: splitX - bathW, y: midY + it, w: it, h: upperD, color: '#94a3b8', fill: '#1e293b' },
    { id: 'room_kitchen', kind: 'room', layer: 'A-TEXT', label: 'Kitchen & Utility', x: wt, y: midY + it, w: kitW, h: upperD, color: '#fbbf24', fill: 'rgba(251,191,36,0.06)' },
    { id: 'room_bath', kind: 'room', layer: 'A-TEXT', label: 'Common Bath', x: splitX - bathW + it, y: midY + it, w: bathW - it, h: upperD, color: '#2dd4bf', fill: 'rgba(45,212,191,0.07)' },
  )

  // Right wing bedrooms
  const rx0 = splitX + it
  const rW = W - wt - rx0
  if (bhk === 1) {
    els.push({ id: 'room_bed_1', kind: 'room', layer: 'A-TEXT', label: 'Master Bedroom', x: rx0, y: wt, w: rW, h: D - 2 * wt, color: '#a78bfa', fill: 'rgba(167,139,250,0.07)' })
    els.push({ id: 'furn_bed_1', kind: 'furniture', layer: 'A-FURN', label: 'Queen Bed', x: rx0 + 800, y: D - wt - 2150, w: 1800, h: 2000, color: '#818cf8', fill: 'rgba(129,140,248,0.16)' })
  } else {
    els.push({ id: 'wall_split_hr', kind: 'wall', layer: 'A-WALL', label: 'Bedroom Divider Wall', x: rx0, y: midY, w: rW, h: it, color: '#94a3b8', fill: '#1e293b' })
    const topN = Math.ceil(bhk / 2)
    const botN = bhk - topN
    for (let i = 0; i < topN; i++) {
      const segW = Math.round((rW - (topN - 1) * it) / topN)
      const x = rx0 + i * (segW + it)
      if (i > 0) els.push({ id: `wall_bt_${i}`, kind: 'wall', layer: 'A-WALL', label: `Bedroom Wall T${i}`, x: x - it, y: midY + it, w: it, h: upperD, color: '#94a3b8', fill: '#1e293b' })
      els.push({
        id: `room_bed_t_${i + 1}`,
        kind: 'room',
        layer: 'A-TEXT',
        label: i === 0 ? 'Master Bedroom' : `Bedroom ${i + 1}`,
        x,
        y: midY + it,
        w: segW,
        h: upperD,
        color: '#a78bfa',
        fill: 'rgba(167,139,250,0.07)',
      })
      els.push({
        id: `furn_bed_t_${i + 1}`,
        kind: 'furniture',
        layer: 'A-FURN',
        label: i === 0 ? 'King Bed' : 'Double Bed',
        x: x + Math.round(segW * 0.2),
        y: D - wt - 2100,
        w: Math.min(1850, Math.round(segW * 0.55)),
        h: 1950,
        color: '#818cf8',
        fill: 'rgba(129,140,248,0.16)',
      })
    }
    const lowD = midY - wt
    for (let i = 0; i < botN; i++) {
      const segW = Math.round((rW - (botN - 1) * it) / botN)
      const x = rx0 + i * (segW + it)
      if (i > 0) els.push({ id: `wall_bb_${i}`, kind: 'wall', layer: 'A-WALL', label: `Bedroom Wall B${i}`, x: x - it, y: wt, w: it, h: lowD, color: '#94a3b8', fill: '#1e293b' })
      els.push({
        id: `room_bed_b_${i + 1}`,
        kind: 'room',
        layer: 'A-TEXT',
        label: `Bedroom ${topN + i + 1}`,
        x,
        y: wt,
        w: segW,
        h: lowD,
        color: '#60a5fa',
        fill: 'rgba(96,165,250,0.07)',
      })
      els.push({
        id: `furn_bed_b_${i + 1}`,
        kind: 'furniture',
        layer: 'A-FURN',
        label: 'Double Bed',
        x: x + Math.round(segW * 0.2),
        y: wt + 150,
        w: Math.min(1700, Math.round(segW * 0.55)),
        h: 1900,
        color: '#60a5fa',
        fill: 'rgba(96,165,250,0.16)',
      })
    }
  }

  // Living / kitchen / dining furniture
  els.push(
    { id: 'furn_sofa', kind: 'furniture', layer: 'A-FURN', label: 'L-Shape Sofa', x: 600, y: 950, w: 2500, h: 880, color: '#38bdf8', fill: 'rgba(56,189,248,0.15)' },
    { id: 'furn_table', kind: 'furniture', layer: 'A-FURN', label: 'Dining Table', x: Math.max(900, splitX - 2400), y: 2400, w: 1700, h: 950, color: '#38bdf8', fill: 'rgba(56,189,248,0.15)' },
    { id: 'furn_counter', kind: 'furniture', layer: 'A-FURN', label: 'Kitchen Counter', x: wt + 100, y: D - wt - 650, w: Math.max(1800, kitW - 220), h: 600, color: '#fbbf24', fill: 'rgba(251,191,36,0.16)' },
  )

  if (hasBalcony) {
    els.push({ id: 'room_balcony', kind: 'room', layer: 'A-TEXT', label: 'Balcony Deck', x: 0, y: -1550, w: splitX, h: 1550, color: '#34d399', fill: 'rgba(52,211,153,0.08)' })
  }

  // Doors & Windows
  els.push(
    { id: 'door_main', kind: 'door', layer: 'A-DOOR', label: 'Main Entrance Door', x: Math.round(W * 0.14), y: 0, w: 1050, h: wt, color: '#34d399', fill: 'rgba(52,211,153,0.35)' },
    { id: 'door_bath', kind: 'door', layer: 'A-DOOR', label: 'Bath Door', x: splitX - bathW, y: midY + 700, w: it, h: 750, color: '#34d399', fill: 'rgba(52,211,153,0.35)' },
    { id: 'door_bed_top', kind: 'door', layer: 'A-DOOR', label: 'Master Door', x: splitX, y: midY + 750, w: it, h: 900, color: '#34d399', fill: 'rgba(52,211,153,0.35)' },
    { id: 'win_liv', kind: 'window', layer: 'A-WINDOW', label: 'Living Window', x: Math.round(W * 0.25), y: 0, w: 1800, h: wt, color: '#38bdf8', fill: 'rgba(56,189,248,0.45)' },
    { id: 'win_kit', kind: 'window', layer: 'A-WINDOW', label: 'Kitchen Window', x: Math.round(W * 0.08), y: D - wt, w: 1400, h: wt, color: '#38bdf8', fill: 'rgba(56,189,248,0.45)' },
    { id: 'win_master', kind: 'window', layer: 'A-WINDOW', label: 'Master Window', x: Math.round(W * 0.65), y: D - wt, w: 1600, h: wt, color: '#38bdf8', fill: 'rgba(56,189,248,0.45)' },
  )

  // Structural columns (S-COLS)
  const colS = 300
  const colXs = [0, splitX - colS / 2, W - colS]
  const colYs = [0, midY - colS / 2, D - colS]
  let ci = 1
  for (const cx of colXs) {
    for (const cy of colYs) {
      els.push({ id: `col_${ci++}`, kind: 'column', layer: 'S-COLS', label: `Column C${ci - 1}`, x: Math.round(cx), y: Math.round(cy), w: colS, h: colS, color: '#f87171', fill: '#7f1d1d' })
    }
  }

  const gross = Number(((W * D) / 1e6).toFixed(2))
  const planSteps = [
    `Parsed intent: ${bhk}BHK layout on ${(W / 1000).toFixed(1)}m × ${(D / 1000).toFixed(1)}m footprint (${gross} m² gross).`,
    `Reserved exterior walls (${wt} mm) & interior partitions (${it} mm) on A-WALL.`,
    `Placed ${colXs.length * colYs.length} structural columns (300×300 mm) on S-COLS.`,
    `Allocated Living/Dining, Kitchen, Common Bath & ${bhk} Bedroom zone(s) with doors, windows & furniture.`,
    hasBalcony ? 'Added front Balcony Deck (1.55m deep).' : 'Tip: type "add balcony" in chat or double-click any element to edit it inline.',
  ]

  return recalcMetrics({
    title: parsed.title,
    bhk,
    widthMm: W,
    depthMm: D,
    wallT: wt,
    innerWallT: it,
    elements: els,
    planSteps,
    grossAreaSqm: gross,
    carpetAreaSqm: 0,
    carpetAreaSqft: 0,
    wallDeductionSqm: 0,
  })
}

export function applyInlineEdit(
  model: FloorPlanModel,
  elementId: string,
  instruction: string,
): { next: FloorPlanModel; reply: string } {
  const txt = instruction.trim()
  const lower = txt.toLowerCase()
  const idx = model.elements.findIndex((e) => e.id === elementId)
  if (idx === -1) return { next: model, reply: 'Element not found.' }
  const target = model.elements[idx]

  if (/\b(delete|remove|drop)\b/.test(lower)) {
    const next = recalcMetrics({ ...model, elements: model.elements.filter((e) => e.id !== elementId) })
    return { next, reply: `Deleted "${target.label}". Undo anytime.` }
  }

  const updated = { ...target }
  const changes: string[] = []

  // Rename: "rename to Study Room"
  const ren = txt.match(/rename\s+(?:to\s+)?(.+)/i)
  if (ren) {
    updated.label = ren[1].trim()
    changes.push(`renamed → "${updated.label}"`)
  }

  // Exact resize: "resize to 4500 x 3800" or "4.5m x 3.8m"
  const rs = lower.match(/(?:resize|size|set)\s*(?:to)?\s*(\d+(?:\.\d+)?)\s*(mm|m)?\s*[x×]\s*(\d+(?:\.\d+)?)\s*(mm|m)?/)
  if (rs) {
    const u1 = rs[2] || rs[4] || (Number(rs[1]) < 40 ? 'm' : 'mm')
    const u2 = rs[4] || rs[2] || (Number(rs[3]) < 40 ? 'm' : 'mm')
    updated.w = Math.max(100, Math.round(u1 === 'm' ? Number(rs[1]) * 1000 : Number(rs[1])))
    updated.h = Math.max(100, Math.round(u2 === 'm' ? Number(rs[3]) * 1000 : Number(rs[3])))
    changes.push(`resized → ${(updated.w / 1000).toFixed(2)}m × ${(updated.h / 1000).toFixed(2)}m`)
  }

  // Relative width/height edits
  const deltaMatch = lower.match(/(\d+(?:\.\d+)?)\s*(mm|m|cm)?/)
  const rawDelta = deltaMatch ? Number(deltaMatch[1]) * (deltaMatch[2] === 'm' ? 1000 : deltaMatch[2] === 'cm' ? 10 : 1) : 500
  const deltaMm = Math.max(100, Math.round(rawDelta))

  if (/\b(wider|widen|increase width)\b/.test(lower)) {
    updated.w += deltaMm
    changes.push(`width +${deltaMm} mm`)
  } else if (/\b(narrow|narrower|decrease width|shrink width)\b/.test(lower)) {
    updated.w = Math.max(200, updated.w - deltaMm)
    changes.push(`width -${deltaMm} mm`)
  }
  if (/\b(taller|longer|bigger height|increase height|increase depth|bigger)\b/.test(lower) && !changes.length) {
    updated.h += deltaMm
    changes.push(`height +${deltaMm} mm`)
  } else if (/\b(shorter|smaller)\b/.test(lower) && !changes.length) {
    updated.h = Math.max(200, updated.h - deltaMm)
    changes.push(`height -${deltaMm} mm`)
  }

  // Move left/right/up/down
  if (/\bright\b/.test(lower)) { updated.x += deltaMm; changes.push(`moved right ${deltaMm} mm`) }
  if (/\bleft\b/.test(lower)) { updated.x -= deltaMm; changes.push(`moved left ${deltaMm} mm`) }
  if (/\bup\b/.test(lower)) { updated.y += deltaMm; changes.push(`moved up ${deltaMm} mm`) }
  if (/\bdown\b/.test(lower)) { updated.y -= deltaMm; changes.push(`moved down ${deltaMm} mm`) }

  if (!changes.length) {
    updated.label = txt
    changes.push(`label updated → "${txt}"`)
  }

  const els = model.elements.slice()
  els[idx] = updated
  const next = recalcMetrics({ ...model, elements: els })
  return { next, reply: `Updated "${target.label}": ${changes.join(', ')}. Area recalculated.` }
}

export function applyGlobalChat(model: FloorPlanModel, message: string): { next: FloorPlanModel; reply: string } {
  const lower = message.toLowerCase()
  if (/\b\d\s*bhk|studio\b/.test(lower) || /\b(\d+)\s*(?:m|mm)?\s*[x×]\s*(\d+)/.test(lower)) {
    const next = buildFloorPlan(message)
    return {
      next,
      reply: `Generated ${next.title} (${(next.widthMm / 1000).toFixed(1)}m × ${(next.depthMm / 1000).toFixed(1)}m). Gross ${next.grossAreaSqm} m², Carpet ${next.carpetAreaSqm} m² (${next.carpetAreaSqft} ft²). Double-click any element to fine-tune it inline.`,
    }
  }
  if (/\bbalcony|terrace|deck\b/.test(lower)) {
    const already = model.elements.some((e) => e.id === 'room_balcony')
    if (already) return { next: model, reply: 'A balcony deck already exists — double-click it to resize or move it.' }
    const next = recalcMetrics({
      ...model,
      elements: [
        ...model.elements,
        { id: 'room_balcony', kind: 'room', layer: 'A-TEXT', label: 'Balcony Deck', x: 0, y: -1550, w: Math.round(model.widthMm * 0.45), h: 1550, color: '#34d399', fill: 'rgba(52,211,153,0.08)' },
      ],
    })
    return { next, reply: `Added Balcony Deck (${((model.widthMm * 0.45 * 1550) / 1e6).toFixed(1)} m²). Carpet area updated to ${next.carpetAreaSqm} m².` }
  }
  if (/\bmaster\b/.test(lower)) {
    const master = model.elements.find((e) => e.label.toLowerCase().includes('master'))
    if (master) return applyInlineEdit(model, master.id, message)
  }
  if (/\bkitchen\b/.test(lower)) {
    const kit = model.elements.find((e) => e.label.toLowerCase().includes('kitchen'))
    if (kit) return applyInlineEdit(model, kit.id, message)
  }
  if (/\bliving\b/.test(lower)) {
    const liv = model.elements.find((e) => e.label.toLowerCase().includes('living'))
    if (liv) return applyInlineEdit(model, liv.id, message)
  }
  return {
    next: model,
    reply: 'Try: "3BHK 16m x 12m", "add balcony", "widen master bedroom by 500mm", or double-click any room/wall/door/furniture directly on the canvas.',
  }
}

export function exportModelToDxf(model: FloorPlanModel): string {
  const lines: string[] = []
  const pair = (c: number, v: string | number) => { lines.push(String(c), String(v)) }
  pair(0, 'SECTION'); pair(2, 'HEADER'); pair(9, '$ACADVER'); pair(1, 'AC1015'); pair(9, '$INSUNITS'); pair(70, 4); pair(0, 'ENDSEC')
  const layers = Array.from(new Set(model.elements.map((e) => e.layer)))
  pair(0, 'SECTION'); pair(2, 'TABLES'); pair(0, 'TABLE'); pair(2, 'LAYER'); pair(70, layers.length)
  for (const l of layers) { pair(0, 'LAYER'); pair(2, l); pair(70, 0); pair(62, 7); pair(6, 'CONTINUOUS') }
  pair(0, 'ENDTAB'); pair(0, 'ENDSEC')
  pair(0, 'SECTION'); pair(2, 'ENTITIES')
  for (const e of model.elements) {
    pair(0, 'LWPOLYLINE'); pair(8, e.layer); pair(90, 4); pair(70, 1)
    pair(10, e.x); pair(20, e.y)
    pair(10, e.x + e.w); pair(20, e.y)
    pair(10, e.x + e.w); pair(20, e.y + e.h)
    pair(10, e.x); pair(20, e.y + e.h)
    if (e.kind === 'room') {
      pair(0, 'TEXT'); pair(8, 'A-TEXT'); pair(10, e.x + e.w / 2); pair(20, e.y + e.h / 2); pair(30, 0); pair(40, 210); pair(1, `${e.label} (${((e.w * e.h) / 1e6).toFixed(1)} m2)`)
    }
  }
  pair(0, 'ENDSEC'); pair(0, 'EOF')
  return lines.join('\n') + '\n'
}
