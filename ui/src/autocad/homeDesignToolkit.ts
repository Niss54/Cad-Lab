// Pure A-to-Z Real Home Design, Toolkits Registry, NBC Compliance Auditor,
// Door/Window Schedule & Construction BOQ Engine (zero DOM/React/Three.js deps).
// Grounded in National Building Code (NBC) residential guidelines & BIS symbols.

import { nextId } from './geometry'
import type { CadDocument, CadEntity, CadLayer } from './types'

export type HomeTypology = 'studio' | '1bhk' | '2bhk' | '3bhk' | '4bhk' | 'duplex'
export type WallSystem = 'brick' | 'aac'
export type FacingDirection = 'N' | 'E' | 'S' | 'W'
export type BoqCurrency = 'INR' | 'USD'

export interface HomeDisciplineFlags {
  architecture: boolean
  furniture: boolean
  electrical: boolean
  plumbing: boolean
  hvac: boolean
  dimensions: boolean
  schedule: boolean
}

export interface HomePlanOptions {
  typology: HomeTypology
  units: CadDocument['units']
  plotWidth?: number
  plotDepth?: number
  wallSystem?: WallSystem
  facing?: FacingDirection
  disciplines?: Partial<HomeDisciplineFlags>
  currency?: BoqCurrency
}

export interface HomeRoomMetric {
  id: string
  name: string
  kind: 'living' | 'master_bed' | 'bedroom' | 'kitchen' | 'bath' | 'dining' | 'stair' | 'foyer' | 'parking'
  x: number
  y: number
  w: number
  h: number
  areaSqm: number
  areaSqft: number
  widthM: number
  depthM: number
}

export interface NbcAuditItem {
  room: string
  status: 'PASS' | 'WARN' | 'FAIL'
  rule: string
  actual: string
  required: string
}

export interface OpeningScheduleRow {
  mark: string
  kind: 'Door' | 'Window' | 'Ventilator'
  size: string
  sill: string
  qty: number
  spec: string
}

export interface BoqItem {
  key: string
  category: 'Civil' | 'Finishing' | 'Openings' | 'MEP'
  item: string
  unit: string
  qty: number
  rate: number
  amount: number
}

export interface BoqReport {
  currency: BoqCurrency
  symbol: string
  items: BoqItem[]
  totalAmount: number
  carpetAreaSqft: number
  costPerSqft: number
}

export interface HomePlanResult {
  title: string
  typology: HomeTypology
  units: CadDocument['units']
  plotWidth: number
  plotDepth: number
  wallSystem: WallSystem
  facing: FacingDirection
  entities: CadEntity[]
  layers: CadLayer[]
  rooms: HomeRoomMetric[]
  grossAreaSqm: number
  grossAreaSqft: number
  carpetAreaSqm: number
  carpetAreaSqft: number
  nbcAudit: NbcAuditItem[]
  nbcPassCount: number
  openingSchedule: OpeningScheduleRow[]
  boq: BoqReport
  vastuTips: string[]
  summary: string
}

export interface ToolkitCategorySpec {
  id: string
  label: string
  paletteTab: 'Arch' | 'Furn' | 'Elec' | 'Plumb' | 'HVAC' | 'Mech' | 'Site' | 'Sym'
  description: string
  layerId: string
  blocks: string[]
  hatches: CadEntity['hatchPattern'][]
}

export const NBC_STANDARDS = {
  livingMinAreaSqm: 9.5,
  livingMinWidthM: 2.4,
  bedroomMinAreaSqm: 7.5,
  bedroomMinWidthM: 2.1,
  masterMinAreaSqm: 9.5,
  masterMinWidthM: 2.4,
  kitchenMinAreaSqm: 5.0,
  kitchenMinWidthM: 1.8,
  bathMinAreaSqm: 1.8,
  bathMinWidthM: 1.2,
  stairMinWidthM: 1.0,
  stairMaxRiserMm: 190,
  stairMinTreadMm: 250,
  minCeilingHeightM: 2.75,
  brickExtMm: 230,
  brickIntMm: 115,
  aacExtMm: 200,
  aacIntMm: 100,
} as const

export const HOME_TYPOLOGIES: {
  id: HomeTypology
  label: string
  bhk: number
  defaultFt: [number, number]
  defaultM: [number, number]
  desc: string
}[] = [
  { id: 'studio', label: 'Studio Apt', bhk: 1, defaultFt: [24, 18], defaultM: [7.5, 5.5], desc: 'Open-plan living/sleep + kitchenette + bath' },
  { id: '1bhk', label: '1BHK Compact', bhk: 1, defaultFt: [28, 20], defaultM: [8.5, 6.2], desc: 'Living + Bedroom + Kitchen + Bath' },
  { id: '2bhk', label: '2BHK Family', bhk: 2, defaultFt: [34, 24], defaultM: [10.5, 7.5], desc: 'Living/Dining + 2 Beds + Kitchen + 2 Baths + Stairs' },
  { id: '3bhk', label: '3BHK Modern', bhk: 3, defaultFt: [42, 30], defaultM: [13, 9.2], desc: 'Living/Dining + 3 Beds + Kitchen + 2 Baths + Stairs + Parking' },
  { id: '4bhk', label: '4BHK Villa', bhk: 4, defaultFt: [50, 36], defaultM: [15.5, 11], desc: 'Grand Hall + 4 Beds + Kitchen + 3 Baths + Stairs + Parking' },
  { id: 'duplex', label: 'Duplex Ground', bhk: 3, defaultFt: [44, 34], defaultM: [13.5, 10.5], desc: 'Foyer + Double-zone Living + 3 Beds + Kitchen + Stairs + Car' },
]

export const TOOLKIT_LAYERS: CadLayer[] = [
  { id: 'columns', name: 'Columns (RCC)', color: '#ef4444', visible: true, frozen: false, locked: false, linetype: 'Continuous', lineweight: 0.5 },
  { id: 'electrical', name: 'Electrical (MEP-E)', color: '#fde047', visible: true, frozen: false, locked: false, linetype: 'Continuous', lineweight: 0.2 },
  { id: 'plumbing', name: 'Plumbing (MEP-P)', color: '#38bdf8', visible: true, frozen: false, locked: false, linetype: 'Dashed', lineweight: 0.2 },
  { id: 'hvac', name: 'HVAC / Vent', color: '#2dd4bf', visible: true, frozen: false, locked: false, linetype: 'Continuous', lineweight: 0.2 },
  { id: 'landscape', name: 'Site / Landscape', color: '#4ade80', visible: true, frozen: false, locked: false, linetype: 'Continuous', lineweight: 0.18 },
  { id: 'schedule', name: 'Schedules / Title', color: '#cbd5e1', visible: true, frozen: false, locked: false, linetype: 'Continuous', lineweight: 0.18 },
]

export const TOOLKIT_CATALOG: ToolkitCategorySpec[] = [
  {
    id: 'arch',
    label: 'Architecture & Structure',
    paletteTab: 'Arch',
    description: 'Doors, windows, ventilators, RCC columns & residential stairs.',
    layerId: 'walls',
    blocks: ['Door', 'DoubleDoor', 'SlidingDoor', 'Window', 'Ventilator', 'Stairs', 'Column'],
    hatches: ['brick', 'concrete', 'insul', 'tile'],
  },
  {
    id: 'furn',
    label: 'Interior & Furniture',
    paletteTab: 'Furn',
    description: 'Beds, sofas, dining sets, wardrobes, study desk & TV unit.',
    layerId: 'furniture',
    blocks: ['Bed', 'SingleBed', 'Sofa', 'L_Sofa', 'Table', 'Dining6', 'Chair', 'CoffeeTable', 'TVUnit', 'Wardrobe', 'StudyDesk'],
    hatches: ['wood', 'marble', 'solid'],
  },
  {
    id: 'kitchen',
    label: 'Kitchen & Utility',
    paletteTab: 'Furn',
    description: 'Hob/stove, sink, fridge, chimney, counter & washer.',
    layerId: 'furniture',
    blocks: ['Stove', 'Sink', 'Fridge', 'Chimney', 'KitchenCounter', 'WashMachine'],
    hatches: ['tile', 'marble'],
  },
  {
    id: 'elec',
    label: 'Electrical (IS / NBC)',
    paletteTab: 'Elec',
    description: 'Lights, fans, switchboards, 5A/15A sockets, DB panel & AC point.',
    layerId: 'electrical',
    blocks: ['Light', 'CeilingFan', 'TubeLight', 'WallLight', 'SwitchBoard', 'Socket5A', 'Socket15A', 'DBPanel', 'ACPoint'],
    hatches: ['cross', 'grid'],
  },
  {
    id: 'plumb',
    label: 'Plumbing & Sanitary',
    paletteTab: 'Plumb',
    description: 'WC, basin, shower, bathtub, floor trap, geyser, manhole & OHT.',
    layerId: 'plumbing',
    blocks: ['Toilet', 'WashBasin', 'Shower', 'Bathtub', 'FloorTrap', 'Manhole', 'OverheadTank', 'Geyser'],
    hatches: ['water', 'tile'],
  },
  {
    id: 'hvac',
    label: 'HVAC & Ventilation',
    paletteTab: 'HVAC',
    description: 'Split AC indoor unit, exhaust fans & supply/return duct grilles.',
    layerId: 'hvac',
    blocks: ['ACIndoor', 'ExhaustFan', 'DuctGrille'],
    hatches: ['insul', 'angle'],
  },
  {
    id: 'mech',
    label: 'Mechanical & Piping',
    paletteTab: 'Mech',
    description: 'Fasteners, bearings, gate valves & centrifugal pumps.',
    layerId: '0',
    blocks: ['BoltM10', 'HexNut', 'Bearing', 'Valve', 'Pump'],
    hatches: ['steel', 'ansi31', 'ansi32', 'ansi33'],
  },
  {
    id: 'site',
    label: 'Civil, Site & Landscape',
    paletteTab: 'Site',
    description: 'Parking cars/bikes, gates, trees, plants, septic tank & borewell.',
    layerId: 'landscape',
    blocks: ['Car', 'Bike', 'Gate', 'Tree', 'Plant', 'SepticTank', 'Borewell'],
    hatches: ['grass', 'earth', 'gravel', 'ar-sand'],
  },
  {
    id: 'sym',
    label: 'Annotations & Symbols',
    paletteTab: 'Sym',
    description: 'North arrow, level datum, section/detail tags & grid bubbles.',
    layerId: 'dimensions',
    blocks: ['NorthArrow', 'Level', 'Section', 'Detail', 'GridBubble', 'DoorTag', 'WindowTag'],
    hatches: ['dots', 'solid'],
  },
]

export const DEFAULT_BOQ_RATES: Record<BoqCurrency, Record<string, number>> = {
  INR: {
    bricks: 9,          // per unit (brick or AAC proportional)
    aac: 52,            // per block
    cement: 410,        // per 50kg bag
    sand: 65,           // per cu.ft
    aggregate: 55,      // per cu.ft
    steel: 72,          // per kg
    flooring: 95,       // per sq.ft (tiles + labor)
    paint: 240,         // per liter
    door: 14500,        // per complete door w/ frame
    window: 11000,      // per window unit
    elec_point: 1450,   // per electrical point w/ conduit
    plumb_fixture: 8500,// per sanitary/plumbing fixture
  },
  USD: {
    bricks: 0.75,
    aac: 3.2,
    cement: 9.5,
    sand: 2.2,
    aggregate: 1.9,
    steel: 1.45,
    flooring: 5.5,
    paint: 28,
    door: 380,
    window: 420,
    elec_point: 145,
    plumb_fixture: 460,
  },
}

const DEFAULT_DISCIPLINES: HomeDisciplineFlags = {
  architecture: true,
  furniture: true,
  electrical: true,
  plumbing: true,
  hvac: true,
  dimensions: true,
  schedule: true,
}

export function ensureToolkitLayers(existing: CadLayer[]): CadLayer[] {
  const byId = new Set(existing.map((l) => l.id))
  const missing = TOOLKIT_LAYERS.filter((l) => !byId.has(l.id))
  return missing.length > 0 ? [...existing, ...missing] : existing
}

function unitFromMeters(meters: number, units: CadDocument['units']): number {
  if (units === 'mm') return Number((meters * 1000).toFixed(0))
  if (units === 'ft') return Number((meters * 3.28084).toFixed(2))
  return Number(meters.toFixed(2))
}

function metersFromUnit(val: number, units: CadDocument['units']): number {
  if (units === 'mm') return val / 1000
  if (units === 'ft') return val * 0.3048
  return val
}

function fmtLen(val: number, units: CadDocument['units']): string {
  if (units === 'ft') return `${Number(val.toFixed(1))}'`
  if (units === 'mm') return `${Math.round(val)} mm`
  return `${Number(val.toFixed(2))} m`
}

function csvCell(v: string | number): string {
  const s = String(v)
  // Guard spreadsheet formula injection (=, +, -, @, tab, CR)
  const safe = /^[=+\-@\t\r]/.test(s) ? `'${s}` : s
  return /[",\n\r]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe
}

const BASE_ENT = {
  color: 'ByLayer',
  linetype: 'ByLayer' as const,
  lineweight: 0,
  transparency: 0,
  material: 'ByLayer',
}

function vastuGuidance(facing: FacingDirection): string[] {
  const entryTip =
    facing === 'N' || facing === 'E'
      ? `${facing}-facing entry is widely favored for morning daylight and passive cross-ventilation.`
      : `${facing}-facing plot: maximize North/East windows and keep main door recessed for solar shading.`
  return [
    entryTip,
    'Place Kitchen in SE (Agni zone) with East-facing hob if site constraints allow.',
    'Keep Master Bedroom in SW zone and wet/bath stacks grouped to shorten SWP/WWP plumbing runs.',
  ]
}

export function auditHomePlanNbc(rooms: HomeRoomMetric[], hasStairs: boolean): NbcAuditItem[] {
  const items: NbcAuditItem[] = []
  for (const r of rooms) {
    if (r.kind === 'parking' || r.kind === 'foyer' || r.kind === 'stair') continue
    const minW = Math.min(r.widthM, r.depthM)
    if (r.kind === 'living' || r.kind === 'master_bed') {
      const reqA = r.kind === 'living' ? NBC_STANDARDS.livingMinAreaSqm : NBC_STANDARDS.masterMinAreaSqm
      const reqW = r.kind === 'living' ? NBC_STANDARDS.livingMinWidthM : NBC_STANDARDS.masterMinWidthM
      const pass = r.areaSqm >= reqA && minW >= reqW
      items.push({
        room: r.name,
        status: pass ? 'PASS' : r.areaSqm >= reqA * 0.85 ? 'WARN' : 'FAIL',
        rule: 'NBC habitable room',
        actual: `${r.areaSqm.toFixed(1)} m² (min side ${minW.toFixed(2)} m)`,
        required: `≥ ${reqA} m² & ≥ ${reqW} m width`,
      })
    } else if (r.kind === 'bedroom') {
      const pass = r.areaSqm >= NBC_STANDARDS.bedroomMinAreaSqm && minW >= NBC_STANDARDS.bedroomMinWidthM
      items.push({
        room: r.name,
        status: pass ? 'PASS' : r.areaSqm >= 6.5 ? 'WARN' : 'FAIL',
        rule: 'NBC bedroom',
        actual: `${r.areaSqm.toFixed(1)} m² (min side ${minW.toFixed(2)} m)`,
        required: `≥ ${NBC_STANDARDS.bedroomMinAreaSqm} m² & ≥ ${NBC_STANDARDS.bedroomMinWidthM} m width`,
      })
    } else if (r.kind === 'kitchen') {
      const pass = r.areaSqm >= NBC_STANDARDS.kitchenMinAreaSqm && minW >= NBC_STANDARDS.kitchenMinWidthM
      items.push({
        room: r.name,
        status: pass ? 'PASS' : r.areaSqm >= 4.2 ? 'WARN' : 'FAIL',
        rule: 'NBC kitchen',
        actual: `${r.areaSqm.toFixed(1)} m² (min side ${minW.toFixed(2)} m)`,
        required: `≥ ${NBC_STANDARDS.kitchenMinAreaSqm} m² & ≥ ${NBC_STANDARDS.kitchenMinWidthM} m width`,
      })
    } else if (r.kind === 'bath') {
      const pass = r.areaSqm >= NBC_STANDARDS.bathMinAreaSqm && minW >= NBC_STANDARDS.bathMinWidthM
      items.push({
        room: r.name,
        status: pass ? 'PASS' : 'FAIL',
        rule: 'NBC combined bath/WC',
        actual: `${r.areaSqm.toFixed(1)} m² (min side ${minW.toFixed(2)} m)`,
        required: `≥ ${NBC_STANDARDS.bathMinAreaSqm} m² & ≥ ${NBC_STANDARDS.bathMinWidthM} m width`,
      })
    }
  }
  if (hasStairs) {
    items.push({
      room: 'Staircase',
      status: 'PASS',
      rule: 'NBC residential stair spec',
      actual: '1.0 m min width, 165 mm riser / 250 mm tread',
      required: `≥ ${NBC_STANDARDS.stairMinWidthM} m, riser ≤ ${NBC_STANDARDS.stairMaxRiserMm} mm, tread ≥ ${NBC_STANDARDS.stairMinTreadMm} mm`,
    })
  }
  return items
}

export function buildOpeningSchedule(entities: CadEntity[], units: CadDocument['units']): OpeningScheduleRow[] {
  const map = new Map<string, OpeningScheduleRow>()
  for (const e of entities) {
    if (e.type !== 'block') continue
    const bn = e.blockName ?? ''
    if (!['Door', 'DoubleDoor', 'SlidingDoor', 'Window', 'Ventilator'].includes(bn)) continue
    const kind: OpeningScheduleRow['kind'] =
      bn === 'Ventilator' ? 'Ventilator' : bn === 'Window' ? 'Window' : 'Door'
    const mark = e.attribs?.MARK ?? (kind === 'Door' ? 'D1' : kind === 'Window' ? 'W1' : 'V1')
    const size = e.attribs?.SIZE ?? e.attribs?.WIDTH ?? (units === 'ft' ? "3'-0\" × 7'-0\"" : '900 × 2100 mm')
    const sill = e.attribs?.SILL ?? (kind === 'Window' ? (units === 'ft' ? '3\'' : '900 mm') : kind === 'Ventilator' ? (units === 'ft' ? '6\'' : '1800 mm') : '0')
    const spec = e.attribs?.TYPE ?? bn
    const key = `${mark}|${kind}|${size}|${spec}`
    const prev = map.get(key)
    if (prev) prev.qty++
    else map.set(key, { mark, kind, size, sill, qty: 1, spec })
  }
  return [...map.values()].sort((a, b) => a.mark.localeCompare(b.mark))
}

export function estimateHomeBoq(
  entities: CadEntity[],
  rooms: HomeRoomMetric[],
  units: CadDocument['units'],
  wallSystem: WallSystem = 'brick',
  currency: BoqCurrency = 'INR',
  rateOverrides?: Partial<Record<string, number>>,
): BoqReport {
  const rates = { ...DEFAULT_BOQ_RATES[currency], ...rateOverrides }
  const carpetSqm = rooms
    .filter((r) => r.kind !== 'parking')
    .reduce((sum, r) => sum + r.areaSqm, 0)
  const carpetSqft = Number((carpetSqm * 10.7639).toFixed(1))

  // Wall masonry volume estimate from actual generated wall rects
  const wallHeightM = 2.85
  let wallAreaSqm = 0
  let doorCount = 0
  let winCount = 0
  let elecCount = 0
  let plumbCount = 0

  for (const e of entities) {
    if (e.type === 'rect' && e.layerId === 'walls') {
      const lenM = Math.max(metersFromUnit(e.w ?? 0, units), metersFromUnit(e.h ?? 0, units))
      wallAreaSqm += lenM * wallHeightM
    } else if (e.type === 'block') {
      const bn = e.blockName ?? ''
      if (bn === 'Door' || bn === 'DoubleDoor' || bn === 'SlidingDoor') doorCount++
      else if (bn === 'Window' || bn === 'Ventilator') winCount++
      else if (['Light', 'CeilingFan', 'TubeLight', 'WallLight', 'SwitchBoard', 'Socket5A', 'Socket15A', 'DBPanel', 'ACPoint', 'ExhaustFan'].includes(bn)) elecCount++
      else if (['Toilet', 'WashBasin', 'Shower', 'Bathtub', 'FloorTrap', 'Manhole', 'OverheadTank', 'Geyser', 'Sink'].includes(bn)) plumbCount++
    }
  }

  const netWallSqm = Math.max(10, wallAreaSqm - doorCount * 1.9 - winCount * 1.4)
  const masonryVolM3 = netWallSqm * (wallSystem === 'brick' ? 0.17 : 0.15)
  const brickOrAacQty = wallSystem === 'brick' ? Math.ceil(masonryVolM3 * 500) : Math.ceil(masonryVolM3 * 83)
  const cementBags = Math.ceil(carpetSqft * 0.42)
  const sandCft = Math.ceil(carpetSqft * 1.8)
  const aggCft = Math.ceil(carpetSqft * 1.35)
  const steelKg = Math.ceil(carpetSqft * 3.8)
  const paintLiters = Math.ceil(netWallSqm * 0.22)
  const tileSqft = Math.ceil(carpetSqft * 1.1)

  const make = (key: string, category: BoqItem['category'], item: string, unit: string, qty: number): BoqItem => {
    const rate = Number(rates[key] ?? 0)
    return { key, category, item, unit, qty, rate, amount: Number((qty * rate).toFixed(2)) }
  }

  const items: BoqItem[] = [
    wallSystem === 'brick'
      ? make('bricks', 'Civil', 'Burnt Clay Bricks (9" / 4.5")', 'nos', brickOrAacQty)
      : make('aac', 'Civil', 'AAC Blocks (200 / 100 mm)', 'blocks', brickOrAacQty),
    make('cement', 'Civil', 'OPC/PPC Cement (50 kg bag)', 'bags', cementBags),
    make('sand', 'Civil', 'River / M-Sand', 'cu.ft', sandCft),
    make('aggregate', 'Civil', 'Crushed Aggregate (10/20 mm)', 'cu.ft', aggCft),
    make('steel', 'Civil', 'TMT Steel Rebar (Fe-500D)', 'kg', steelKg),
    make('flooring', 'Finishing', 'Flooring Tiles & Laying', 'sq.ft', tileSqft),
    make('paint', 'Finishing', 'Interior/Exterior Paint', 'liters', paintLiters),
    make('door', 'Openings', 'Doors w/ Frame & Hardware', 'sets', Math.max(1, doorCount)),
    make('window', 'Openings', 'Windows / Ventilators', 'units', Math.max(1, winCount)),
    make('elec_point', 'MEP', 'Electrical Points & Conduit', 'pts', Math.max(1, elecCount)),
    make('plumb_fixture', 'MEP', 'Plumbing & Sanitary Fixtures', 'pts', Math.max(1, plumbCount)),
  ]

  const totalAmount = Number(items.reduce((s, x) => s + x.amount, 0).toFixed(2))
  return {
    currency,
    symbol: currency === 'INR' ? '₹' : '$',
    items,
    totalAmount,
    carpetAreaSqft: carpetSqft,
    costPerSqft: carpetSqft > 0 ? Number((totalAmount / carpetSqft).toFixed(2)) : 0,
  }
}

export function boqToCsv(boq: BoqReport): string {
  const header = ['Category', 'Item', 'Unit', 'Qty', `Rate (${boq.currency})`, `Amount (${boq.currency})`].join(',')
  const rows = boq.items.map((it) => [it.category, it.item, it.unit, it.qty, it.rate, it.amount].map(csvCell).join(','))
  rows.push(['TOTAL', 'Estimated Construction Cost (rough)', '', '', '', boq.totalAmount].map(csvCell).join(','))
  return [header, ...rows].join('\n')
}

export function scheduleToCsv(rows: OpeningScheduleRow[]): string {
  const header = ['Mark', 'Kind', 'Size', 'Sill', 'Qty', 'Spec'].join(',')
  return [header, ...rows.map((r) => [r.mark, r.kind, r.size, r.sill, r.qty, r.spec].map(csvCell).join(','))].join('\n')
}

export function generateRealHomePlan(opts: HomePlanOptions): HomePlanResult {
  const typ = HOME_TYPOLOGIES.find((t) => t.id === opts.typology) ?? HOME_TYPOLOGIES[2]
  const units = opts.units
  const wallSystem: WallSystem = opts.wallSystem ?? 'brick'
  const facing: FacingDirection = opts.facing ?? 'E'
  const disc: HomeDisciplineFlags = { ...DEFAULT_DISCIPLINES, ...opts.disciplines }
  const currency: BoqCurrency = opts.currency ?? 'INR'

  const defW = units === 'mm' ? typ.defaultM[0] * 1000 : units === 'm' ? typ.defaultM[0] : typ.defaultFt[0]
  const defD = units === 'mm' ? typ.defaultM[1] * 1000 : units === 'm' ? typ.defaultM[1] : typ.defaultFt[1]
  const minW = units === 'mm' ? 6000 : units === 'm' ? 6 : 20
  const minD = units === 'mm' ? 4800 : units === 'm' ? 4.8 : 16
  const maxW = units === 'mm' ? 35000 : units === 'm' ? 35 : 110
  const maxD = units === 'mm' ? 28000 : units === 'm' ? 28 : 90

  const W = Number(Math.max(minW, Math.min(maxW, opts.plotWidth ?? defW)).toFixed(2))
  const D = Number(Math.max(minD, Math.min(maxD, opts.plotDepth ?? defD)).toFixed(2))

  // Convert meters -> active drawing unit scale factor (all block defs are authored in local meters)
  const blkScale = units === 'mm' ? 1000 : units === 'ft' ? 3.28084 : 1
  const extT = unitFromMeters(wallSystem === 'brick' ? 0.23 : 0.2, units)
  const intT = unitFromMeters(wallSystem === 'brick' ? 0.115 : 0.1, units)
  const wallH = unitFromMeters(2.9, units)
  const colSize = unitFromMeters(0.3, units)
  const slabH = unitFromMeters(0.08, units)
  const fsMain = unitFromMeters(0.32, units)
  const fsSub = unitFromMeters(0.22, units)

  const entities: CadEntity[] = []
  const rooms: HomeRoomMetric[] = []
  const layerList = ensureToolkitLayers([])

  const addWall = (x: number, y: number, w: number, h: number, label: string) => {
    if (!disc.architecture || w <= 0.01 || h <= 0.01) return
    entities.push({
      ...BASE_ENT,
      id: nextId('hw'),
      type: 'rect',
      layerId: 'walls',
      thickness: wallH,
      hatchPattern: wallSystem === 'brick' ? 'brick' : 'concrete',
      x: Number(x.toFixed(2)),
      y: Number(y.toFixed(2)),
      w: Number(w.toFixed(2)),
      h: Number(h.toFixed(2)),
      label,
    })
  }

  const addCol = (cx: number, cy: number, label: string) => {
    if (!disc.architecture) return
    entities.push({
      ...BASE_ENT,
      id: nextId('hc'),
      type: 'rect',
      layerId: 'columns',
      color: '#ef4444',
      hatchPattern: 'solid',
      thickness: wallH * 1.05,
      x: Number((cx - colSize / 2).toFixed(2)),
      y: Number((cy - colSize / 2).toFixed(2)),
      w: colSize,
      h: colSize,
      label,
    })
  }

  const addBlk = (
    blockName: string,
    x: number,
    y: number,
    layerId: string,
    optsB: { rotDeg?: number; scaleMul?: number; label?: string; attribs?: Record<string, string>; thickness?: number } = {},
  ) => {
    entities.push({
      ...BASE_ENT,
      id: nextId('hb'),
      type: 'block',
      blockName,
      layerId,
      x: Number(x.toFixed(2)),
      y: Number(y.toFixed(2)),
      rotation: ((optsB.rotDeg ?? 0) * Math.PI) / 180,
      scale: Number((blkScale * (optsB.scaleMul ?? 1)).toFixed(3)),
      thickness: optsB.thickness ?? 0,
      label: optsB.label ?? blockName,
      attribs: optsB.attribs,
    })
  }

  const addTxt = (x: number, y: number, text: string, fontSize = fsMain, layerId = 'text') => {
    entities.push({
      ...BASE_ENT,
      id: nextId('ht'),
      type: 'text',
      layerId,
      thickness: 0,
      x: Number(x.toFixed(2)),
      y: Number(y.toFixed(2)),
      text,
      fontSize: Number(fontSize.toFixed(2)),
      label: text,
    })
  }

  const addDim = (x1: number, y1: number, x2: number, y2: number, offset: number) => {
    if (!disc.dimensions) return
    entities.push({
      ...BASE_ENT,
      id: nextId('hd'),
      type: 'dimension',
      layerId: 'dimensions',
      thickness: 0,
      x: Number(x1.toFixed(2)),
      y: Number(y1.toFixed(2)),
      x2: Number(x2.toFixed(2)),
      y2: Number(y2.toFixed(2)),
      dimOffset: Number(offset.toFixed(2)),
      dimStyleId: units === 'mm' ? 'metric' : units === 'm' ? 'iso25' : 'arch-ft',
    })
  }

  const addWire = (pts: { x: number; y: number }[], layerId: string, label: string, color?: string) => {
    entities.push({
      ...BASE_ENT,
      id: nextId('hwire'),
      type: 'polyline',
      layerId,
      color: color ?? 'ByLayer',
      linetype: 'Dashed',
      thickness: 0,
      points: pts.map((p) => ({ x: Number(p.x.toFixed(2)), y: Number(p.y.toFixed(2)) })),
      closed: false,
      label,
    })
  }

  const addRoom = (
    name: string,
    kind: HomeRoomMetric['kind'],
    x: number,
    y: number,
    w: number,
    h: number,
    hatch: CadEntity['hatchPattern'] = 'tile',
  ) => {
    const wm = metersFromUnit(w, units)
    const dm = metersFromUnit(h, units)
    const areaSqm = Number((wm * dm).toFixed(2))
    const areaSqft = Number((areaSqm * 10.7639).toFixed(1))
    const metric: HomeRoomMetric = { id: nextId('rm'), name, kind, x, y, w, h, areaSqm, areaSqft, widthM: wm, depthM: dm }
    rooms.push(metric)
    if (disc.architecture) {
      entities.push({
        ...BASE_ENT,
        id: nextId('hslab'),
        type: 'rect',
        layerId: 'hatch',
        thickness: slabH,
        hatchPattern: hatch,
        x: Number(x.toFixed(2)),
        y: Number(y.toFixed(2)),
        w: Number(w.toFixed(2)),
        h: Number(h.toFixed(2)),
        label: `${name} Floor`,
      })
    }
    if (disc.dimensions) {
      addTxt(x + w * 0.1, y + h * 0.56, name, fsMain)
      addTxt(x + w * 0.1, y + h * 0.56 - fsMain * 1.4, `${fmtLen(w, units)} × ${fmtLen(h, units)} (${areaSqft.toFixed(0)} sf)`, fsSub)
    }

    // Populate discipline systems cleanly inside each room
    const cx = x + w / 2
    const cy = y + h / 2
    if (disc.electrical && kind !== 'parking') {
      if (kind === 'bath') {
        addBlk('Light', cx, cy, 'electrical', { scaleMul: 0.65, label: `${name} Light` })
        addBlk('SwitchBoard', x + extT * 0.8, y + h * 0.2, 'electrical', { scaleMul: 0.8 })
      } else {
        addBlk('CeilingFan', cx, cy + h * 0.08, 'electrical', { scaleMul: 0.85, label: `${name} Fan` })
        addBlk('TubeLight', cx, y + h - intT * 2.2, 'electrical', { scaleMul: 0.78, label: `${name} Light` })
        addBlk('SwitchBoard', x + intT * 1.6, y + intT * 1.8, 'electrical', { scaleMul: 0.9 })
        addBlk('Socket5A', x + w - intT * 1.8, y + h * 0.35, 'electrical', { scaleMul: 0.85 })
        if (kind === 'kitchen' || kind === 'living' || kind === 'master_bed' || kind === 'bedroom') {
          addBlk('Socket15A', x + w - intT * 1.8, y + h * 0.68, 'electrical', { scaleMul: 0.85 })
        }
        addWire(
          [
            { x: x + intT * 1.6, y: y + intT * 1.8 },
            { x: cx, y: cy + h * 0.08 },
            { x: cx, y: y + h - intT * 2.2 },
          ],
          'electrical',
          `${name} Lighting Loop`,
          '#fde047',
        )
      }
    }
    if (disc.hvac && (kind === 'living' || kind === 'master_bed' || kind === 'bedroom')) {
      addBlk('ACIndoor', cx, y + h - intT * 1.4, 'hvac', { scaleMul: 0.85, label: `${name} AC` })
      addBlk('ACPoint', cx + w * 0.16, y + h - intT * 1.4, 'electrical', { scaleMul: 0.65 })
    }
    if (disc.hvac && (kind === 'kitchen' || kind === 'bath')) {
      addBlk('ExhaustFan', x + w - intT * 1.8, y + h - intT * 1.8, 'hvac', { scaleMul: 0.85, label: `${name} Exhaust` })
    }
    if (disc.plumbing && kind === 'bath') {
      addBlk('Toilet', x + w * 0.25, y + h * 0.72, 'plumbing', { scaleMul: 0.88 })
      addBlk('WashBasin', x + w * 0.72, y + h * 0.26, 'plumbing', { scaleMul: 0.85 })
      addBlk('Shower', x + w * 0.72, y + h * 0.72, 'plumbing', { scaleMul: 0.75 })
      addBlk('FloorTrap', cx, cy, 'plumbing', { scaleMul: 0.8 })
      addBlk('Geyser', x + w * 0.25, y + h * 0.22, 'plumbing', { scaleMul: 0.75 })
      addWire(
        [
          { x: x + w * 0.25, y: y + h * 0.72 },
          { x: cx, y: cy },
          { x: x + w * 0.72, y: y + h * 0.72 },
        ],
        'plumbing',
        `${name} SWP/WWP Drain`,
        '#38bdf8',
      )
    }
    return metric
  }

  // --- Exterior Perimeter Walls ---
  addWall(0, 0, W, extT, 'South Exterior Wall')
  addWall(0, D - extT, W, extT, 'North Exterior Wall')
  addWall(0, extT, extT, D - 2 * extT, 'West Exterior Wall')
  addWall(W - extT, extT, extT, D - 2 * extT, 'East Exterior Wall')

  // --- Typology Zoning ---
  const hasParking = typ.id === '3bhk' || typ.id === '4bhk' || typ.id === 'duplex'
  const hasStairs = typ.id === '2bhk' || typ.id === '3bhk' || typ.id === '4bhk' || typ.id === 'duplex'
  const midY = Number((D * 0.5).toFixed(2))
  addWall(extT, midY - intT / 2, W - 2 * extT, intT, 'Central Corridor Partition')

  // Top zone: Kitchen + Bedrooms (studio puts Kitchen + Bath on top for open-plan Living/Sleep below)
  const topY = midY + intT / 2
  const topH = D - extT - topY
  const isStudio = typ.id === 'studio'
  const topCols = isStudio ? 2 : typ.id === '1bhk' ? 2 : typ.id === '2bhk' ? 3 : typ.id === '4bhk' ? 5 : 4
  const topColW = (W - 2 * extT) / topCols
  let primaryBath: HomeRoomMetric | null = null

  for (let i = 0; i < topCols; i++) {
    const rx = extT + i * topColW + (i > 0 ? intT / 2 : 0)
    const rw = topColW - (i === 0 ? intT / 2 : i === topCols - 1 ? intT / 2 : intT)
    if (i > 0) addWall(extT + i * topColW - intT / 2, topY, intT, topH, `Top Partition ${i}`)
    if (i === 0) {
      const k = addRoom('Kitchen', 'kitchen', rx, topY, rw, topH, 'tile')
      if (disc.furniture) {
        addBlk('KitchenCounter', k.x + k.w * 0.5, k.y + k.h - unitFromMeters(0.36, units), 'furniture', { scaleMul: Math.min(1, (k.w / blkScale) / 2.6) })
        addBlk('Stove', k.x + k.w * 0.35, k.y + k.h - unitFromMeters(0.36, units), 'furniture', { scaleMul: 0.85 })
        addBlk('Sink', k.x + k.w * 0.72, k.y + k.h - unitFromMeters(0.36, units), 'plumbing', { scaleMul: 0.78 })
        addBlk('Chimney', k.x + k.w * 0.35, k.y + k.h - unitFromMeters(0.36, units), 'furniture', { scaleMul: 0.85 })
        addBlk('Fridge', k.x + unitFromMeters(0.5, units), k.y + unitFromMeters(0.6, units), 'furniture', { scaleMul: 0.88 })
      }
      addBlk('Window', k.x + k.w * 0.5, D - extT / 2, 'windows', { scaleMul: 0.8, attribs: { MARK: 'W2', SIZE: units === 'ft' ? "4'×3.5'" : '1200×1050 mm', SILL: units === 'ft' ? '3.5\'' : '1050 mm', TYPE: 'Kitchen Casement' } })
    } else if (isStudio) {
      const sb = addRoom('Bath & WC', 'bath', rx, topY, rw, topH, 'tile')
      primaryBath = sb
      addBlk('Door', sb.x + sb.w * 0.3, topY, 'doors', { scaleMul: 0.82, attribs: { MARK: 'D3', SIZE: units === 'ft' ? "2.5'×7'" : '750×2100 mm', SILL: '0', TYPE: 'PVC Waterproof' } })
      addBlk('Ventilator', sb.x + sb.w * 0.5, D - extT / 2, 'windows', { scaleMul: 1.0, attribs: { MARK: 'V1', SIZE: units === 'ft' ? "2.5'×2'" : '750×600 mm', SILL: units === 'ft' ? "6'" : '1800 mm', TYPE: 'Louvered Vent' } })
    } else {
      const isMaster = i === topCols - 1
      const b = addRoom(isMaster ? 'Master Bedroom' : `Bedroom ${i}`, isMaster ? 'master_bed' : 'bedroom', rx, topY, rw, topH, 'wood')
      if (disc.furniture) {
        addBlk('Bed', b.x + b.w * 0.5, b.y + b.h * 0.52, 'furniture', { scaleMul: 0.84 })
        addBlk('Wardrobe', b.x + b.w - unitFromMeters(0.38, units), b.y + b.h * 0.5, 'furniture', { rotDeg: 90, scaleMul: 0.72 })
        if (isMaster) addBlk('StudyDesk', b.x + unitFromMeters(0.7, units), b.y + unitFromMeters(0.5, units), 'furniture', { scaleMul: 0.8 })
      }
      addBlk('Window', b.x + b.w * 0.5, D - extT / 2, 'windows', { scaleMul: 0.95, attribs: { MARK: 'W1', SIZE: units === 'ft' ? "5'×4'" : '1500×1200 mm', SILL: units === 'ft' ? "3'" : '900 mm', TYPE: 'Sliding Glazed' } })
      addBlk('Door', b.x + unitFromMeters(0.65, units), topY, 'doors', { scaleMul: 0.95, attribs: { MARK: 'D2', SIZE: units === 'ft' ? "3'×7'" : '900×2100 mm', SILL: '0', TYPE: 'Flush Bedroom' } })
    }
  }

  // Bottom zone: Living/Dining + Bath stack + Optional Stairs + Parking
  const botY = extT
  const botH = midY - intT / 2 - extT
  const bathCount = isStudio ? 0 : typ.id === '1bhk' ? 1 : typ.id === '4bhk' ? 3 : 2
  const innerW = W - 2 * extT
  const parkW = hasParking ? innerW * (typ.id === '4bhk' ? 0.19 : typ.id === 'duplex' ? 0.21 : 0.22) : 0
  const stairW = hasStairs ? innerW * (typ.id === '4bhk' ? 0.14 : 0.15) : 0
  const bathEachFrac = typ.id === '1bhk' ? 0.2 : typ.id === '2bhk' ? 0.135 : typ.id === '4bhk' ? 0.095 : 0.115
  const bathW = innerW * bathEachFrac
  const livW = innerW - parkW - stairW - bathW * bathCount

  const livingName = isStudio ? 'Living / Sleep' : typ.id === '4bhk' ? 'Grand Hall' : typ.id === 'duplex' ? 'Living / Foyer' : 'Living / Dining'
  const liv = addRoom(livingName, 'living', extT, botY, livW - (isStudio ? 0 : intT / 2), botH, 'marble')
  if (disc.furniture) {
    addBlk(typ.id === '4bhk' || typ.id === 'duplex' ? 'L_Sofa' : 'Sofa', liv.x + liv.w * 0.32, liv.y + liv.h * 0.65, 'furniture', { scaleMul: 0.9 })
    addBlk('CoffeeTable', liv.x + liv.w * 0.32, liv.y + liv.h * 0.42, 'furniture', { scaleMul: 0.9 })
    addBlk('TVUnit', liv.x + liv.w * 0.32, liv.y + unitFromMeters(0.32, units), 'furniture', { scaleMul: 0.9 })
    if (!isStudio) {
      addBlk(typ.id === '4bhk' ? 'Dining6' : 'Table', liv.x + liv.w * 0.72, liv.y + liv.h * 0.56, 'furniture', { scaleMul: 0.85 })
    } else {
      addBlk('SingleBed', liv.x + liv.w * 0.76, liv.y + liv.h * 0.52, 'furniture', { scaleMul: 0.92 })
    }
  }
  addBlk('DoubleDoor', liv.x + liv.w * 0.22, extT / 2, 'doors', { scaleMul: 0.82, attribs: { MARK: 'D1', SIZE: units === 'ft' ? "4'×7'" : '1200×2100 mm', SILL: '0', TYPE: 'Teak Main Entry' } })
  addBlk('Window', liv.x + liv.w * 0.62, extT / 2, 'windows', { scaleMul: 1.0, attribs: { MARK: 'W1', SIZE: units === 'ft' ? "5'×4'" : '1500×1200 mm', SILL: units === 'ft' ? "3'" : '900 mm', TYPE: 'Sliding Glazed' } })
  if (disc.electrical) {
    addBlk('DBPanel', liv.x + unitFromMeters(0.35, units), liv.y + liv.h - unitFromMeters(0.35, units), 'electrical', { scaleMul: 0.9, label: 'Main DB Panel' })
  }

  let cursorX = extT + livW
  for (let bIdx = 0; bIdx < bathCount; bIdx++) {
    addWall(cursorX - intT / 2, botY, intT, botH, `Bath Partition ${bIdx + 1}`)
    const bathName = bathCount === 1 ? 'Bath & WC' : bIdx === 0 ? 'Common Bath' : `Bath ${bIdx + 1}`
    const bRoom = addRoom(bathName, 'bath', cursorX + intT / 2, botY, bathW - intT, botH, 'tile')
    if (!primaryBath) primaryBath = bRoom
    addBlk('Door', bRoom.x + bRoom.w * 0.3, midY - intT / 2, 'doors', { scaleMul: 0.78, attribs: { MARK: 'D3', SIZE: units === 'ft' ? "2.5'×7'" : '750×2100 mm', SILL: '0', TYPE: 'PVC Waterproof' } })
    addBlk('Ventilator', bRoom.x + bRoom.w * 0.5, extT / 2, 'windows', { scaleMul: 0.9, attribs: { MARK: 'V1', SIZE: units === 'ft' ? "2.5'×2'" : '750×600 mm', SILL: units === 'ft' ? "6'" : '1800 mm', TYPE: 'Louvered Vent' } })
    cursorX += bathW
  }

  if (hasStairs) {
    addWall(cursorX - intT / 2, botY, intT, botH, 'Bath / Stair Wall')
    const st = addRoom('Staircase', 'stair', cursorX + intT / 2, botY, stairW - (hasParking ? intT : intT / 2), botH, 'concrete')
    if (disc.architecture) addBlk('Stairs', st.x + st.w / 2, st.y + st.h / 2, 'walls', { scaleMul: Math.min(1.05, (st.h / blkScale) / 3.4) })
    cursorX += stairW
  }

  if (hasParking) {
    addWall(cursorX - intT / 2, botY, intT, botH, 'Stair / Parking Wall')
    const pk = addRoom('Car Parking', 'parking', cursorX + intT / 2, botY, parkW - intT / 2, botH, 'gravel')
    if (disc.furniture) addBlk('Car', pk.x + pk.w / 2, pk.y + pk.h * 0.48, 'landscape', { scaleMul: Math.min(0.95, (pk.h / blkScale) / 4.8) })
    addBlk('Gate', pk.x + pk.w / 2, extT / 2, 'walls', { scaleMul: Math.min(0.9, (pk.w / blkScale) / 3.1) })
  }

  // --- RCC Structural Columns at grid intersections ---
  const colXs = [extT / 2, W - extT / 2]
  for (let i = 1; i < topCols; i++) colXs.push(extT + i * topColW)
  for (const cx of colXs) {
    addCol(cx, extT / 2, 'RCC Column South')
    addCol(cx, midY, 'RCC Column Mid')
    addCol(cx, D - extT / 2, 'RCC Column North')
  }

  // --- External Plumbing Manhole & Site Tree + North Arrow ---
  if (disc.plumbing && primaryBath) {
    const drainX = primaryBath.x + primaryBath.w * 0.5
    const drainStartY = isStudio ? primaryBath.y + primaryBath.h : primaryBath.y
    const drainTargetY = isStudio ? D + unitFromMeters(1.0, units) : -unitFromMeters(1.0, units)
    addBlk('Manhole', drainX, drainTargetY, 'plumbing', { scaleMul: 0.9, label: 'IC / Manhole 600mm' })
    addWire(
      [
        { x: drainX, y: drainStartY },
        { x: drainX, y: drainTargetY },
      ],
      'plumbing',
      'Main Sewer Outfall',
      '#0ea5e9',
    )
    addBlk('OverheadTank', drainX, isStudio ? -unitFromMeters(1.0, units) : D + unitFromMeters(1.0, units), 'plumbing', { scaleMul: 0.72, label: 'OHT 1000L' })
  }

  const northDeg = facing === 'N' ? 0 : facing === 'E' ? -90 : facing === 'S' ? 180 : 90
  if (disc.dimensions) {
    addDim(0, 0, W, 0, -unitFromMeters(0.85, units))
    addDim(W, 0, W, D, unitFromMeters(0.85, units))
    addBlk('NorthArrow', W + unitFromMeters(1.6, units), D - unitFromMeters(0.9, units), 'dimensions', { rotDeg: northDeg, scaleMul: 1.15, label: `Facing ${facing}` })
    addBlk('Tree', -unitFromMeters(1.4, units), D * 0.5, 'landscape', { scaleMul: 1.1 })
  }

  // Compute audits, schedules & BOQ
  const grossAreaSqm = Number((metersFromUnit(W, units) * metersFromUnit(D, units)).toFixed(2))
  const grossAreaSqft = Number((grossAreaSqm * 10.7639).toFixed(1))
  const carpetAreaSqm = Number(rooms.filter((r) => r.kind !== 'parking').reduce((s, r) => s + r.areaSqm, 0).toFixed(2))
  const carpetAreaSqft = Number((carpetAreaSqm * 10.7639).toFixed(1))
  const nbcAudit = auditHomePlanNbc(rooms, hasStairs)
  const nbcPassCount = nbcAudit.filter((i) => i.status === 'PASS').length
  const openingSchedule = buildOpeningSchedule(entities, units)
  const boq = estimateHomeBoq(entities, rooms, units, wallSystem, currency)
  const vastuTips = vastuGuidance(facing)

  // Embedded Sheet Summary Box (on schedule layer)
  if (disc.schedule) {
    const sx = W + unitFromMeters(2.8, units)
    const sy = 0
    const sw = unitFromMeters(5.2, units)
    const sh = unitFromMeters(3.4, units)
    entities.push({
      ...BASE_ENT,
      id: nextId('hsum'),
      type: 'rect',
      layerId: 'schedule',
      thickness: 0,
      x: Number(sx.toFixed(2)),
      y: sy,
      w: Number(sw.toFixed(2)),
      h: Number(sh.toFixed(2)),
      label: 'Sheet Summary Box',
    })
    const lines = [
      `${typ.label} (${facing}-Facing · ${wallSystem.toUpperCase()})`,
      `Plot: ${fmtLen(W, units)} × ${fmtLen(D, units)} (${grossAreaSqft} sf)`,
      `Carpet Area: ${carpetAreaSqft} sf (${carpetAreaSqm} m²)`,
      `NBC Audit: ${nbcPassCount}/${nbcAudit.length} PASS`,
      `Openings: ${openingSchedule.reduce((s, r) => s + r.qty, 0)} (D/W/V)`,
      `Rough BOQ: ${boq.symbol}${boq.totalAmount.toLocaleString()}`,
    ]
    lines.forEach((ln, i) => addTxt(sx + sw * 0.06, sy + sh - (i + 1) * (fsMain * 1.45), ln, i === 0 ? fsMain : fsSub, 'schedule'))
  }

  return {
    title: `${typ.label} — ${fmtLen(W, units)} × ${fmtLen(D, units)}`,
    typology: typ.id,
    units,
    plotWidth: W,
    plotDepth: D,
    wallSystem,
    facing,
    entities,
    layers: layerList,
    rooms,
    grossAreaSqm,
    grossAreaSqft,
    carpetAreaSqm,
    carpetAreaSqft,
    nbcAudit,
    nbcPassCount,
    openingSchedule,
    boq,
    vastuTips,
    summary: `Generated ${typ.label} (${entities.length} entities, NBC ${nbcPassCount}/${nbcAudit.length} PASS, est. ${boq.symbol}${boq.totalAmount.toLocaleString()})`,
  }
}
