import { Edges, GizmoHelper, GizmoViewcube, Grid, Line, OrbitControls } from '@react-three/drei'
import { Canvas, useThree, type ThreeEvent } from '@react-three/fiber'
import { Component, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from 'react'
import {
  Box3,
  BoxGeometry,
  DoubleSide,
  EdgesGeometry,
  MathUtils,
  Matrix4,
  Vector3,
  type BufferGeometry,
  type LineSegments,
  type Object3D,
} from 'three'
import { STLLoader } from 'three/addons/loaders/STLLoader.js'
import type { OrbitControls as OrbitControlsImpl } from 'three-stdlib'
import { apiUrl } from '../api'
import { evalVal } from '../expr'
import type { CheckReport, ConstraintSheet, DesignTemplate, DeviceTwin, Port, Primitive } from '../types'
import ViewRail from './Toolbar'
import { IconDownload } from './icons'

type Mesh =
  | { state: 'none' | 'loading' | 'missing' }
  | { state: 'ready'; geometry: BufferGeometry }
  | { state: 'error'; message: string }

// meshes the server said it doesn't have; asking again would only log another 404
const missing = new Set<string>()

// fetch + parse ourselves so a 404 becomes a "no mesh" state instead of a thrown error
export function useStl(path: string | null): Mesh {
  const [mesh, setMesh] = useState<Mesh>({ state: 'none' })
  useEffect(() => {
    if (!path || missing.has(path)) {
      setMesh({ state: path ? 'missing' : 'none' })
      return
    }
    const ctrl = new AbortController()
    let geometry: BufferGeometry | null = null
    setMesh({ state: 'loading' })
    fetch(apiUrl(path), { signal: ctrl.signal })
      .then(async (res) => {
        if (res.status === 404) {
          missing.add(path)
          return setMesh({ state: 'missing' })
        }
        if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
        const buf = await res.arrayBuffer()
        if (ctrl.signal.aborted) return
        geometry = new STLLoader().parse(buf)
        setMesh({ state: 'ready', geometry })
      })
      .catch((err: Error) => {
        if (!ctrl.signal.aborted) setMesh({ state: 'error', message: err.message })
      })
    return () => {
      ctrl.abort()
      geometry?.dispose()
    }
  }, [path])
  return mesh
}

// the keep-out box in front of a port, in the twin frame (same math as grammar/compile.py _keepout)
function keepout(port: Port, dev: number[]) {
  const axis = 'XYZ'.indexOf(port.face[1])
  const sign = port.face[0] === '+' ? 1 : -1
  const lo = [-dev[0] / 2, -dev[1] / 2, 0]
  const hi = [dev[0] / 2, dev[1] / 2, dev[2]]
  const size = [0, 0, 0]
  const center = [0, 0, 0]
  size[axis] = port.keepout_depth_mm
  center[axis] = (sign > 0 ? hi[axis] : lo[axis]) + (sign * port.keepout_depth_mm) / 2
  ;[0, 1, 2]
    .filter((i) => i !== axis)
    .forEach((other, k) => {
      size[other] = port.size_wh[k]
      center[other] = port.center_uv[k]
    })
  return { size: size as [number, number, number], center: center as [number, number, number] }
}

// scene colors; the grid ones are the spec's rgba lines already blended over each canvas color
const LOOK = {
  light: { cell: '#e6eaee', section: '#dde2e7', cube: '#ffffff', cubeText: '#202b38', cubeStroke: '#9aa6b2', cubeHover: '#e5effd' },
  dark: { cell: '#1e252c', section: '#272e36', cube: '#212831', cubeText: '#e4e9ef', cubeStroke: '#3b4652', cubeHover: '#1b2c44' },
}
const PART = '#b9bec3'
const PART_EDGE = '#4d555e'
const SELECTED = '#137bfd'
const TWIN_FILL = '#718ba4'
const TWIN_EDGE = '#466584'
const KEEPOUT = '#c9353e'

// a twin's real shape from a CAD file, already in the twin frame
function MeshBody({ url, look }: { url: string; look: ReactNode }) {
  const mesh = useStl(url)
  return mesh.state === 'ready' ? <mesh geometry={mesh.geometry}>{look}</mesh> : null
}

// a CAD file added "View only": a plain grey body in the scene
function Reference({ url }: { url: string }) {
  const mesh = useStl(url)
  return mesh.state === 'ready' ? (
    <mesh geometry={mesh.geometry}>
      <meshStandardMaterial color="#9aa0a6" roughness={0.9} transparent opacity={0.55} />
      <Edges threshold={25} color="#6b7178" transparent opacity={0.5} />
    </mesh>
  ) : null
}

// the twin is context: a faint fill and outline
function BodyPart({ p, selected, stlUrl }: { p: Primitive; selected: boolean; stlUrl?: string }) {
  const at = p.at as [number, number, number]
  const look = (
    <>
      <meshBasicMaterial color={TWIN_FILL} transparent opacity={0.06} depthWrite={false} side={DoubleSide} />
      <Edges threshold={25} color={selected ? SELECTED : TWIN_EDGE} transparent opacity={selected ? 0.9 : 0.3} lineWidth={selected ? 2 : 1} />
    </>
  )
  if (p.shape === 'mesh') return stlUrl ? <MeshBody url={stlUrl} look={look} /> : null
  if (p.shape === 'cylinder') {
    // twin cylinders stand along Z; three's stand along Y
    return (
      <mesh position={at} rotation={[Math.PI / 2, 0, 0]}>
        <cylinderGeometry args={[p.radius!, p.radius!, p.height!, 48]} />
        {look}
      </mesh>
    )
  }
  return (
    <mesh position={at}>
      <boxGeometry args={p.size as [number, number, number]} />
      {look}
    </mesh>
  )
}

// a keep-out: no fill, a thin dashed outline
function DashedBox({ size, center, selected }: { size: [number, number, number]; center: [number, number, number]; selected: boolean }) {
  const geometry = useMemo(() => new EdgesGeometry(new BoxGeometry(...size)), [size])
  const ref = useRef<LineSegments>(null)
  useLayoutEffect(() => {
    ref.current?.computeLineDistances()
  }, [geometry])
  useEffect(() => () => geometry.dispose(), [geometry])
  return (
    <lineSegments ref={ref} geometry={geometry} position={center}>
      <lineDashedMaterial color={selected ? SELECTED : KEEPOUT} dashSize={3} gapSize={2.5} transparent opacity={0.9} />
    </lineSegments>
  )
}

interface Pose {
  at: [number, number, number]
  rotateDeg: [number, number, number]
}

function Ghost({ twin, pose, body, keepouts, selected }: { twin: DeviceTwin; pose: Pose; body: boolean; keepouts: boolean; selected: SceneItem | null }) {
  const [rx, ry, rz] = pose.rotateDeg.map((d) => MathUtils.degToRad(d))
  // turn around world X, then Y, then Z, then move: three's 'ZYX' order is exactly that
  return (
    <group position={pose.at} rotation={[rx, ry, rz, 'ZYX']}>
      {body && twin.body.map((p, i) => <BodyPart key={i} p={p} selected={selected === 'twin'} stlUrl={twin.stl_url} />)}
      {keepouts &&
        twin.ports.map((port) => {
          const k = keepout(port, twin.bbox_mm)
          return <DashedBox key={port.id} size={k.size} center={k.center} selected={selected === 'keepouts'} />
        })}
    </group>
  )
}

export type Preset = 'fit' | 'iso' | 'front' | 'right' | 'top'
export type SceneItem = 'part' | 'twin' | 'keepouts'

// a click on a view button; n changes on every click so pressing the same one again still moves the camera
export interface ViewRequest {
  preset: Preset
  n: number
}

export interface Layers {
  part: boolean
  twin: boolean
  keepouts: boolean
  grid: boolean
}

// the default camera: Z up, from the front-right and above, so the view cube shows TOP, FRONT and RIGHT
const HOME = new Vector3(300, -300, 240)

// where the camera looks from, in the CAD frame (Z up, the device's front faces -Y)
const FROM: Record<Exclude<Preset, 'fit'>, Vector3> = {
  iso: new Vector3(1, -1, 0.8),
  front: new Vector3(0, -1, 0),
  right: new Vector3(1, 0, 0),
  // a hair off vertical so "up" stays +Z and orbiting still works afterwards
  top: new Vector3(0, -0.001, 1),
}

// how much of the view the framed object may fill (DESIGN_A.md: the stand takes ~18% of the width, 25-30% of the height);
// a reviewed design is framed with its twin, so both get more room
const FILL = { part: { w: 0.18, h: 0.28 }, both: { w: 0.36, h: 0.5 } }

// frames the part once its mesh is in (the twin before that) and moves the camera for the rail and the view cube
function CameraRig({
  frameKey,
  look,
  part,
  scene,
  both,
}: {
  frameKey: string
  look: { dir: Vector3 | null; n: number }
  part: RefObject<Object3D | null>
  scene: RefObject<Object3D | null>
  both: boolean
}) {
  const camera = useThree((s) => s.camera)
  const controls = useThree((s) => s.controls) as OrbitControlsImpl | null
  const invalidate = useThree((s) => s.invalidate)
  const size = useThree((s) => s.size)

  const frame = (dir: Vector3 | null) => {
    // not measured yet: a canvas 0 px wide would put the camera infinitely far away
    if (size.width < 2 || size.height < 2) return
    const current = camera.position.clone().sub(controls?.target ?? new Vector3())
    // a camera on its target, at infinity or under the bed has no direction worth keeping: use the default view
    const lost = !Number.isFinite(current.lengthSq()) || current.lengthSq() < 1e-6 || current.z <= 0
    const target = part.current ?? scene.current
    const box = target ? new Box3().setFromObject(target) : new Box3()
    if (box.isEmpty()) {
      // nothing to frame yet (no design, or the twin hidden): only a lost camera goes back home
      if (lost) {
        camera.position.copy(HOME)
        camera.near = 1
        camera.far = 20000
        camera.updateProjectionMatrix()
        if (controls) {
          controls.target.set(0, 0, 0)
          controls.update()
        } else {
          camera.lookAt(0, 0, 0)
        }
        invalidate()
      }
      return
    }
    const center = box.getCenter(new Vector3())
    const from = (dir ?? (lost ? HOME : current)).clone().normalize()
    // the box's half width and height as the camera will see them from this direction
    const toView = new Matrix4().lookAt(from, new Vector3(), camera.up).invert()
    let hw = 0
    let hh = 0
    for (const x of [box.min.x, box.max.x])
      for (const y of [box.min.y, box.max.y])
        for (const z of [box.min.z, box.max.z]) {
          const p = new Vector3(x, y, z).sub(center).applyMatrix4(toView)
          hw = Math.max(hw, Math.abs(p.x))
          hh = Math.max(hh, Math.abs(p.y))
        }
    const fill = both ? FILL.both : FILL.part
    const tan = Math.tan(MathUtils.degToRad((camera as { fov?: number }).fov ?? 35) / 2)
    const aspect = size.width / Math.max(1, size.height)
    const d = Math.max(hh / (fill.h * tan), hw / (fill.w * tan * aspect), 50)
    if (!Number.isFinite(d)) return
    camera.position.copy(center).addScaledVector(from, d)
    camera.near = d / 100
    camera.far = d * 100
    camera.updateProjectionMatrix()
    if (controls) {
      controls.target.copy(center)
      controls.update()
    } else {
      camera.lookAt(center)
    }
    invalidate()
  }

  useEffect(() => {
    frame(null)
  }, [frameKey, size.width, size.height, controls])
  useEffect(() => {
    if (look.n > 0) frame(look.dir)
  }, [look])
  return null
}

// Real Three.js WebGPU renderer with automatic WebGL 2 fallback
export type RenderBackend = 'webgpu' | 'webgl2' | 'unavailable'

// three.js needs WebGL 2 if WebGPU is unavailable; check baseline capability synchronously
function webgl2(): boolean {
  try {
    const gl = document.createElement('canvas').getContext('webgl2')
    gl?.getExtension('WEBGL_lose_context')?.loseContext()
    return gl !== null
  } catch {
    return false
  }
}

function initialBackend(): RenderBackend {
  const hasWebGpu = typeof navigator !== 'undefined' && 'gpu' in navigator && Boolean((navigator as { gpu?: unknown }).gpu)
  if (hasWebGpu) return 'webgpu'
  return webgl2() ? 'webgl2' : 'unavailable'
}

// if the canvas still fails, only the viewport goes, not the whole page
export class GlBoundary extends Component<{ onFail: (message: string) => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() {
    return { failed: true }
  }
  componentDidCatch(err: Error) {
    this.props.onFail(err.message)
  }
  render() {
    return this.state.failed ? null : this.props.children
  }
}

// what the viewer shows: a passing design, or a designer's latest try while it's still being fixed
export interface Subject {
  id: string
  title: string
  template: DesignTemplate | null
  params: Record<string, number>
  // the mesh (passing designs only) and the checker's render, when the server has them
  stlUrl: string | null
  pngUrl: string | null
  // e.g. "best try so far, not passing yet"
  caption?: string
}

interface Props {
  subject: Subject | null
  // whether the server has the subject's STL; null while that's still unknown
  hasStl: boolean | null
  twin: DeviceTwin | null
  sheet: ConstraintSheet | null
  // the subject's check report, for the size and tilt readout
  report: CheckReport | null
  request: ViewRequest
  onView: (preset: Preset) => void
  layers: Layers
  onLayers: (layers: Layers) => void
  selected: SceneItem | null
  // the selected design's STL link, or why there is none
  stl: { href: string; name: string } | { reason: string }
  // no run yet: the grid and one line of help
  empty: boolean
  dark: boolean
  // frame the part and the twin together (a reviewed design, so the fixed pose shows)
  frameAll?: boolean
  // the part fits no device: the part alone, and the device toggles are off
  noDevice?: boolean
  // CAD files added "View only", and the rail's Import CAD button
  references?: { id: string; stlUrl: string; visible: boolean }[]
  onImport?: () => void
}

type View = 'model' | 'render'

const fmt = (v: number, digits = 1) => v.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })

export default function Viewer3D({ subject, hasStl, twin, sheet, report, request, onView, layers, onLayers, selected, stl, empty, dark, frameAll = false, noDevice = false, references = [], onImport }: Props) {
  // only ask for meshes the server says it has, so a replay never logs 404s
  const mesh = useStl(subject?.stlUrl && hasStl ? subject.stlUrl : null)
  const part = useRef<Object3D | null>(null)
  const scene = useRef<Object3D | null>(null)
  // stands in for the part when the camera should frame everything
  const nothing = useRef<Object3D | null>(null)
  const [view, setView] = useState<View>('model')
  const [renderFailed, setRenderFailed] = useState(false)
  // active rendering backend: tries WebGPU first, falls back cleanly to WebGL 2
  const [renderBackend, setRenderBackend] = useState<RenderBackend>(() => initialBackend())
  const [glError, setGlError] = useState<string | null>(() => (initialBackend() !== 'unavailable' ? null : 'this browser supports neither WebGPU nor WebGL 2'))
  const [look, setLook] = useState<{ dir: Vector3 | null; n: number }>({ dir: null, n: 0 })
  const canRender = Boolean(subject?.pngUrl) && !renderFailed
  // a new subject opens on its mesh, or on its render when it has no mesh
  const opensOnRender = Boolean(subject && !subject.stlUrl && subject.pngUrl)
  const subjectKey = `${subject?.id}:${subject?.pngUrl}`
  useEffect(() => {
    setRenderFailed(false)
    setView(opensOnRender ? 'render' : 'model')
  }, [subjectKey, opensOnRender])
  // without 3D, the checker's render is the only picture there is
  const showing: View = (view === 'render' || glError) && canRender ? 'render' : 'model'

  useEffect(() => {
    if (request.n > 0) setLook((l) => ({ dir: request.preset === 'fit' ? null : FROM[request.preset], n: l.n + 1 }))
  }, [request])

  // the view cube turns the camera to look from the face, edge or corner that was clicked
  const onCube = (e: ThreeEvent<MouseEvent>) => {
    e.stopPropagation()
    const dir = e.object.position.lengthSq() > 1e-6 ? e.object.position.clone() : (e.face?.normal.clone() ?? null)
    if (dir) {
      if (Math.abs(dir.x) < 1e-6 && Math.abs(dir.y) < 1e-6) dir.y = -0.001
      setLook((l) => ({ dir, n: l.n + 1 }))
    }
    return null
  }

  const note = !subject
    ? null
    : !subject.stlUrl
      ? twin && !noDevice
        ? 'No mesh until this design passes. Showing where the device sits.'
        : 'No mesh until this design passes.'
      : hasStl === null
        ? 'Looking for the mesh…'
        : hasStl === false || mesh.state === 'missing'
          ? 'No mesh on the server for this design.'
          : mesh.state === 'loading'
            ? 'Loading mesh…'
            : mesh.state === 'error'
              ? `Couldn't load the mesh (${mesh.message}).`
              : null

  // where the device sits for these params; standing at the origin before any design exists
  const posed = useMemo((): { pose: Pose | null; error: string | null } => {
    if (!subject?.template) {
      // a mesh with no template (a reviewed design) gives no pose, so the device isn't drawn at a guessed spot
      return { pose: subject?.stlUrl ? null : { at: [0, 0, 0], rotateDeg: [0, 0, 0] }, error: null }
    }
    if (!twin) return { pose: null, error: null }
    const env = { params: subject.params, dev: twin.bbox_mm, clear: sheet?.clearance_mm ?? 0.3 }
    try {
      const { at, rotate_deg } = subject.template.device_pose
      return {
        pose: {
          at: at.map((v) => evalVal(v, env)) as Pose['at'],
          rotateDeg: rotate_deg.map((v) => evalVal(v, env)) as Pose['rotateDeg'],
        },
        error: null,
      }
    } catch (err) {
      return { pose: null, error: (err as Error).message }
    }
  }, [subject, twin, sheet])

  const ready = mesh.state === 'ready'
  const bbox = report?.bbox_mm ?? null
  const tilt = report?.tilt_deg ?? null
  const c = dark ? LOOK.dark : LOOK.light
  const message =
    showing === 'render'
      ? "The checker's render: the picture Qwen looks at when it suggests fixes."
      : glError
        ? `No 3D view here: ${glError}.`
        : posed.error
          ? `Couldn't place the device: ${posed.error}`
          : note

  const seg = (v: View, label: string, enabled: boolean, why: string) => (
    <button
      type="button"
      onClick={() => setView(v)}
      disabled={!enabled}
      aria-pressed={showing === v}
      title={enabled ? undefined : why}
      className={`h-7 px-2.5 text-[0.8125rem] font-medium first:rounded-l-[3px] last:rounded-r-[3px] disabled:cursor-not-allowed disabled:text-muted ${
        showing === v ? 'bg-blue-soft text-blue-text' : 'text-ink hover:bg-panel'
      }`}
    >
      {label}
    </button>
  )

  return (
    <section aria-label="3D viewport" data-render-backend={renderBackend} className="relative h-full min-h-0 overflow-hidden bg-canvas">
      {!glError && (
        <div className="absolute inset-0">
          <GlBoundary onFail={(m) => setGlError(`3D stopped (${m})`)}>
            <Canvas
              frameloop="demand"
              dpr={[1, 2]}
              camera={{ position: HOME.toArray(), up: [0, 0, 1], fov: 35, near: 1, far: 20000 }}
              gl={async (defaultProps) => {
                const canvas = defaultProps.canvas as HTMLCanvasElement
                const hasWebGpu = typeof navigator !== 'undefined' && 'gpu' in navigator && Boolean((navigator as { gpu?: unknown }).gpu)
                if (hasWebGpu) {
                  try {
                    const gpuMod = (await import('three/webgpu')) as unknown as {
                      WebGPURenderer: new (opts: { canvas: HTMLCanvasElement; antialias: boolean }) => {
                        init: () => Promise<unknown>
                        domElement: HTMLCanvasElement
                      }
                    }
                    const gpuRenderer = new gpuMod.WebGPURenderer({ canvas, antialias: true })
                    await gpuRenderer.init()
                    setRenderBackend('webgpu')
                    return gpuRenderer as never
                  } catch {
                    // fall back cleanly to WebGL 2 if WebGPU adapter/device init fails
                  }
                }
                const { WebGLRenderer } = await import('three')
                const glRenderer = new WebGLRenderer({ canvas, antialias: true })
                setRenderBackend('webgl2')
                return glRenderer as never
              }}
            >
              {/* three's lights are physical (divided by pi): these put the faces between #9ca4aa and #d5d9dd */}
              <ambientLight intensity={2.2} />
              <directionalLight position={[300, -500, 700]} intensity={2.3} />
              {layers.grid &&
                (renderBackend === 'webgpu' ? (
                  <gridHelper rotation={[Math.PI / 2, 0, 0]} args={[400, 40, c.section, c.cell]} />
                ) : (
                  // the print bed plane: CAD z = 0, 10 mm squares, a heavier line every 100 mm
                  <Grid
                    rotation={[Math.PI / 2, 0, 0]}
                    cellSize={10}
                    sectionSize={100}
                    cellThickness={1}
                    sectionThickness={1}
                    cellColor={c.cell}
                    sectionColor={c.section}
                    infiniteGrid
                    fadeDistance={3000}
                    fadeStrength={1.2}
                    side={DoubleSide}
                  />
                ))}
              {layers.grid && (
                <>
                  <Line points={[[-1000, 0, 0.02], [1000, 0, 0.02]]} color="#ec565f" lineWidth={1} transparent opacity={0.55} />
                  <Line points={[[0, -1000, 0.02], [0, 1000, 0.02]]} color="#36a450" lineWidth={1} transparent opacity={0.55} />
                </>
              )}
              <group ref={scene}>
                {ready && layers.part && (
                  <mesh ref={part} geometry={mesh.geometry}>
                    <meshStandardMaterial color={PART} roughness={0.85} metalness={0} polygonOffset polygonOffsetFactor={1} />
                    <Edges threshold={20} color={selected === 'part' ? SELECTED : PART_EDGE} lineWidth={selected === 'part' ? 2 : 1} />
                  </mesh>
                )}
                {twin && !noDevice && posed.pose && (layers.twin || layers.keepouts) && (
                  <Ghost twin={twin} pose={posed.pose} body={layers.twin} keepouts={layers.keepouts} selected={selected} />
                )}
                {references.filter((r) => r.visible).map((r) => (
                  <Reference key={r.id} url={r.stlUrl} />
                ))}
              </group>
              <CameraRig frameKey={`${subject?.id}:${mesh.state}:${twin?.id}:${layers.twin}`} look={look} part={frameAll ? nothing : part} scene={scene} both={frameAll} />
              <OrbitControls makeDefault />
              <GizmoHelper alignment="top-right" margin={[56, 56]}>
                <GizmoViewcube
                  color={c.cube}
                  textColor={c.cubeText}
                  strokeColor={c.cubeStroke}
                  hoverColor={c.cubeHover}
                  faces={['Right', 'Left', 'Back', 'Front', 'Top', 'Bottom']}
                  font="bold 26px Inter, Arial, sans-serif"
                  onClick={onCube}
                />
              </GizmoHelper>
            </Canvas>
          </GlBoundary>
        </div>
      )}

      {showing === 'render' && subject?.pngUrl && (
        // the checker's own render: the picture Qwen's recommender looks at
        <img
          src={apiUrl(subject.pngUrl)}
          alt={`Render of ${subject.title}`}
          onError={() => setRenderFailed(true)}
          className="absolute inset-0 h-full w-full bg-canvas object-contain px-20 pt-14 pb-10"
        />
      )}

      {empty && (
        // the side padding keeps the line clear of the view rail on a narrow screen
        <p className="pointer-events-none absolute inset-0 grid place-items-center px-20 text-center text-[0.875rem] text-secondary">
          Describe a part and press Run. Designs appear here.
        </p>
      )}

      {/* a shallow row at the top left: the checker's render switch and the STL download */}
      <div className="absolute top-3 left-4 flex items-center gap-2">
        <div className="flex rounded-[4px] border border-field-border bg-chrome" role="group" aria-label="Picture">
          {seg('model', '3D', !glError, `No 3D view: ${glError}`)}
          {seg('render', 'Render', canRender, subject ? 'The checker made no render for this design' : 'Pick a proposal first')}
        </div>
        {'href' in stl ? (
          <a className="ctl flex h-[1.875rem] items-center gap-1.5 px-2.5 font-medium" href={stl.href} download={stl.name}>
            <IconDownload size={16} />
            Export STL
          </a>
        ) : (
          // a disabled button can't show a tooltip in every browser, so this stays focusable and says why
          <span
            className="ctl tip tip-below flex h-[1.875rem] items-center gap-1.5 px-2.5 font-medium"
            role="button"
            aria-disabled="true"
            tabIndex={0}
            aria-label={`Export STL: ${stl.reason}`}
            data-tip={stl.reason}
          >
            <IconDownload size={16} />
            Export STL
          </span>
        )}
      </div>

      <ViewRail onView={onView} layers={layers} onLayers={onLayers} noDevice={noDevice} onImport={onImport} />

      {/* status lines and the size readout from the check report, bottom left */}
      <div className="pointer-events-none absolute bottom-3 left-4 flex max-w-[calc(100%-2rem)] flex-col items-start gap-1">
        {message && <p className="text-[0.75rem] leading-4 text-secondary">{message}</p>}
        {(bbox || tilt !== null) && showing === 'model' && (
          <p className="num text-[0.75rem] leading-4 text-ink">
            {bbox && <>{bbox.map((v) => fmt(v)).join(' × ')} mm</>}
            {bbox && tilt !== null && ' · '}
            {tilt !== null && <>tilt {fmt(tilt)}°</>}
          </p>
        )}
      </div>
    </section>
  )
}
