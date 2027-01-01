import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const pkgDir = __dirname.endsWith('scripts') ? path.resolve(__dirname, '..') : __dirname
const repoRoot = path.resolve(pkgDir, '..', '..')
const srcFrom = path.join(repoRoot, 'ui', 'src', 'autocad')
const srcOut = path.join(pkgDir, 'src')
const distOut = path.join(pkgDir, 'dist')

const PURE_MODULES = [
  'types.ts',
  'blocks.ts',
  'patParser.ts',
  'geometry.ts',
  'spatialIndex.ts',
  'transactions.ts',
  'snapEngine.ts',
  'modifyTools.ts',
  'hatchEngine.ts',
  'ctb.ts',
  'paperSpace.ts',
  'dxfIO.ts',
  'blockify.ts',
  'copyGuided.ts',
  'dynamicBlocks.ts',
  'constraintSolver.ts',
  'cadScript.ts',
  'cadPluginApi.ts',
  'homeDesignToolkit.ts',
  'xrefEngine.ts',
  'imageTracer.ts',
  'drawingDiff.ts',
  'solid3d.ts',
  'designIR.ts',
  'promptEngine.ts',
  'mouseGestureLogic.ts',
  'commands.ts',
]

fs.rmSync(srcOut, { recursive: true, force: true })
fs.rmSync(distOut, { recursive: true, force: true })
fs.mkdirSync(srcOut, { recursive: true })

// Rewrite extensionless relative imports to explicit `.js` for native Node ESM resolution
function addJsExt(code) {
  return code.replace(
    /((?:from|import)\s+['"])(\.\/[^'"\n]+?)(['"])/g,
    (full, pre, spec, post) => (spec.endsWith('.js') ? full : `${pre}${spec}.js${post}`),
  )
}

for (const file of PURE_MODULES) {
  const raw = fs.readFileSync(path.join(srcFrom, file), 'utf8')
  fs.writeFileSync(path.join(srcOut, file), addJsExt(raw), 'utf8')
}

const barrel = PURE_MODULES.map((f) => `export * from './${f.replace(/\.ts$/, '.js')}'`).join('\n') + '\n'
fs.writeFileSync(path.join(srcOut, 'index.ts'), barrel, 'utf8')
fs.copyFileSync(path.join(repoRoot, 'LICENSE'), path.join(pkgDir, 'LICENSE'))

const tscJs = path.join(repoRoot, 'ui', 'node_modules', 'typescript', 'bin', 'tsc')
if (!fs.existsSync(tscJs)) {
  console.error(`Missing TypeScript compiler at ${tscJs}. Run "cd ui && npm ci" first.`)
  process.exit(1)
}

execFileSync(process.execPath, [tscJs, '-p', path.join(pkgDir, 'tsconfig.json')], { stdio: 'inherit' })
console.log(`Built cad-lab-core (${PURE_MODULES.length} pure modules) -> dist/`)
