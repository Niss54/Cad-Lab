// Copies the replay's files into ui/public/static/ before `vite build`, so the site can play a real GX10 run
// when the GX10 is offline. Sources live outside ui/ (fixtures/, eval/results_final/), so Vercel needs the whole
// repo in the build. Any missing file fails the build: a replay that 404s halfway is worse than no deploy.
// usage (from ui/): node scripts/build_static_data.mjs
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const UI = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const ROOT = path.resolve(UI, '..')
const OUT = path.join(UI, 'public', 'static')
const SNAPSHOT = path.join(ROOT, 'fixtures', 'static')

const missing = []
let copied = 0
let bytes = 0

function copy(from, to) {
  if (!existsSync(from)) {
    missing.push(path.relative(ROOT, from))
    return
  }
  mkdirSync(path.dirname(to), { recursive: true })
  copyFileSync(from, to)
  copied += 1
  bytes += statSync(from).size
}

function readJson(file) {
  if (!existsSync(file)) {
    missing.push(path.relative(ROOT, file))
    return null
  }
  return JSON.parse(readFileSync(file, 'utf8'))
}

rmSync(OUT, { recursive: true, force: true })
mkdirSync(OUT, { recursive: true })

// the recorded events and the API's own answers, exported by scripts/export_static.py
copy(path.join(ROOT, 'fixtures', 'demo_run.jsonl'), path.join(OUT, 'demo_run.jsonl'))
for (const name of ['run.json', 'runs.json', 'twins.json', 'tasks.json', 'review_examples.json', 'results.json']) {
  copy(path.join(SNAPSHOT, name), path.join(OUT, name))
}

// every render and mesh the recording kept (fixtures/demo_assets/), served as /designs/{id}/png|stl
const assets = path.join(ROOT, 'fixtures', 'demo_assets')
if (existsSync(assets)) {
  for (const name of readdirSync(assets)) {
    if (/\.(png|stl)$/.test(name)) copy(path.join(assets, name), path.join(OUT, 'designs', name))
  }
}
// each design's report, design file and dimensions (Download), served as /designs/{id}/report.json etc.
const designFiles = path.join(SNAPSHOT, 'designs')
if (existsSync(designFiles)) {
  for (const name of readdirSync(designFiles)) copy(path.join(designFiles, name), path.join(OUT, 'designs', name))
}
// what the run record says the site has must really be there
const record = readJson(path.join(SNAPSHOT, 'run.json'))
for (const d of record?.designs ?? []) {
  if (d.has_png && !existsSync(path.join(assets, `${d.id}.png`))) missing.push(`fixtures/demo_assets/${d.id}.png`)
  if (d.has_stl && !existsSync(path.join(assets, `${d.id}.stl`))) missing.push(`fixtures/demo_assets/${d.id}.stl`)
}

// each winner's print report and the files it offers
const prints = path.join(SNAPSHOT, 'print')
if (existsSync(prints)) {
  for (const name of readdirSync(prints).filter((n) => n.endsWith('.json'))) {
    const id = name.slice(0, -'.json'.length)
    const report = readJson(path.join(prints, name))
    copy(path.join(prints, name), path.join(OUT, 'print', name))
    copy(path.join(prints, `${id}_print.stl`), path.join(OUT, 'print', `${id}_print.stl`))
    if (report?.three_mf) copy(path.join(prints, `${id}_print.3mf`), path.join(OUT, 'print', `${id}_print.3mf`))
    copy(path.join(prints, `${id}_print.md`), path.join(OUT, 'print', `${id}_print.md`))
  }
}

// the Results tab's figures and files: the same folder the GX10 serves (RESULTS_DIR), from this commit
const results = readJson(path.join(SNAPSHOT, 'results.json'))
if (results && !results.empty) {
  const dir = String(results.dir ?? '')
  const at = dir.replace(/\\/g, '/').lastIndexOf('/eval/')
  if (at < 0) missing.push(`a results folder under eval/ (results.json says ${dir || 'nothing'})`)
  const folder = path.join(ROOT, dir.replace(/\\/g, '/').slice(at + 1))
  const urls = new Set()
  for (const f of results.figures ?? []) urls.add(f.url)
  if (results.results_md?.url) urls.add(results.results_md.url)
  for (const t of Object.values(results.tables ?? {})) urls.add(t.url)
  for (const url of urls) {
    const name = decodeURIComponent(String(url).replace(/^\/results\/files\//, ''))
    copy(path.join(folder, name), path.join(OUT, 'results', name))
  }
  // the copy still plays, but its numbers would be older than this commit's results: say so in the build log
  const md = existsSync(path.join(folder, 'RESULTS.md')) ? readFileSync(path.join(folder, 'RESULTS.md'), 'utf8') : ''
  const here = md.match(/by eval\/\S+\.py at commit (\S+?)[,.\s]/)?.[1] ?? null
  if (here && results.commit && here !== results.commit) {
    console.warn(`build_static_data: WARNING the replay's /results copy is from commit ${results.commit}, ` +
      `but ${path.relative(ROOT, folder)} is at ${here}. Re-export: python scripts/export_static.py`)
  }
}

if (missing.length) {
  console.error(`build_static_data: ${missing.length} file(s) missing, so the replay would break:`)
  for (const m of missing) console.error(`  - ${m}`)
  console.error('Export them with `python scripts/export_static.py` (from the repo root) and commit them.')
  process.exit(1)
}
console.log(`build_static_data: ${copied} files, ${(bytes / 1024).toFixed(0)} KB -> ${path.relative(ROOT, OUT)}`)
