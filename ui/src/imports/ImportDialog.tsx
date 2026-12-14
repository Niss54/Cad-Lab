import { Bounds, Edges, OrbitControls } from '@react-three/drei'
import { Canvas } from '@react-three/fiber'
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { BoxGeometry, EdgesGeometry, MathUtils, type BufferGeometry } from 'three'
import { twinLabel } from '../components/FeatureTree'
import { GlBoundary, useStl } from '../components/Viewer3D'
import { getTasks, type TaskOption } from '../review/reviewApi'
import type { DeviceTwin, Face, Port } from '../types'
import { DOWN_TURNS, importedTemplate, setUnits, turnedSize, twinFromImport, type ImportMeta, type Units } from './importApi'

// after an upload: the file's size (with a units switch), a preview, and what to use it as

type Use = 'device' | 'review' | 'view'

interface Props {
  apiBase: string
  meta: ImportMeta
  twins: DeviceTwin[] | null
  onMeta: (meta: ImportMeta) => void
  onClose: () => void
  // a new device twin, saved on the server
  onTwin: (twin: DeviceTwin) => void
  // review this part against a device
  onReview: (job: { template: unknown; twinId: string; task: string; label: string }) => void
  // show it in the scene, nothing else
  onReference: (ref: { id: string; name: string; stlUrl: string }) => void
}

const FACE_NAMES: Record<Face, string> = {
  '-Z': 'Bottom (−Z)',
  '+Z': 'Top (+Z)',
  '-Y': 'Front (−Y)',
  '+Y': 'Back (+Y)',
  '-X': 'Left (−X)',
  '+X': 'Right (+X)',
}
const FACES = Object.keys(FACE_NAMES) as Face[]
const fmt = (v: number, d = 1) => v.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d })
const field = 'ctl h-8 min-w-0 px-2'
const label = 'flex flex-col gap-1 text-[0.8125rem] font-medium text-secondary'

// a port's keep-out in the twin frame (grammar/compile.py _keepout)
function keepout(port: Port, dev: number[]) {
  const axis = 'XYZ'.indexOf(port.face[1])
  const sign = port.face[0] === '+' ? 1 : -1
  const lo = [-dev[0] / 2, -dev[1] / 2, 0]
  const hi = [dev[0] / 2, dev[1] / 2, dev[2]]
  const size = [0, 0, 0]
  const center = [0, 0, 0]
  size[axis] = Math.max(port.keepout_depth_mm, 0.1)
  center[axis] = (sign > 0 ? hi[axis] : lo[axis]) + (sign * port.keepout_depth_mm) / 2
  ;[0, 1, 2]
    .filter((i) => i !== axis)
    .forEach((other, k) => {
      size[other] = Math.max(port.size_wh[k] || 0.1, 0.1)
      center[other] = port.center_uv[k] || 0
    })
  return { size: size as [number, number, number], center: center as [number, number, number] }
}

function KeepoutBox({ size, center }: { size: [number, number, number]; center: [number, number, number] }) {
  const geometry = useMemo(() => new EdgesGeometry(new BoxGeometry(...size)), [size])
  useEffect(() => () => geometry.dispose(), [geometry])
  return (
    <lineSegments geometry={geometry} position={center}>
      <lineBasicMaterial color="#c9353e" />
    </lineSegments>
  )
}

// the upload turned onto its rest face and put in the twin frame (bottom center at the origin), as the server will
function Turned({ geometry, down }: { geometry: BufferGeometry; down: Face | null }) {
  const turned = useMemo(() => {
    const g = geometry.clone()
    if (down) {
      const [rx, ry] = DOWN_TURNS[down]
      if (rx) g.rotateX(MathUtils.degToRad(rx))
      if (ry) g.rotateY(MathUtils.degToRad(ry))
    }
    g.computeBoundingBox()
    const b = g.boundingBox!
    g.translate(-(b.min.x + b.max.x) / 2, -(b.min.y + b.max.y) / 2, -b.min.z)
    return g
  }, [geometry, down])
  useEffect(() => () => turned.dispose(), [turned])
  return (
    <mesh geometry={turned}>
      <meshStandardMaterial color="#b9bec3" roughness={0.85} />
      <Edges threshold={25} color="#4d555e" />
    </mesh>
  )
}

function Preview({ url, down, ports, dev }: { url: string; down: Face | null; ports: Port[]; dev: number[] }) {
  const mesh = useStl(url)
  const [glError, setGlError] = useState<string | null>(null)
  if (glError) return <p className="p-4 text-[0.8125rem] text-secondary">No 3D preview: {glError}</p>
  return (
    <GlBoundary onFail={setGlError}>
      <Canvas camera={{ up: [0, 0, 1], position: [300, -400, 250], near: 0.1, far: 50000 }}>
        <ambientLight intensity={0.7} />
        <directionalLight position={[300, -300, 600]} intensity={1.6} />
        {mesh.state === 'ready' && (
          <Bounds fit clip observe margin={1.25}>
            <Turned geometry={mesh.geometry} down={down} />
            {ports.map((p, i) => {
              const k = keepout(p, dev)
              return <KeepoutBox key={i} size={k.size} center={k.center} />
            })}
          </Bounds>
        )}
        <OrbitControls makeDefault />
      </Canvas>
      {mesh.state !== 'ready' && <p className="absolute inset-0 grid place-items-center text-[0.8125rem] text-secondary">{mesh.state === 'error' ? mesh.message : 'Loading…'}</p>}
    </GlBoundary>
  )
}

function Choice({ on, onPick, title, children }: { on: boolean; onPick: () => void; title: string; children: ReactNode }) {
  return (
    <button
      type="button"
      onClick={onPick}
      aria-pressed={on}
      className={`flex flex-1 flex-col gap-0.5 rounded-[4px] border px-3 py-2 text-left ${on ? 'border-blue bg-blue-soft' : 'border-divider bg-surface hover:bg-panel'}`}
    >
      <span className="text-[0.875rem] font-semibold text-ink">{title}</span>
      <span className="text-[0.75rem] leading-4 text-secondary">{children}</span>
    </button>
  )
}

const num = (s: string, fallback = 0) => {
  const v = Number(s)
  return Number.isFinite(v) ? v : fallback
}

export default function ImportDialog({ apiBase, meta, twins, onMeta, onClose, onTwin, onReview, onReference }: Props) {
  const [use, setUse] = useState<Use>('device')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [name, setName] = useState(meta.name.replace(/\.[^.]+$/, '').slice(0, 60) || 'My device')
  const [down, setDown] = useState<Face>('-Z')
  const [ports, setPorts] = useState<Port[]>([])
  const [mass, setMass] = useState('')
  const [twinId, setTwinId] = useState('')
  const [task, setTask] = useState('')
  const [tasks, setTasks] = useState<TaskOption[]>([])
  const [placement, setPlacement] = useState<'auto' | 'exact'>('auto')
  const [at, setAt] = useState(['0', '0', String(Math.round(meta.bbox_mm[2] * 10) / 10)])
  const [turn, setTurn] = useState(['0', '0', '0'])

  useEffect(() => {
    getTasks(apiBase).then(setTasks).catch(() => setTasks([]))
  }, [apiBase])
  useEffect(() => {
    if (!twinId && twins?.length) setTwinId((twins.find((t) => t.id === 'zenscreen') ?? twins[0]).id)
  }, [twins, twinId])
  // the dialog takes the focus when it opens, so Tab starts inside it and not on the page behind
  const shell = useRef<HTMLDivElement>(null)
  useEffect(() => shell.current?.focus(), [])
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && !busy && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [busy, onClose])

  const dev = turnedSize(meta.bbox_mm, down)
  const shownSize = meta.bbox_mm

  const changeUnits = async (u: Units) => {
    setBusy(true)
    setError(null)
    try {
      onMeta(await setUnits(apiBase, meta.id, u))
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const saveTwin = async () => {
    setBusy(true)
    setError(null)
    try {
      const twin = await twinFromImport(apiBase, {
        import_id: meta.id,
        name: name.trim() || 'My device',
        down_face: down,
        ports,
        mass_g: mass.trim() ? num(mass, 0) || null : null,
      })
      onTwin(twin)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const review = () => {
    const pose = placement === 'auto' ? [0, 0, meta.bbox_mm[2]] : at.map((v) => num(v))
    const rot = placement === 'auto' ? [0, 0, 0] : turn.map((v) => num(v))
    onReview({ template: importedTemplate(meta, pose, rot), twinId, task, label: `your file ${meta.name}` })
  }

  const setPort = (i: number, patch: Partial<Port>) => setPorts((ps) => ps.map((p, k) => (k === i ? { ...p, ...patch } : p)))
  const vec = (i: number, key: 'center_uv' | 'size_wh', j: number, v: string) =>
    setPorts((ps) => ps.map((p, k) => (k === i ? { ...p, [key]: p[key].map((x, m) => (m === j ? num(v) : x)) } : p)))

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-4" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && !busy && onClose()}>
      <div ref={shell} tabIndex={-1} role="dialog" aria-modal="true" aria-label={`Imported ${meta.name}`} className="flex max-h-[calc(100vh-2rem)] w-[min(60rem,100%)] flex-col overflow-hidden rounded-[6px] border border-divider bg-surface text-ink" style={{ boxShadow: 'var(--popover-shadow)' }}>
        <div className="flex items-center gap-3 border-b border-divider px-5 py-3">
          <h2 className="min-w-0 flex-1 truncate text-[1rem] font-semibold" title={meta.name}>
            {meta.name}
          </h2>
          <button type="button" onClick={onClose} disabled={busy} className="ctl h-8 px-3">
            Close
          </button>
        </div>
        <div className="grid min-h-0 flex-1 grid-cols-1 gap-5 overflow-y-auto p-5 md:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
          <div className="flex min-w-0 flex-col gap-3">
            <div className="relative h-72 overflow-hidden rounded-[4px] border border-divider bg-panel" aria-label="Preview">
              <Preview url={meta.stl_url} down={use === 'device' ? down : null} ports={use === 'device' ? ports : []} dev={dev} />
            </div>
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-[0.8125rem]">
              <dt className="text-secondary">Size</dt>
              <dd className="num" aria-label="Size">
                {shownSize.map((v) => fmt(v)).join(' × ')} mm
                <span className="text-secondary"> · {meta.bbox.in.map((v) => fmt(v, 2)).join(' × ')} in</span>
              </dd>
              <dt className="text-secondary">Kind</dt>
              <dd>
                {meta.kind === 'solid' ? 'Solid (STEP)' : `Mesh (${meta.suffix.slice(1).toUpperCase()})`}, {meta.bodies} {meta.bodies === 1 ? 'body' : 'bodies'},{' '}
                <span className="num">{meta.triangles.toLocaleString()}</span> triangles
              </dd>
              <dt className="text-secondary">Units</dt>
              <dd className="flex flex-wrap items-center gap-2">
                <span className="text-secondary">The file is in</span>
                <span role="group" aria-label="The file is in" className="flex overflow-hidden rounded-[4px] border border-field-border">
                  {(['mm', 'cm', 'in'] as Units[]).map((u) => (
                    <button key={u} type="button" disabled={busy} aria-pressed={meta.units === u} onClick={() => meta.units !== u && changeUnits(u)} className={`px-2.5 py-1 text-[0.8125rem] ${meta.units === u ? 'bg-blue-soft font-semibold text-blue-text' : 'hover:bg-panel'}`}>
                      {u}
                    </button>
                  ))}
                </span>
                {meta.kind === 'solid' && meta.units === 'mm' && <span className="text-[0.75rem] text-secondary">(read from the STEP file)</span>}
              </dd>
            </dl>
            {!meta.watertight && (
              <p role="alert" className="rounded-[4px] border border-warning/40 bg-warning/10 px-3 py-2 text-[0.8125rem]">
                Mesh isn't watertight: checks use a repaired/approximate shape{meta.check_note ? ` (${meta.check_note})` : ''}.
              </p>
            )}
            {meta.watertight && meta.check_note && <p className="text-[0.75rem] text-secondary">For the checks: {meta.check_note}.</p>}
          </div>

          <div className="flex min-w-0 flex-col gap-4">
            <div role="group" aria-label="Use as" className="flex flex-col gap-2 sm:flex-row">
              <Choice on={use === 'device'} onPick={() => setUse('device')} title="Device to fit">
                Caliper designs parts around its real shape
              </Choice>
              <Choice on={use === 'review'} onPick={() => setUse('review')} title="Part to review">
                Check it against a device and prove fixes
              </Choice>
              <Choice on={use === 'view'} onPick={() => setUse('view')} title="View only">
                A grey reference body in the scene
              </Choice>
            </div>

            {use === 'device' && (
              <div className="flex flex-col gap-3">
                <div className="grid grid-cols-2 gap-3">
                  <label className={label}>
                    Name
                    <input className={field} value={name} maxLength={60} onChange={(e) => setName(e.target.value)} />
                  </label>
                  <label className={label}>
                    Rests on
                    <select className={field} value={down} onChange={(e) => setDown(e.target.value as Face)}>
                      {FACES.map((f) => (
                        <option key={f} value={f}>
                          {FACE_NAMES[f]}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className={label}>
                    Mass (g, optional)
                    <input className={field} inputMode="decimal" value={mass} onChange={(e) => setMass(e.target.value)} placeholder="for the stability check" />
                  </label>
                  <p className="num self-end pb-1.5 text-[0.8125rem] text-secondary">
                    Standing: {dev.map((v) => fmt(v)).join(' × ')} mm (W × D × H)
                  </p>
                </div>
                <fieldset className="flex flex-col gap-2">
                  <legend className="mb-1 text-[0.8125rem] font-medium text-secondary">Ports to keep clear</legend>
                  <p className="text-[0.75rem] leading-4 text-muted">
                    In the standing device's frame, mm from its bottom centre: X width, Y front to back, Z up. Centre is along the face's other two axes (±X face: y, z; ±Y: x, z; ±Z: x, y).
                  </p>
                  {ports.map((p, i) => (
                    <div key={i} className="grid grid-cols-[5.5rem_4.5rem_repeat(5,minmax(0,1fr))_auto] items-end gap-1.5 max-sm:grid-cols-6 md:max-lg:grid-cols-6" aria-label={`Port ${i + 1}`}>
                      {/* where the column is narrow (a phone, or two columns on a tablet): id and face on one line, the
                          five numbers and the remove button on the next */}
                      <label className={`${label} max-sm:col-span-3 md:max-lg:col-span-3`}>
                        Id
                        <input className={field} value={p.id} onChange={(e) => setPort(i, { id: e.target.value.toLowerCase().replace(/[^a-z0-9_]/g, '_').slice(0, 24) })} />
                      </label>
                      <label className={`${label} max-sm:col-span-3 md:max-lg:col-span-3`}>
                        Face
                        <select className={field} value={p.face} onChange={(e) => setPort(i, { face: e.target.value as Face })}>
                          {FACES.map((f) => (
                            <option key={f} value={f}>
                              {f}
                            </option>
                          ))}
                        </select>
                      </label>
                      {(['center_uv', 'center_uv', 'size_wh', 'size_wh'] as const).map((key, j) => (
                        <label key={j} className={label}>
                          {['Centre u', 'Centre v', 'Width', 'Height'][j]}
                          <input className={field} inputMode="decimal" value={p[key][j % 2]} onChange={(e) => vec(i, key, j % 2, e.target.value)} />
                        </label>
                      ))}
                      <label className={label}>
                        Depth
                        <input className={field} inputMode="decimal" value={p.keepout_depth_mm} onChange={(e) => setPort(i, { keepout_depth_mm: num(e.target.value) })} />
                      </label>
                      <button type="button" className="ctl h-8 px-2" aria-label={`Remove port ${p.id}`} onClick={() => setPorts((ps) => ps.filter((_, k) => k !== i))}>
                        ✕
                      </button>
                    </div>
                  ))}
                  {ports.length < 8 && (
                    <button
                      type="button"
                      className="ctl h-8 self-start px-3"
                      onClick={() => setPorts((ps) => [...ps, { id: ps.length ? `port_${ps.length + 1}` : 'usb_c', face: '-X', center_uv: [0, Math.round(dev[2] / 4)], size_wh: [10, 6], keepout_depth_mm: 20 }])}
                    >
                      + Add a port
                    </button>
                  )}
                </fieldset>
                <button type="button" disabled={busy || !name.trim()} onClick={saveTwin} className="self-start rounded-[4px] bg-blue px-4 py-2 text-[0.875rem] font-semibold text-white hover:brightness-110 disabled:opacity-50">
                  {busy ? 'Saving…' : 'Save as a device'}
                </button>
              </div>
            )}

            {use === 'review' && (
              <div className="flex flex-col gap-3">
                <div className="grid grid-cols-2 gap-3">
                  <label className={label}>
                    Device
                    <select className={field} value={twinId} onChange={(e) => setTwinId(e.target.value)}>
                      {(twins ?? []).map((t) => (
                        <option key={t.id} value={t.id}>
                          {twinLabel(t)}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className={label}>
                    Task (optional)
                    <select className={field} value={task} onChange={(e) => setTask(e.target.value)}>
                      <option value="">None: hold it steady, ports clear</option>
                      {tasks.filter((t) => !t.device_id || t.device_id === twinId).map((t) => (
                        <option key={t.name} value={t.name}>
                          {t.name}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <fieldset className="flex flex-col gap-2">
                  <legend className="mb-1 text-[0.8125rem] font-medium text-secondary">Where the device sits</legend>
                  <label className="flex items-center gap-2 text-[0.8125rem]">
                    <input type="radio" name="placement" checked={placement === 'auto'} onChange={() => setPlacement('auto')} className="accent-[var(--blue)]" />
                    Auto-seat: start on top of the part, centred; the review moves it down onto the part
                  </label>
                  <label className="flex items-center gap-2 text-[0.8125rem]">
                    <input type="radio" name="placement" checked={placement === 'exact'} onChange={() => setPlacement('exact')} className="accent-[var(--blue)]" />
                    Exactly here (mm from the part's bottom centre, then degrees around X, Y, Z)
                  </label>
                  {placement === 'exact' && (
                    <div className="grid grid-cols-6 gap-1.5">
                      {['X', 'Y', 'Z'].map((a, i) => (
                        <label key={a} className={label}>
                          {a}
                          <input className={field} inputMode="decimal" value={at[i]} onChange={(e) => setAt(at.map((v, k) => (k === i ? e.target.value : v)))} />
                        </label>
                      ))}
                      {['Turn X', 'Turn Y', 'Turn Z'].map((a, i) => (
                        <label key={a} className={label}>
                          {a}
                          <input className={field} inputMode="decimal" value={turn[i]} onChange={(e) => setTurn(turn.map((v, k) => (k === i ? e.target.value : v)))} />
                        </label>
                      ))}
                    </div>
                  )}
                </fieldset>
                <button type="button" disabled={!twinId} onClick={review} className="self-start rounded-[4px] bg-blue px-4 py-2 text-[0.875rem] font-semibold text-white hover:brightness-110 disabled:opacity-50">
                  Review it
                </button>
              </div>
            )}

            {use === 'view' && (
              <div className="flex flex-col gap-3">
                <p className="text-[0.8125rem] text-secondary">Adds it to the scene list as a grey body you can show or hide. Nothing is checked.</p>
                <button
                  type="button"
                  onClick={() => onReference({ id: meta.id, name: meta.name, stlUrl: meta.stl_url })}
                  className="self-start rounded-[4px] bg-blue px-4 py-2 text-[0.875rem] font-semibold text-white hover:brightness-110"
                >
                  Add to the scene
                </button>
              </div>
            )}
            {error && (
              <p role="alert" className="text-[0.8125rem] text-error">
                {error}
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
