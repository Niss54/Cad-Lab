import assert from 'node:assert/strict'
import {
  CadSpatialIndex,
  classifyDesignPrompt,
  compileDesignIRTo2D,
  compileDesignIRTo3D,
  compilePromptToDesignIR,
  computeDrawingDiff,
  computeMeshVolume,
  buildBoxMesh,
  clearCadPlugins,
  exportAgentToolSchemas,
  invokeCadTool,
  registerBuiltinCorePlugin,
  runCadScript,
  generateRealHomePlan,
  BUILTIN_PAT_LIBRARY,
  BLOCK_LIBRARY,
  createDocument,
  exportDocToDxf,
  importDxfFull,
  solveSketchConstraints,
  traceBitmapToEntities,
} from './dist/index.js'

const doc = createDocument('Smoke', false)
const line = {
  id: 'l1',
  type: 'line',
  layerId: '0',
  color: 'ByLayer',
  linetype: 'ByLayer',
  lineweight: 0,
  transparency: 0,
  material: 'ByLayer',
  thickness: 0,
  x: 0,
  y: 0,
  x2: 10,
  y2: 2,
}
doc.entities = [line]

const idx = new CadSpatialIndex()
idx.bulkLoad(doc.entities)
assert.equal(idx.searchEntityIds({ minX: 4, minY: 0, maxX: 6, maxY: 2 }).has('l1'), true)

const solved = solveSketchConstraints(doc.entities, [
  { id: 'c1', type: 'fix', a: 'l1', fixPoint: { x: 0, y: 0 } },
  { id: 'c2', type: 'horizontal', a: 'l1' },
  { id: 'c3', type: 'distance', a: 'l1', value: 12 },
])
assert.equal(solved.status, 'fully')
assert.ok(solved.residual < 1e-3)

const conflict = solveSketchConstraints(doc.entities, [
  { id: 'h', type: 'horizontal', a: 'l1' },
  { id: 'd1', type: 'distance', a: 'l1', value: 10 },
  { id: 'd2', type: 'distance', a: 'l1', value: 15 },
])
assert.equal(conflict.status, 'conflict')
assert.deepEqual(conflict.mucIds.sort(), ['d1', 'd2'])

const dxf = exportDocToDxf({ ...doc, entities: solved.updatedEntities })
const parsed = importDxfFull(dxf, doc.layers)
assert.equal(parsed.entities.length, 1)

const diff = computeDrawingDiff(doc.entities, solved.updatedEntities)
assert.equal(diff.moved.length, 1)

const bmp = { width: 40, height: 30, rgba: new Uint8ClampedArray(40 * 30 * 4).fill(255) }
for (let x = 5; x <= 35; x++) {
  for (let y = 13; y <= 16; y++) {
    const o = (y * 40 + x) * 4
    bmp.rgba[o] = bmp.rgba[o + 1] = bmp.rgba[o + 2] = 10
  }
}
const traced = traceBitmapToEntities(bmp, { worldWidth: 10, minLenPx: 6 })
assert.ok(traced.entities.length >= 1)

// Base 2D/3D/Prompt IR smoke checks
assert.ok(Math.abs(computeMeshVolume(buildBoxMesh(2, 3, 4)) - 24) < 1e-6)
assert.equal(classifyDesignPrompt('3d cylinder r=2 h=8').mode, '3d-solid')
const ir = compilePromptToDesignIR('2bhk 30x20 ft')
assert.ok(compileDesignIRTo2D(ir).length > 5)
assert.ok(compileDesignIRTo3D(ir).nodeCount > 5)

// Scripting v2 + Plugin/Agent tool bus smoke check
clearCadPlugins()
registerBuiltinCorePlugin()
assert.ok(exportAgentToolSchemas().length >= 4)
const lispRes = runCadScript(doc, 'lisp', '(defun sq (n) (* n n)) (command "CIRCLE" 0 0 (sq 2))')
assert.equal(lispRes.ok, true)
assert.equal(lispRes.addedCount, 1)
const denied = invokeCadTool(doc, 'cad.run_js_macro', { code: 'cad.line(0,0,1,1);' }, { grantedPermissions: ['read:doc'] })
assert.equal(denied.ok, false)

// A-to-Z Toolkits & Real Home Design smoke check
assert.ok(BLOCK_LIBRARY.length >= 50)
assert.ok(Object.keys(BUILTIN_PAT_LIBRARY).length >= 18)
const hp = generateRealHomePlan({ typology: '2bhk', units: 'ft' })
assert.ok(hp.entities.length >= 40)
assert.ok(hp.boq.totalAmount > 0)

console.log('cad-lab-core smoke test PASS')
