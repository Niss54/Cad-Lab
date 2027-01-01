import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { describe, it } from 'node:test'
import type { CadEntity, CadLayer } from '../src/autocad/types.ts'

const require = createRequire(import.meta.url)
const jiti = require('jiti')(import.meta.url)

const { BLOCK_LIBRARY, getBlockDef, listBlockCategories, listBlocksByCategory } = jiti('../src/autocad/blocks.ts')
const { BUILTIN_PAT_LIBRARY } = jiti('../src/autocad/patParser.ts')
const {
  HOME_TYPOLOGIES,
  TOOLKIT_CATALOG,
  boqToCsv,
  buildOpeningSchedule,
  ensureToolkitLayers,
  estimateHomeBoq,
  generateRealHomePlan,
  scheduleToCsv,
} = jiti('../src/autocad/homeDesignToolkit.ts')
const { DEFAULT_LAYERS } = jiti('../src/autocad/types.ts')

describe('A-to-Z Block Library & Hatch Patterns', () => {
  it('ships 50+ unique blocks across 9 disciplines with valid geometry', () => {
    assert.ok(BLOCK_LIBRARY.length >= 50, `Expected >=50 blocks, got ${BLOCK_LIBRARY.length}`)
    const names = new Set(BLOCK_LIBRARY.map((b: { name: string }) => b.name))
    assert.equal(names.size, BLOCK_LIBRARY.length, 'Block names must be unique')
    for (const cat of TOOLKIT_CATALOG) {
      for (const bn of cat.blocks) {
        const def = getBlockDef(bn)
        assert.ok(def && def.shapes.length > 0, `Missing/empty toolkit block: ${bn}`)
      }
      for (const h of cat.hatches) {
        if (h === 'solid' || h === 'gradient') continue
        assert.ok(BUILTIN_PAT_LIBRARY[String(h).toUpperCase()], `Missing .pat pattern: ${h}`)
      }
    }
    assert.ok(listBlockCategories().length >= 8)
    assert.ok(listBlocksByCategory('Electrical').length >= 8)
    assert.ok(listBlocksByCategory('Plumbing').length >= 8)
    assert.ok(listBlocksByCategory('Mechanical').length >= 5)
  })

  it('compiles all 19 architectural/civil .pat definitions cleanly', () => {
    const keys = Object.keys(BUILTIN_PAT_LIBRARY)
    assert.ok(keys.length >= 19, `Expected >=19 patterns, got ${keys.length}: ${keys.join(',')}`)
    for (const req of ['TILE', 'WOOD', 'GRAVEL', 'INSUL', 'MARBLE', 'WATER', 'EARTH', 'GRASS']) {
      assert.ok(BUILTIN_PAT_LIBRARY[req]?.lines.length > 0, `Missing compiled lines for ${req}`)
    }
  })
})

describe('Real Home Design Toolkit', () => {
  it('generates valid multi-discipline plans for all 6 typologies across ft, m, and mm', () => {
    for (const typ of HOME_TYPOLOGIES) {
      for (const units of ['ft', 'm', 'mm'] as const) {
        const plan = generateRealHomePlan({ typology: typ.id, units, facing: 'N', wallSystem: units === 'mm' ? 'aac' : 'brick' })
        assert.ok(plan.entities.length >= 30, `${typ.id}/${units} too few entities`)
        assert.ok(plan.rooms.length >= 3)
        assert.ok(plan.nbcAudit.length >= 3)
        assert.ok(plan.boq.totalAmount > 0)
        assert.ok(plan.openingSchedule.length >= 2)
        for (const e of plan.entities as CadEntity[]) {
          if (e.x !== undefined) assert.ok(Number.isFinite(e.x), `NaN x in ${typ.id}/${units}`)
          if (e.y !== undefined) assert.ok(Number.isFinite(e.y), `NaN y in ${typ.id}/${units}`)
          if (e.type === 'rect') {
            assert.ok((e.w ?? 0) > 0 && (e.h ?? 0) > 0, `Non-positive rect in ${typ.id}/${units}`)
          }
        }
        assert.ok(plan.entities.some((e: CadEntity) => e.layerId === 'electrical'))
        assert.ok(plan.entities.some((e: CadEntity) => e.layerId === 'plumbing'))
        assert.ok(plan.entities.some((e: CadEntity) => e.layerId === 'hvac'))
        assert.ok(plan.entities.some((e: CadEntity) => e.layerId === 'columns'))
      }
    }
  })

  it('respects discipline toggle flags and ensures idempotent toolkit layers', () => {
    const bare = generateRealHomePlan({
      typology: '2bhk',
      units: 'ft',
      disciplines: { architecture: true, furniture: false, electrical: false, plumbing: false, hvac: false, dimensions: false, schedule: false },
    })
    assert.equal(bare.entities.some((e: CadEntity) => e.layerId === 'electrical'), false)
    assert.equal(bare.entities.some((e: CadEntity) => e.layerId === 'plumbing'), false)
    assert.equal(bare.entities.some((e: CadEntity) => e.layerId === 'hvac'), false)

    const once = ensureToolkitLayers(DEFAULT_LAYERS)
    const twice = ensureToolkitLayers(once)
    assert.equal(once.length, twice.length)
    assert.ok(once.some((l: CadLayer) => l.id === 'electrical'))
    assert.ok(once.some((l: CadLayer) => l.id === 'plumbing'))
    assert.ok(once.some((l: CadLayer) => l.id === 'hvac'))
  })

  it('matches advertised bedroom and bath counts with NBC pass for every typology', () => {
    const expected: Record<string, { beds: number; baths: number }> = {
      studio: { beds: 0, baths: 1 },
      '1bhk': { beds: 1, baths: 1 },
      '2bhk': { beds: 2, baths: 2 },
      '3bhk': { beds: 3, baths: 2 },
      '4bhk': { beds: 4, baths: 3 },
      duplex: { beds: 3, baths: 2 },
    }
    for (const [id, exp] of Object.entries(expected)) {
      const plan = generateRealHomePlan({ typology: id, units: 'ft', facing: 'E', wallSystem: 'brick' })
      const beds = plan.rooms.filter((r: { kind: string }) => r.kind === 'bedroom' || r.kind === 'master_bed').length
      const baths = plan.rooms.filter((r: { kind: string }) => r.kind === 'bath').length
      assert.equal(beds, exp.beds, `${id}: expected ${exp.beds} beds, got ${beds}`)
      assert.equal(baths, exp.baths, `${id}: expected ${exp.baths} baths, got ${baths}`)
      const failed = plan.nbcAudit.filter((a: { status: string }) => a.status !== 'PASS')
      assert.equal(failed.length, 0, `${id} NBC non-pass: ${JSON.stringify(failed)}`)
    }
  })

  it('computes BOQ, opening schedules, and formula-safe CSV exports', () => {
    const plan = generateRealHomePlan({ typology: '3bhk', units: 'ft', currency: 'INR' })
    const boqUsd = estimateHomeBoq(plan.entities, plan.rooms, 'ft', 'brick', 'USD')
    assert.equal(boqUsd.symbol, '$')
    assert.ok(boqUsd.totalAmount > 0)

    const openings = buildOpeningSchedule(plan.entities, 'ft')
    assert.ok(openings.some((r: { kind: string }) => r.kind === 'Door'))
    assert.ok(openings.some((r: { kind: string }) => r.kind === 'Window'))

    const csv = boqToCsv(plan.boq)
    assert.match(csv, /Category,Item,Unit,Qty/)
    assert.match(csv, /TOTAL/)

    const schedCsv = scheduleToCsv([{ mark: '=CMD', kind: 'Door', size: '3x7', sill: '0', qty: 2, spec: 'Teak' }])
    assert.match(schedCsv, /'=CMD/) // CSV formula injection neutralized
  })
})
