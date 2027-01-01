// Full AutoCAD DXF R2000 (AC1015) exporter/importer with bulge arcs, BLOCK/INSERT/ATTRIB, HATCH, ELLIPSE, SPLINE, DIMENSION
// Bulge formulas ported from mozman/ezdxf math/bulge.py

import { blockArcPath, getBlockDef, type BlockDef } from './blocks'
import { resolvePen } from './ctb'
import { buildRevCloudPath, computeAngleDeg, drawingBBox, formatFeetInches, nextId, resolveColor } from './geometry'
import { buildHatchSvgPath, computeCompositeMoments } from './hatchEngine'
import { renderEffectiveFontSize } from './paperSpace'
import { getPatPattern } from './patParser'
import type { CadDocument, CadEntity, CadLayer, CustomBlockRecord, CustomBlockShape, PlotStyleTable, Vec2 } from './types'

const BULGE_TOL = 1e-12
const DXF_LINEWEIGHTS = new Set([5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53, 60, 70, 80, 90, 100, 106, 120, 140, 158, 200, 211])

export function arcToBulge(center: Vec2, startAngle: number, endAngle: number, radius: number): { start: Vec2; end: Vec2; bulge: number } {
  const tau = Math.PI * 2
  const sweep = ((endAngle - startAngle) % tau + tau) % tau
  return {
    start: { x: center.x + Math.cos(startAngle) * radius, y: center.y + Math.sin(startAngle) * radius },
    end: { x: center.x + Math.cos(endAngle) * radius, y: center.y + Math.sin(endAngle) * radius },
    bulge: Math.tan(sweep / 4),
  }
}

export function bulgeSignedRadius(start: Vec2, end: Vec2, bulge: number): number {
  if (Math.abs(bulge) < BULGE_TOL) throw new Error('bulge value must not be 0')
  return (Math.hypot(end.x - start.x, end.y - start.y) * (1 + bulge * bulge)) / (4 * bulge)
}

export function bulgeRadius(start: Vec2, end: Vec2, bulge: number): number {
  return Math.abs(bulgeSignedRadius(start, end, bulge))
}

export function bulgeCenter(start: Vec2, end: Vec2, bulge: number): Vec2 {
  const ang = Math.atan2(end.y - start.y, end.x - start.x) + (Math.PI / 2 - Math.atan(bulge) * 2)
  const sr = bulgeSignedRadius(start, end, bulge)
  return { x: start.x + Math.cos(ang) * sr, y: start.y + Math.sin(ang) * sr }
}

export function bulgeToArc(start: Vec2, end: Vec2, bulge: number): { center: Vec2; startAngle: number; endAngle: number; radius: number } {
  const center = bulgeCenter(start, end, bulge)
  const radius = Math.abs(bulgeSignedRadius(start, end, bulge))
  if (bulge < 0) {
    return {
      center,
      startAngle: Math.atan2(end.y - center.y, end.x - center.x),
      endAngle: Math.atan2(start.y - center.y, start.x - center.x),
      radius,
    }
  }
  return {
    center,
    startAngle: Math.atan2(start.y - center.y, start.x - center.x),
    endAngle: Math.atan2(end.y - center.y, end.x - center.x),
    radius,
  }
}

export function bulge3Points(start: Vec2, end: Vec2, mid: Vec2): number {
  const a1 = Math.atan2(start.y - mid.y, start.x - mid.x)
  const a2 = Math.atan2(end.y - mid.y, end.x - mid.x)
  const a = (Math.PI - a1 + a2) / 2
  if (Math.abs(Math.cos(a)) < BULGE_TOL) return 0
  return Math.tan(a)
}

// Convert a rounded rectangle into an 8-vertex bulged LWPOLYLINE (exact tan(PI/8) quarter-arcs)
function roundedRectVertices(x: number, y: number, w: number, h: number, rRaw: number): { pts: Vec2[]; bulges: number[] } {
  const r = Math.max(0, Math.min(rRaw, Math.abs(w) * 0.45, Math.abs(h) * 0.45))
  const qBulge = Math.tan(Math.PI / 8)
  const rx = Math.min(x, x + w)
  const ry = Math.min(y, y + h)
  const rw = Math.abs(w)
  const rh = Math.abs(h)
  if (r < 1e-4) {
    return {
      pts: [{ x: rx, y: ry }, { x: rx + rw, y: ry }, { x: rx + rw, y: ry + rh }, { x: rx, y: ry + rh }],
      bulges: [0, 0, 0, 0],
    }
  }
  return {
    pts: [
      { x: rx + r, y: ry },
      { x: rx + rw - r, y: ry },
      { x: rx + rw, y: ry + r },
      { x: rx + rw, y: ry + rh - r },
      { x: rx + rw - r, y: ry + rh },
      { x: rx + r, y: ry + rh },
      { x: rx, y: ry + rh - r },
      { x: rx, y: ry + r },
    ],
    bulges: [0, qBulge, 0, qBulge, 0, qBulge, 0, qBulge],
  }
}

const HEX_TO_ACI: Record<string, number> = {
  '#f87171': 1, '#ef4444': 1, '#fde047': 2, '#fbbf24': 2,
  '#4ade80': 3, '#34d399': 3, '#38bdf8': 4, '#60a5fa': 5,
  '#818cf8': 5, '#e879f9': 6, '#f1f5f9': 7, '#f8fafc': 7,
  '#e2e8f0': 7, '#94a3b8': 8,
}

function aciForHex(hex: string): number {
  return HEX_TO_ACI[hex.toLowerCase()] ?? 7
}

function lineEnt(layer: string, x1: number, y1: number, x2: number, y2: number): string[] {
  return [
    '0', 'LINE', '8', layer,
    '10', x1.toFixed(4), '20', y1.toFixed(4), '30', '0',
    '11', x2.toFixed(4), '21', y2.toFixed(4), '31', '0',
  ]
}

function withEntityStyle(fields: string[], entity: CadEntity): string[] {
  const layerPair = fields.findIndex((value, index) => index % 2 === 0 && value === '8')
  if (layerPair < 0) return fields
  const style: string[] = []
  const linetype = exportedLinetype(entity.linetype)
  if (linetype) style.push('6', linetype)
  if (Number.isFinite(entity.lineweight) && entity.lineweight > 0 && entity.lineweight <= 2.11) {
    const hundredthsMm = Math.round(entity.lineweight * 100)
    if (DXF_LINEWEIGHTS.has(hundredthsMm)) style.push('370', String(hundredthsMm))
  }
  fields.splice(layerPair + 2, 0, ...style)
  return fields
}

function exportedLinetype(value: unknown): string | null {
  if (typeof value !== 'string') return null
  const normalized = value.trim().toLowerCase()
  if (normalized === 'bylayer') return null
  if (normalized === 'continuous') return 'CONTINUOUS'
  if (normalized === 'dashed') return 'DASHED'
  if (normalized === 'center') return 'CENTER'
  if (normalized === 'hidden') return 'HIDDEN'
  return null
}

function importedLinetype(value: string): CadEntity['linetype'] {
  const normalized = value.trim().toLowerCase()
  if (normalized === 'continuous') return 'Continuous'
  if (normalized === 'dashed') return 'Dashed'
  if (normalized === 'center') return 'Center'
  if (normalized === 'hidden') return 'Hidden'
  return 'ByLayer'
}

function importedLineweight(value: string | undefined): number {
  if (value === undefined) return 0
  const hundredthsMm = Number(value)
  return Number.isInteger(hundredthsMm) && DXF_LINEWEIGHTS.has(hundredthsMm)
    ? hundredthsMm / 100
    : 0
}

function emitLwPolyline(layer: string, pts: Vec2[], closed: boolean, bulges?: number[]): string[] {
  const out: string[] = [
    '0', 'LWPOLYLINE', '100', 'AcDbEntity', '8', layer,
    '100', 'AcDbPolyline', '90', String(pts.length), '70', closed ? '1' : '0',
  ]
  for (let i = 0; i < pts.length; i++) {
    out.push('10', pts[i].x.toFixed(4), '20', pts[i].y.toFixed(4))
    const b = bulges?.[i] ?? 0
    if (Math.abs(b) > BULGE_TOL) out.push('42', b.toFixed(6))
  }
  return out
}

function emitBlockGeometry(def: BlockDef, layer = '0'): string[] {
  const out: string[] = []
  for (const s of def.shapes) {
    if (s.kind === 'line') {
      out.push(...lineEnt(layer, s.x1, s.y1, s.x2, s.y2))
    } else if (s.kind === 'circle') {
      out.push('0', 'CIRCLE', '8', layer, '10', s.cx.toFixed(4), '20', s.cy.toFixed(4), '30', '0', '40', s.r.toFixed(4))
    } else if (s.kind === 'arc') {
      out.push('0', 'ARC', '8', layer, '10', s.cx.toFixed(4), '20', s.cy.toFixed(4), '30', '0', '40', s.r.toFixed(4), '50', s.startDeg.toFixed(2), '51', s.endDeg.toFixed(2))
    } else if (s.kind === 'rect') {
      out.push(...emitLwPolyline(layer, [
        { x: s.x, y: s.y }, { x: s.x + s.w, y: s.y },
        { x: s.x + s.w, y: s.y + s.h }, { x: s.x, y: s.y + s.h },
      ], true))
    }
  }
  return out
}

function emitHatchEntity(ln: string, outer: Vec2[], holes: Vec2[][], patternName: string, angleDeg: number, scale: number, bulges?: number[]): string[] {
  const pName = patternName.toUpperCase()
  const isSolid = pName === 'SOLID' || pName === 'GRADIENT'
  const loops = [outer, ...holes]
  const out: string[] = [
    '0', 'HATCH', '100', 'AcDbEntity', '8', ln, '100', 'AcDbHatch',
    '10', '0', '20', '0', '30', '0',
    '210', '0', '220', '0', '230', '1',
    '2', isSolid ? 'SOLID' : pName,
    '70', isSolid ? '1' : '0',
    '71', '0',
    '91', String(loops.length),
  ]
  for (let li = 0; li < loops.length; li++) {
    const lp = loops[li]
    const hasBulge = li === 0 && bulges && bulges.some((b) => Math.abs(b) > BULGE_TOL)
    out.push('92', li === 0 ? '3' : '2', '72', hasBulge ? '1' : '0', '73', '1', '93', String(lp.length))
    for (let vi = 0; vi < lp.length; vi++) {
      out.push('10', lp[vi].x.toFixed(4), '20', lp[vi].y.toFixed(4))
      if (hasBulge) out.push('42', (bulges?.[vi] ?? 0).toFixed(6))
    }
    out.push('97', '0')
  }
  out.push('75', '0', '76', isSolid ? '0' : '1')
  if (!isSolid) {
    out.push('52', angleDeg.toFixed(2), '41', scale.toFixed(4), '77', '0')
    const pat = getPatPattern(pName)
    if (pat && pat.lines.length) {
      out.push('78', String(pat.lines.length))
      for (const pl of pat.lines) {
        out.push(
          '53', ((pl.angleDeg + angleDeg) % 360).toFixed(3),
          '43', (pl.origin[0] * scale).toFixed(4),
          '44', (pl.origin[1] * scale).toFixed(4),
          '45', (pl.offset[0] * scale).toFixed(4),
          '46', (pl.offset[1] * scale).toFixed(4),
          '79', String(pl.dashes.length),
        )
        for (const d of pl.dashes) out.push('49', (d * scale).toFixed(4))
      }
    }
  }
  out.push('98', '0') // No seed points.
  return out
}

export function exportDocToDxf(doc: CadDocument): string {
  const customMap = doc.customBlocks
  const usedBlockNames = new Set<string>()
  const dimEntities: { e: CadEntity; blockName: string; layerName: string }[] = []
  const layerName = (id: string) => doc.layers.find((l) => l.id === id)?.name ?? '0'

  for (const e of doc.entities) {
    if (e.type === 'block' && e.blockName) usedBlockNames.add(e.blockName)
    if (e.type === 'dimension') {
      dimEntities.push({ e, blockName: `*D${dimEntities.length + 1}`, layerName: layerName(e.layerId) })
    }
  }

  const out: string[] = [
    '0', 'SECTION', '2', 'HEADER',
    '9', '$ACADVER', '1', 'AC1015',
    '9', '$INSUNITS', '70', doc.units === 'mm' ? '4' : doc.units === 'ft' ? '2' : '6',
    '9', '$MEASUREMENT', '70', doc.units === 'ft' ? '0' : '1',
    '0', 'ENDSEC',
    '0', 'SECTION', '2', 'TABLES',
    '0', 'TABLE', '2', 'LAYER', '5', '2', '100', 'AcDbSymbolTable', '70', String(doc.layers.length),
  ]

  for (const l of doc.layers) {
    out.push('0', 'LAYER', '2', l.name, '70', l.frozen ? '1' : '0', '62', String(l.visible ? aciForHex(l.color) : -aciForHex(l.color)), '6', l.linetype.toUpperCase())
  }
  out.push('0', 'ENDTAB', '0', 'ENDSEC')

  // Real BLOCKS section (built-ins + Blockify custom blocks + anonymous *D# dimension geometry)
  out.push('0', 'SECTION', '2', 'BLOCKS')
  for (const bn of usedBlockNames) {
    const def = getBlockDef(bn, customMap)
    out.push('0', 'BLOCK', '8', '0', '2', bn, '70', '0', '10', '0', '20', '0', '30', '0', '3', bn, '1', '')
    if (def) out.push(...emitBlockGeometry(def, '0'))
    out.push('0', 'ENDBLK', '8', '0')
  }
  for (const dm of dimEntities) {
    const x1 = dm.e.x ?? 0, y1 = dm.e.y ?? 0, x2 = dm.e.x2 ?? x1, y2 = dm.e.y2 ?? y1
    const len = Math.hypot(x2 - x1, y2 - y1) || 1
    const off = dm.e.dimOffset ?? 1.6
    const nx = -(y2 - y1) / len, ny = (x2 - x1) / len
    const ax1 = x1 + nx * off, ay1 = y1 + ny * off, ax2 = x2 + nx * off, ay2 = y2 + ny * off
    const label = dm.e.text || (doc.units === 'ft' ? formatFeetInches(len) : `${len.toFixed(2)} ${doc.units}`)
    out.push('0', 'BLOCK', '8', '0', '2', dm.blockName, '70', '1', '10', '0', '20', '0', '30', '0', '3', dm.blockName, '1', '')
    out.push(...lineEnt(dm.layerName, x1, y1, ax1, ay1))
    out.push(...lineEnt(dm.layerName, x2, y2, ax2, ay2))
    out.push(...lineEnt(dm.layerName, ax1, ay1, ax2, ay2))
    out.push('0', 'TEXT', '8', dm.layerName, '10', ((ax1 + ax2) / 2).toFixed(4), '20', ((ay1 + ay2) / 2 + 0.25).toFixed(4), '30', '0', '40', '0.45', '1', label)
    out.push('0', 'ENDBLK', '8', '0')
  }
  out.push('0', 'ENDSEC', '0', 'SECTION', '2', 'ENTITIES')

  let dimIdx = 0
  for (const e of doc.entities) {
    const ln = layerName(e.layerId)
    if (e.type === 'line') {
      out.push(...withEntityStyle(lineEnt(ln, e.x ?? 0, e.y ?? 0, e.x2 ?? 0, e.y2 ?? 0), e))
    } else if (e.type === 'rect') {
      const rr = roundedRectVertices(e.x ?? 0, e.y ?? 0, e.w ?? 0, e.h ?? 0, e.cornerRadius ?? 0)
      out.push(...withEntityStyle(emitLwPolyline(ln, rr.pts, true, rr.bulges), e))
      if (e.hatchPattern) {
        out.push(...withEntityStyle(emitHatchEntity(layerName('hatch'), rr.pts, [], e.hatchPattern, e.hatchAngle ?? 0, e.hatchScale ?? 1, rr.bulges), e))
      }
    } else if (e.type === 'hatch' && e.points?.length) {
      out.push(...withEntityStyle(emitHatchEntity(ln, e.points, e.holes ?? [], e.hatchPattern ?? 'ansi31', e.hatchAngle ?? 0, e.hatchScale ?? 1, e.bulges), e))
    } else if ((e.type === 'polyline' || e.type === 'polygon') && e.points?.length) {
      out.push(...withEntityStyle(emitLwPolyline(ln, e.points, Boolean(e.closed || e.type === 'polygon'), e.bulges), e))
      if (e.closed && e.hatchPattern) {
        out.push(...withEntityStyle(emitHatchEntity(layerName('hatch'), e.points, [], e.hatchPattern, e.hatchAngle ?? 0, e.hatchScale ?? 1, e.bulges), e))
      }
    } else if (e.type === 'spline' && e.points?.length) {
      out.push(...withEntityStyle(['0', 'SPLINE', '8', ln, '70', e.closed ? '1' : '8', '71', '3', '74', String(e.points.length)], e))
      for (const p of e.points) out.push('11', p.x.toFixed(4), '21', p.y.toFixed(4), '31', '0')
    } else if (e.type === 'circle') {
      out.push(...withEntityStyle(['0', 'CIRCLE', '8', ln, '10', (e.x ?? 0).toFixed(4), '20', (e.y ?? 0).toFixed(4), '30', '0', '40', (e.r ?? 0.5).toFixed(4)], e))
    } else if (e.type === 'ellipse') {
      const rx = Math.max(0.05, e.rx ?? 1)
      const ry = Math.max(0.05, e.ry ?? 0.5)
      const majorX = rx >= ry ? rx : 0
      const majorY = rx >= ry ? 0 : ry
      const ratio = rx >= ry ? ry / rx : rx / ry
      out.push(...withEntityStyle([
        '0', 'ELLIPSE', '8', ln,
        '10', (e.x ?? 0).toFixed(4), '20', (e.y ?? 0).toFixed(4), '30', '0',
        '11', majorX.toFixed(4), '21', majorY.toFixed(4), '31', '0',
        '40', Math.min(1, Math.max(0.01, ratio)).toFixed(6),
        '41', '0', '42', (Math.PI * 2).toFixed(6),
      ], e))
    } else if (e.type === 'arc') {
      const sDeg = ((e.startAngle ?? 0) * 180) / Math.PI
      const eDeg = ((e.endAngle ?? Math.PI / 2) * 180) / Math.PI
      out.push(...withEntityStyle(['0', 'ARC', '8', ln, '10', (e.x ?? 0).toFixed(4), '20', (e.y ?? 0).toFixed(4), '30', '0', '40', (e.r ?? 1).toFixed(4), '50', sDeg.toFixed(2), '51', eDeg.toFixed(2)], e))
    } else if (e.type === 'text') {
      out.push(...withEntityStyle(['0', 'TEXT', '8', ln, '10', (e.x ?? 0).toFixed(4), '20', (e.y ?? 0).toFixed(4), '30', '0', '40', (e.fontSize ?? 0.35).toFixed(3), '1', e.text ?? ''], e))
    } else if (e.type === 'point') {
      out.push(...withEntityStyle(['0', 'POINT', '8', ln, '10', (e.x ?? 0).toFixed(4), '20', (e.y ?? 0).toFixed(4), '30', '0'], e))
    } else if (e.type === 'dimension') {
      const dm = dimEntities[dimIdx++]
      const x1 = e.x ?? 0, y1 = e.y ?? 0, x2 = e.x2 ?? 0, y2 = e.y2 ?? 0
      const len = Math.hypot(x2 - x1, y2 - y1) || 1
      const off = e.dimOffset ?? 1.6
      const nx = -(y2 - y1) / len, ny = (x2 - x1) / len
      const label = e.text || (doc.units === 'ft' ? formatFeetInches(len) : `${len.toFixed(2)} ${doc.units}`)
      out.push(...withEntityStyle([
        '0', 'DIMENSION', '8', ln, '2', dm.blockName, '3', e.dimStyleId ?? 'Standard',
        '10', (x2 + nx * off).toFixed(4), '20', (y2 + ny * off).toFixed(4), '30', '0',
        '13', x1.toFixed(4), '23', y1.toFixed(4), '33', '0',
        '14', x2.toFixed(4), '24', y2.toFixed(4), '34', '0',
        '70', '33', '1', label,
      ], e))
    } else if (e.type === 'block') {
      const sc = e.scale ?? 1
      const deg = ((e.rotation ?? 0) * 180) / Math.PI
      const attrEntries = e.attribs ? Object.entries(e.attribs) : []
      out.push(...withEntityStyle([
        '0', 'INSERT', '8', ln, '2', e.blockName ?? 'BLOCK',
        ...(attrEntries.length ? ['66', '1'] : []),
        '10', (e.x ?? 0).toFixed(4), '20', (e.y ?? 0).toFixed(4), '30', '0',
        '41', sc.toFixed(4), '42', (e.mirrored ? -sc : sc).toFixed(4), '43', sc.toFixed(4),
        '50', deg.toFixed(2),
      ], e))
      for (const [tag, val] of attrEntries) {
        out.push('0', 'ATTRIB', '8', ln, '10', (e.x ?? 0).toFixed(4), '20', (e.y ?? 0).toFixed(4), '30', '0', '40', '0.35', '1', val, '2', tag, '70', '0')
      }
      if (attrEntries.length) out.push('0', 'SEQEND', '8', ln)
    } else if (e.type === 'leader') {
      out.push(...withEntityStyle(lineEnt(ln, e.x ?? 0, e.y ?? 0, e.x2 ?? 0, e.y2 ?? 0), e))
      if (e.text) out.push(...withEntityStyle(['0', 'TEXT', '8', ln, '10', (e.x2 ?? 0).toFixed(4), '20', (e.y2 ?? 0).toFixed(4), '30', '0', '40', (e.fontSize ?? 0.5).toFixed(3), '1', e.text], e))
    }
  }

  out.push('0', 'ENDSEC', '0', 'EOF')
  return out.join('\n') + '\n'
}

function escXml(s: string): string {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;')
}

function safeColor(c: string | undefined, fallback = '#111827'): string {
  if (!c) return fallback
  const t = c.trim()
  return /^(#[0-9a-fA-F]{3,8}|[a-zA-Z]{3,20})$/.test(t) ? t : fallback
}

function safeNum(n: number | undefined, fallback = 0): number {
  return typeof n === 'number' && Number.isFinite(n) ? n : fallback
}

export interface SvgExportOptions {
  plotTable?: PlotStyleTable
  frozenLayerIds?: string[]
  viewBox?: { minX: number; minY: number; w: number; h: number }
  vpScaleDenom?: number
  transparentBg?: boolean
}

export function exportDocToSvg(doc: CadDocument, monochrome = false, opts: SvgExportOptions = {}): string {
  const customMap = doc.customBlocks
  const plotTable = opts.plotTable
  const frozenSet = new Set(opts.frozenLayerIds ?? [])
  const penFor = (el: CadEntity): { stroke: string; swScale: number; opacity: number } => {
    if (plotTable) {
      const p = resolvePen(el, doc.layers, plotTable)
      return { stroke: safeColor(p.stroke, '#111827'), swScale: Math.max(0.45, Math.min(3.0, p.lineweightMm / 0.25)), opacity: p.opacity }
    }
    return { stroke: monochrome ? '#111827' : safeColor(resolveColor(el, doc.layers), '#cbd5e1'), swScale: el.layerId === 'walls' ? 1.45 : 1, opacity: 1 }
  }
  const stroke = (el: CadEntity) => penFor(el).stroke
  const visible = new Set(doc.layers.filter((l) => l.visible && !l.frozen && !frozenSet.has(l.id)).map((l) => l.id))
  const ents = doc.entities.filter((e) => visible.has(e.layerId))
  const bbox = drawingBBox(ents)
  const rawW = opts.viewBox ? opts.viewBox.w : Math.max(8, bbox.maxX - bbox.minX)
  const rawH = opts.viewBox ? opts.viewBox.h : Math.max(6, bbox.maxY - bbox.minY)
  const pad = opts.viewBox ? 0 : Math.max(2, Math.max(rawW, rawH) * 0.14)
  const minX = opts.viewBox ? opts.viewBox.minX : bbox.minX - pad
  const minY = opts.viewBox ? opts.viewBox.minY : bbox.minY - pad
  const maxX = opts.viewBox ? opts.viewBox.minX + opts.viewBox.w : bbox.maxX + pad
  const maxY = opts.viewBox ? opts.viewBox.minY + opts.viewBox.h : bbox.maxY + pad
  const maxSpan = Math.max(rawW, rawH)
  const sw = Math.max(0.03, maxSpan * 0.0028)
  const swHeavy = sw * 1.45
  const swFor = (el: CadEntity) => sw * penFor(el).swScale
  const opFor = (el: CadEntity) => penFor(el).opacity

  const defs: string[] = []
  let patIdx = 0

  const hatchFor = (e: CadEntity, c: string): { fill: string; fillOpacity: string } => {
    let fill = 'none'
    let fillOpacity = '0'
    if (e.hatchPattern) {
      const hc = monochrome ? '#374151' : safeColor(e.hatchColor, c)
      const hc2 = monochrome ? '#9ca3af' : safeColor(e.hatchColor2, '#1e3a8a')
      const ang = safeNum(e.hatchAngle, e.hatchPattern === 'brick' || e.hatchPattern === 'concrete' || e.hatchPattern === 'angle' ? 0 : 45)
      const sc = Math.max(0.35, Math.min(4, safeNum(e.hatchScale, 1)))
      if (e.hatchPattern === 'solid') {
        fill = monochrome ? '#d1d5db' : hc
        fillOpacity = '0.68'
      } else if (e.hatchPattern === 'gradient') {
        const id = `plt-grad-${++patIdx}`
        defs.push(`<linearGradient id="${id}" x1="0%" y1="0%" x2="100%" y2="100%"><stop offset="0%" stop-color="${hc}" stop-opacity="0.65"/><stop offset="100%" stop-color="${hc2}" stop-opacity="0.72"/></linearGradient>`)
        fill = `url(#${id})`
        fillOpacity = '1'
      } else {
        const id = `plt-pat-${++patIdx}`
        const step = (e.hatchPattern === 'concrete' ? 1.2 : 0.9) * sc
        const bg = monochrome ? '#f3f4f6' : e.hatchPattern === 'brick' ? '#5c2824' : e.hatchPattern === 'concrete' ? '#334155' : '#1e293b'
        const bgOp = monochrome ? '0.45' : '0.32'
        const strokeW = Math.max(0.035, 0.055 * sc)
        let inner = `<rect width="${step}" height="${step}" fill="${bg}" fill-opacity="${bgOp}"/>`
        if (e.hatchPattern === 'brick') {
          inner += `<path d="M0 0h${step}M0 ${step / 2}h${step}M${step / 2} 0v${step / 2}M0 ${step / 2}v${step / 2}" stroke="${hc}" stroke-width="${strokeW}" opacity="0.85"/>`
        } else if (e.hatchPattern === 'concrete') {
          inner += `<circle cx="${step * 0.22}" cy="${step * 0.3}" r="${0.06 * sc}" fill="${hc}"/><circle cx="${step * 0.75}" cy="${step * 0.65}" r="${0.05 * sc}" fill="${hc}"/><polygon points="${step * 0.4},${step * 0.72} ${step * 0.6},${step * 0.9} ${step * 0.32},${step * 0.95}" fill="${hc}" opacity="0.8"/>`
        } else if (e.hatchPattern === 'angle') {
          inner += `<path d="M0 0h${step}M0 0v${step}" stroke="${hc}" stroke-width="${strokeW}" opacity="0.85"/>`
        } else if (e.hatchPattern === 'ansi32') {
          inner += `<path d="M0 0v${step}M${step * 0.28} 0v${step}" stroke="${hc}" stroke-width="${strokeW}" opacity="0.85"/>`
        } else if (e.hatchPattern === 'ansi33') {
          inner += `<line x1="0" y1="0" x2="0" y2="${step}" stroke="${hc}" stroke-width="${strokeW}" stroke-dasharray="${step * 0.28} ${step * 0.16}" opacity="0.85"/>`
        } else if (e.hatchPattern === 'ansi34') {
          inner += `<path d="M0 0v${step}M${step * 0.22} 0v${step}M${step * 0.44} 0v${step}" stroke="${hc}" stroke-width="${strokeW * 0.85}" opacity="0.85"/>`
        } else {
          inner += `<line x1="0" y1="0" x2="0" y2="${step}" stroke="${hc}" stroke-width="${e.hatchPattern === 'steel' ? strokeW * 1.4 : strokeW}" opacity="0.85"/>`
        }
        defs.push(`<pattern id="${id}" width="${step}" height="${step}" patternUnits="userSpaceOnUse" patternTransform="rotate(${ang})">${inner}</pattern>`)
        fill = `url(#${id})`
        fillOpacity = '1'
      }
    }
    return { fill, fillOpacity }
  }

  const body = ents
    .map((e) => {
      const c = stroke(e)
      const ew = swFor(e)
      const eo = opFor(e)
      if (e.type === 'line') return `<line x1="${safeNum(e.x)}" y1="${-safeNum(e.y)}" x2="${safeNum(e.x2)}" y2="${-safeNum(e.y2)}" stroke="${c}" stroke-width="${ew}" stroke-opacity="${eo}"/>`
      if (e.type === 'hatch' && e.points?.length) {
        const flip = (pts: Vec2[]) => pts.map((p) => ({ x: safeNum(p.x), y: -safeNum(p.y) }))
        const d = buildHatchSvgPath(flip(e.points), (e.holes ?? []).map(flip))
        const hc = monochrome ? '#374151' : safeColor(e.hatchColor, c)
        const linesSvg = (e.hatchLines ?? [])
          .map((seg) => `<line x1="${seg.x1}" y1="${-seg.y1}" x2="${seg.x2}" y2="${-seg.y2}" stroke="${hc}" stroke-width="${sw * 0.65}" opacity="0.8"/>`)
          .join('')
        const fill = e.hatchPattern === 'solid' ? (monochrome ? '#d1d5db' : hc) : 'none'
        const fillOp = e.hatchPattern === 'solid' ? '0.62' : '0'
        return `<g><path d="${d}" fill="${fill}" fill-opacity="${fillOp}" fill-rule="evenodd" stroke="${hc}" stroke-width="${sw * 0.55}" stroke-dasharray="0.15 0.12"/>${linesSvg}</g>`
      }
      if (e.type === 'rect') {
        const x = safeNum(e.x), y = safeNum(e.y), w = safeNum(e.w), h = safeNum(e.h)
        const { fill, fillOpacity } = hatchFor(e, c)
        return `<rect x="${x}" y="${-(y + h)}" width="${w}" height="${h}" rx="${safeNum(e.cornerRadius)}" ry="${safeNum(e.cornerRadius)}" fill="${fill}" fill-opacity="${fillOpacity}" stroke="${c}" stroke-opacity="${eo}" stroke-width="${plotTable ? ew : e.layerId === 'walls' ? swHeavy : ew}"/>`
      }
      if (e.type === 'revcloud') {
        const d = buildRevCloudPath(safeNum(e.x), -(safeNum(e.y) + safeNum(e.h, 2)), safeNum(e.w, 2), safeNum(e.h, 2), 1.0, -safeNum(e.rotation))
        return `<path d="${d}" fill="none" stroke="${c}" stroke-width="${sw}"/>`
      }
      if (e.type === 'angular_dim') {
        const vx = safeNum(e.x), vy = safeNum(e.y), ax = safeNum(e.x2, vx + 2), ay = safeNum(e.y2, vy), bx = safeNum(e.x3, vx), by = safeNum(e.y3, vy + 2)
        const deg = computeAngleDeg({ x: vx, y: vy }, { x: ax, y: ay }, { x: bx, y: by })
        const r = Math.min(2.6, Math.max(0.8, Math.hypot(ax - vx, ay - vy) * 0.4))
        const fs = Math.max(0.32, maxSpan * 0.024)
        return `<g stroke="${c}" stroke-width="${sw * 0.8}" fill="${c}"><line x1="${vx}" y1="${-vy}" x2="${ax}" y2="${-ay}"/><line x1="${vx}" y1="${-vy}" x2="${bx}" y2="${-by}"/><circle cx="${vx}" cy="${-vy}" r="${r}" fill="none" stroke-dasharray="0.2 0.2"/><text x="${vx + r * 0.8}" y="${-(vy + r * 0.5)}" font-size="${fs}" stroke="none">${deg.toFixed(1)}°</text></g>`
      }
      if (e.type === 'block') {
        const def = getBlockDef(e.blockName, customMap)
        if (!def) return ''
        const sc = safeNum(e.scale, 1) || 1
        const rot = -(safeNum(e.rotation) * 180) / Math.PI
        const inner = def.shapes
          .map((s) =>
            s.kind === 'rect'
              ? `<rect x="${s.x}" y="${-(s.y + s.h)}" width="${s.w}" height="${s.h}" fill="none" stroke="${c}" stroke-width="${sw / sc}"/>`
              : s.kind === 'circle'
                ? `<circle cx="${s.cx}" cy="${-s.cy}" r="${s.r}" fill="none" stroke="${c}" stroke-width="${sw / sc}"/>`
                : s.kind === 'line'
                  ? `<line x1="${s.x1}" y1="${-s.y1}" x2="${s.x2}" y2="${-s.y2}" stroke="${c}" stroke-width="${sw / sc}"/>`
                  : `<path d="${blockArcPath(s.cx, -s.cy, s.r, -s.endDeg, -s.startDeg)}" fill="none" stroke="${c}" stroke-width="${sw / sc}"/>`,
          )
          .join('')
        return `<g transform="translate(${safeNum(e.x)}, ${-safeNum(e.y)}) rotate(${rot}) scale(${sc}${e.mirrored ? `, ${-sc}` : ''})">${inner}</g>`
      }
      if (e.type === 'circle') return `<circle cx="${safeNum(e.x)}" cy="${-safeNum(e.y)}" r="${safeNum(e.r)}" fill="none" stroke="${c}" stroke-width="${sw}"/>`
      if (e.type === 'ellipse') return `<ellipse cx="${safeNum(e.x)}" cy="${-safeNum(e.y)}" rx="${safeNum(e.rx)}" ry="${safeNum(e.ry)}" fill="none" stroke="${c}" stroke-width="${sw}"/>`
      if (e.type === 'arc') {
        const cx = safeNum(e.x), cy = safeNum(e.y), r = safeNum(e.r, 1), sa = safeNum(e.startAngle), ea = safeNum(e.endAngle, Math.PI / 2)
        const tau = Math.PI * 2
        const span = (((ea - sa) % tau) + tau) % tau
        const x1 = cx + r * Math.cos(sa), y1 = cy + r * Math.sin(sa)
        const x2 = cx + r * Math.cos(ea), y2 = cy + r * Math.sin(ea)
        const large = span > Math.PI ? 1 : 0
        return `<path d="M ${x1} ${-y1} A ${r} ${r} 0 ${large} 0 ${x2} ${-y2}" fill="none" stroke="${c}" stroke-width="${sw}"/>`
      }
      if ((e.type === 'polyline' || e.type === 'polygon' || e.type === 'spline') && e.points?.length) {
        const pts = e.points.map((p) => `${safeNum(p.x)},${-safeNum(p.y)}`).join(' ')
        const { fill, fillOpacity } = e.closed ? hatchFor(e, c) : { fill: 'none', fillOpacity: '0' }
        return e.closed || e.type === 'polygon'
          ? `<polygon points="${pts}" fill="${fill}" fill-opacity="${fillOpacity}" stroke="${c}" stroke-width="${sw}"/>`
          : `<polyline points="${pts}" fill="none" stroke="${c}" stroke-width="${sw}"/>`
      }
      if (e.type === 'text') {
        const fs = renderEffectiveFontSize(e, maxSpan * 0.024, opts.vpScaleDenom, doc.units)
        return `<text x="${safeNum(e.x)}" y="${-safeNum(e.y)}" fill="${c}" fill-opacity="${eo}" font-size="${fs}" text-anchor="middle" font-family="Arial, sans-serif">${escXml(e.text ?? '')}</text>`
      }
      if (e.type === 'dimension') {
        const x1 = safeNum(e.x), y1 = safeNum(e.y), x2 = safeNum(e.x2, x1), y2 = safeNum(e.y2, y1)
        const off = safeNum(e.dimOffset, Math.max(1.2, maxSpan * 0.055))
        const dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy) || 1
        const nx = -dy / len, ny = dx / len
        const ax1 = x1 + nx * off, ay1 = y1 + ny * off, ax2 = x2 + nx * off, ay2 = y2 + ny * off
        const label = e.text || (doc.units === 'ft' ? formatFeetInches(len) : `${len.toFixed(2)} ${doc.units}`)
        const fs = renderEffectiveFontSize(e, Math.max(0.32, maxSpan * 0.026), opts.vpScaleDenom, doc.units)
        return `<g stroke="${c}" stroke-width="${ew * 0.75}" stroke-opacity="${eo}" fill="${c}" fill-opacity="${eo}">
          <line x1="${x1}" y1="${-y1}" x2="${ax1}" y2="${-ay1}" stroke-opacity="0.7"/>
          <line x1="${x2}" y1="${-y2}" x2="${ax2}" y2="${-ay2}" stroke-opacity="0.7"/>
          <line x1="${ax1}" y1="${-ay1}" x2="${ax2}" y2="${-ay2}"/>
          <circle cx="${ax1}" cy="${-ay1}" r="${sw * 1.9}"/>
          <circle cx="${ax2}" cy="${-ay2}" r="${sw * 1.9}"/>
          <text x="${(ax1 + ax2) / 2}" y="${-((ay1 + ay2) / 2) - fs * 0.35}" font-size="${fs}" stroke="none" text-anchor="middle" font-family="Arial, sans-serif">${escXml(label)}</text>
        </g>`
      }
      return ''
    })
    .join('\n')
  const defsBlock = defs.length ? `<defs>\n${defs.join('\n')}\n</defs>\n` : ''
  const bg = opts.transparentBg ? 'transparent' : monochrome || plotTable ? '#fff' : '#0f1218'
  return `<svg xmlns="http://www.w3.org/2000/svg" width="100%" height="100%" preserveAspectRatio="xMidYMid meet" viewBox="${minX} ${-maxY} ${maxX - minX} ${maxY - minY}" style="background:${bg}">\n${defsBlock}${body}\n</svg>`
}

export interface DxfImportResult {
  entities: CadEntity[]
  customBlocks: Record<string, CustomBlockRecord>
  units?: 'm' | 'mm' | 'ft'
}

// The text tool is single-line; preserve MTEXT content without its inline styling.
function plainMText(text: string): string {
  const out: string[] = []
  for (let i = 0; i < text.length;) {
    const ch = text[i]
    if (ch === '{' || ch === '}') { i++; continue }
    if (ch !== '\\' || i + 1 === text.length) { out.push(ch); i++; continue }

    const cmd = text[i + 1]
    if (cmd === '\\' || cmd === '{' || cmd === '}') { out.push(cmd); i += 2; continue }
    if (cmd === 'P' || cmd === '~') { out.push(' '); i += 2; continue }
    if ('LlOoKk'.includes(cmd)) { i += 2; continue }

    if ('fFACcHQTWpS'.includes(cmd)) {
      // Stop at another control or formatting group, even if the argument has
      // no terminator. Consume each scanned substring only once.
      let end = i + 2
      while (end < text.length && !';\\{}'.includes(text[end])) end++
      const arg = text.slice(i + 2, end)
      if (text[end] === ';') {
        const numeric = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?x?$/
        if (cmd === 'S' && /[#/^]/.test(arg)) {
          out.push(arg.replace(/[#^]/g, '/'))
        } else if (((cmd === 'f' || cmd === 'F') && arg.length > 0)
          || (cmd === 'p' && /^[a-z0-9+.,-]+$/i.test(arg) && /\d/.test(arg))
          || ('ACcHQTW'.includes(cmd) && numeric.test(arg))) {
          // Styling only; nothing to display.
        } else {
          out.push(text.slice(i, end + 1))
        }
        i = end + 1
      } else {
        out.push(text.slice(i, end))
        i = end
      }
      continue
    }

    out.push(ch, cmd)
    i += 2
  }
  return out.join('')
}

function importedMText(pairs: [string, string][]): string {
  const chunks = pairs.filter(([code]) => code === '3').map(([, value]) => value)
  const tail = pairs.findLast(([code]) => code === '1')?.[1] ?? ''
  return plainMText(chunks.join('') + tail)
}

// Full DXF ASCII importer: BLOCKS, LINE, LWPOLYLINE (w/ code 42 bulge), CIRCLE, ARC, ELLIPSE, SPLINE, TEXT/MTEXT, INSERT+ATTRIB, HATCH
export function importDxfFull(content: string, existingLayers: CadLayer[]): DxfImportResult {
  const rawLines = content.split(/\r?\n/)
  const lines = rawLines.map((s) => s.trim())
  const entities: CadEntity[] = []
  const customBlocks: Record<string, CustomBlockRecord> = {}
  let units: 'm' | 'mm' | 'ft' | undefined
  let section = ''
  let i = 0
  const layerIdByName = (name: string) =>
    existingLayers.find((l) => l.name.toLowerCase() === name.toLowerCase())?.id ?? '0'

  let activeBlockName: string | null = null
  let activeBlockShapes: CustomBlockShape[] = []
  let lastInsert: CadEntity | null = null

  const readPairs = (mtext = false): [string, string][] => {
    const pairs: [string, string][] = []
    while (i + 1 < lines.length && lines[i] !== '0') {
      const code = lines[i]
      pairs.push([code, mtext && (code === '1' || code === '3') ? rawLines[i + 1] : lines[i + 1]])
      i += 2
    }
    return pairs
  }
  const getNum = (pairs: [string, string][], c: string, d = 0) => {
    const hit = pairs.find((p) => p[0] === c)
    return hit ? Number(hit[1]) : d
  }
  const getStr = (pairs: [string, string][], c: string, d = '') => pairs.find((p) => p[0] === c)?.[1] ?? d

  while (i + 1 < lines.length) {
    const code = lines[i]
    const val = lines[i + 1]
    if (code === '0' && val === 'SECTION') { i += 2; continue }
    if (code === '2' && ['HEADER', 'TABLES', 'BLOCKS', 'ENTITIES'].includes(val)) { section = val; i += 2; continue }
    if (code === '0' && val === 'ENDSEC') { section = ''; i += 2; continue }
    if (code === '0' && val === 'EOF') break

    if (section === 'HEADER' && code === '9' && val === '$INSUNITS') {
      i += 2
      if (i + 1 < lines.length && lines[i] === '70') {
        const u = Number(lines[i + 1])
        units = u === 4 ? 'mm' : u === 2 ? 'ft' : 'm'
        i += 2
      }
      continue
    }

    if (section === 'BLOCKS' && code === '0') {
      const kind = val
      i += 2
      const pairs = readPairs()
      if (kind === 'BLOCK') {
        const bn = getStr(pairs, '2', '')
        activeBlockName = bn && !bn.startsWith('*') ? bn : null
        activeBlockShapes = []
      } else if (kind === 'ENDBLK') {
        if (activeBlockName && activeBlockShapes.length && !getBlockDef(activeBlockName)) {
          let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity
          const grow = (x: number, y: number) => {
            if (x < minX) minX = x; if (y < minY) minY = y
            if (x > maxX) maxX = x; if (y > maxY) maxY = y
          }
          for (const sh of activeBlockShapes) {
            if (sh.kind === 'line') { grow(sh.x1 ?? 0, sh.y1 ?? 0); grow(sh.x2 ?? 0, sh.y2 ?? 0) }
            else if (sh.kind === 'circle' || sh.kind === 'arc') { grow((sh.cx ?? 0) - (sh.r ?? 0), (sh.cy ?? 0) - (sh.r ?? 0)); grow((sh.cx ?? 0) + (sh.r ?? 0), (sh.cy ?? 0) + (sh.r ?? 0)) }
            else if (sh.kind === 'rect') { grow(sh.x ?? 0, sh.y ?? 0); grow((sh.x ?? 0) + (sh.w ?? 0), (sh.y ?? 0) + (sh.h ?? 0)) }
          }
          customBlocks[activeBlockName] = {
            name: activeBlockName,
            category: 'Imported',
            defaultLayer: '0',
            defaultColor: '#e2e8f0',
            w: Number.isFinite(minX) ? Math.max(0.5, maxX - minX) : 1,
            h: Number.isFinite(minY) ? Math.max(0.5, maxY - minY) : 1,
            shapes: activeBlockShapes,
          }
        }
        activeBlockName = null
        activeBlockShapes = []
      } else if (activeBlockName) {
        if (kind === 'LINE') activeBlockShapes.push({ kind: 'line', x1: getNum(pairs, '10'), y1: getNum(pairs, '20'), x2: getNum(pairs, '11'), y2: getNum(pairs, '21') })
        else if (kind === 'CIRCLE') activeBlockShapes.push({ kind: 'circle', cx: getNum(pairs, '10'), cy: getNum(pairs, '20'), r: getNum(pairs, '40', 0.5) })
        else if (kind === 'ARC') activeBlockShapes.push({ kind: 'arc', cx: getNum(pairs, '10'), cy: getNum(pairs, '20'), r: getNum(pairs, '40', 0.5), startDeg: getNum(pairs, '50', 0), endDeg: getNum(pairs, '51', 90) })
      }
      continue
    }

    if (section === 'ENTITIES' && code === '0') {
      const kind = val
      i += 2
      const pairs = readPairs(kind === 'MTEXT')
      const layerId = layerIdByName(getStr(pairs, '8', '0'))
      const common = {
        id: nextId('imp'),
        layerId,
        color: 'ByLayer',
        linetype: importedLinetype(getStr(pairs, '6')),
        lineweight: importedLineweight(pairs.find((pair) => pair[0] === '370')?.[1]),
        transparency: 0,
        material: 'ByLayer',
        thickness: layerId === 'walls' ? 2.85 : 0,
      }

      if (kind === 'LINE') {
        entities.push({ ...common, type: 'line', x: getNum(pairs, '10'), y: getNum(pairs, '20'), x2: getNum(pairs, '11'), y2: getNum(pairs, '21') })
      } else if (kind === 'CIRCLE') {
        entities.push({ ...common, type: 'circle', x: getNum(pairs, '10'), y: getNum(pairs, '20'), r: Math.max(0.05, getNum(pairs, '40', 0.5)) })
      } else if (kind === 'ARC') {
        entities.push({
          ...common, type: 'arc',
          x: getNum(pairs, '10'), y: getNum(pairs, '20'),
          r: Math.max(0.05, getNum(pairs, '40', 0.5)),
          startAngle: (getNum(pairs, '50', 0) * Math.PI) / 180,
          endAngle: (getNum(pairs, '51', 90) * Math.PI) / 180,
        })
      } else if (kind === 'ELLIPSE') {
        const mx = getNum(pairs, '11', 1), my = getNum(pairs, '21', 0)
        const maj = Math.hypot(mx, my) || 1
        const ratio = Math.max(0.01, getNum(pairs, '40', 0.5))
        entities.push({
          ...common, type: 'ellipse',
          x: getNum(pairs, '10'), y: getNum(pairs, '20'),
          rx: Math.abs(mx) >= Math.abs(my) ? maj : maj * ratio,
          ry: Math.abs(mx) >= Math.abs(my) ? maj * ratio : maj,
        })
      } else if (kind === 'SPLINE') {
        const pts: Vec2[] = []
        for (let k = 0; k < pairs.length; k++) {
          if (pairs[k][0] === '11') {
            pts.push({ x: Number(pairs[k][1]), y: pairs[k + 1]?.[0] === '21' ? Number(pairs[k + 1][1]) : 0 })
          }
        }
        if (pts.length >= 2) entities.push({ ...common, type: 'spline', points: pts, closed: (getNum(pairs, '70', 0) & 1) === 1 })
      } else if (kind === 'TEXT' || kind === 'MTEXT') {
        entities.push({ ...common, type: 'text', x: getNum(pairs, '10'), y: getNum(pairs, '20'), fontSize: Math.max(0.15, getNum(pairs, '40', 0.3)), text: kind === 'MTEXT' ? importedMText(pairs) : getStr(pairs, '1', '') })
      } else if (kind === 'POINT') {
        entities.push({ ...common, type: 'point', x: getNum(pairs, '10'), y: getNum(pairs, '20') })
      } else if (kind === 'LWPOLYLINE') {
        const pts: Vec2[] = []
        const bulges: number[] = []
        for (let k = 0; k < pairs.length; k++) {
          if (pairs[k][0] === '10') {
            const x = Number(pairs[k][1])
            const y = pairs[k + 1]?.[0] === '20' ? Number(pairs[k + 1][1]) : 0
            pts.push({ x, y })
            let b = 0
            for (let m = k + 2; m < Math.min(k + 5, pairs.length) && pairs[m][0] !== '10'; m++) {
              if (pairs[m][0] === '42') { b = Number(pairs[m][1]); break }
            }
            bulges.push(b)
          }
        }
        if (pts.length >= 2) {
          const closed = (getNum(pairs, '70', 0) & 1) === 1
          const hasBulges = bulges.some((b) => Math.abs(b) > BULGE_TOL)
          entities.push({ ...common, type: 'polyline', points: pts, bulges: hasBulges ? bulges : undefined, closed })
        }
      } else if (kind === 'INSERT') {
        const sx = getNum(pairs, '41', 1) || 1
        const mirrored = sx * getNum(pairs, '42', 1) < 0
        const ins: CadEntity = {
          ...common, type: 'block',
          blockName: getStr(pairs, '2', 'BLOCK'),
          x: getNum(pairs, '10'), y: getNum(pairs, '20'),
          // Flipped across y instead of x is the same as flipped across x and turned by half a circle.
          scale: mirrored ? Math.abs(sx) : sx,
          rotation: (getNum(pairs, '50', 0) * Math.PI) / 180 + (mirrored && sx < 0 ? Math.PI : 0),
          ...(mirrored ? { mirrored } : {}),
          label: getStr(pairs, '2', 'BLOCK'),
        }
        entities.push(ins)
        lastInsert = ins
      } else if (kind === 'ATTRIB' && lastInsert) {
        const tag = getStr(pairs, '2', '')
        const valStr = getStr(pairs, '1', '')
        if (tag) lastInsert.attribs = { ...(lastInsert.attribs ?? {}), [tag]: valStr }
      } else if (kind === 'SEQEND') {
        lastInsert = null
      } else if (kind === 'HATCH') {
        const patName = getStr(pairs, '2', 'ansi31').toLowerCase()
        const solidFlag = getNum(pairs, '70', 0) === 1
        const angle = getNum(pairs, '52', 0)
        const scale = getNum(pairs, '41', 1) || 1
        const loops: Vec2[][] = []
        let curLoop: Vec2[] | null = null
        for (let k = 0; k < pairs.length; k++) {
          const [pc, pv] = pairs[k]
          if (pc === '98') break // Seed points are not boundary vertices.
          if (pc === '93') {
            if (curLoop && curLoop.length >= 3) loops.push(curLoop)
            curLoop = []
          } else if (pc === '10' && curLoop !== null) {
            const yVal = pairs[k + 1]?.[0] === '20' ? Number(pairs[k + 1][1]) : 0
            curLoop.push({ x: Number(pv), y: yVal })
          }
        }
        if (curLoop && curLoop.length >= 3) loops.push(curLoop)
        if (loops.length) {
          const outer = loops[0]
          const holes = loops.slice(1)
          const mom = computeCompositeMoments(outer, holes)
          entities.push({
            ...common, type: 'hatch', layerId: layerId === '0' ? 'hatch' : layerId,
            points: outer, holes: holes.length ? holes : undefined, closed: true,
            hatchPattern: (solidFlag ? 'solid' : patName) as CadEntity['hatchPattern'],
            hatchAngle: angle, hatchScale: scale,
            hatchArea: mom.area, hatchCentroid: mom.centroid, hatchInertia: mom.inertia,
          })
        }
      }
      continue
    }
    i += 2
  }
  return { entities, customBlocks, units }
}

export function importDxfText(content: string, existingLayers: CadLayer[]): CadEntity[] {
  return importDxfFull(content, existingLayers).entities
}
