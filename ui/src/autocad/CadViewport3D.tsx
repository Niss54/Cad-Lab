import { Edges, Grid, OrbitControls } from '@react-three/drei'
import { Canvas, useThree } from '@react-three/fiber'
import { Component, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { BufferAttribute, BufferGeometry, Color } from 'three'
import { CadBlock3D, SKIP_3D_BLOCKS } from './CadBlock3D'
import { resolveColor } from './geometry'
import { buildSolid3DMesh, getBaseMaterialParams, resolveDefaultEntityHeight } from './solid3d'
import { getProceduralTexture, type TextureKind } from './textures3d'
import type { CadDocument, CadEntity, Solid3DSpec, VisualStyle } from './types'

export const SKIP_3D_LAYERS = new Set(['schedule', 'dimensions', 'text', 'viewport'])

interface Props {
  doc: CadDocument
  selectedIds: Set<string>
  onSelect: (id: string | null) => void
  defaultSplitStyle?: VisualStyle
}

type CamPreset = 'iso' | 'top' | 'front'

interface Bounds2DM {
  minX: number
  minY: number
  maxX: number
  maxY: number
}

function unitScaleToMeters(units: CadDocument['units']): number {
  if (units === 'mm') return 0.001
  if (units === 'ft') return 0.3048
  return 1
}

function isRenderableIn3D(e: CadEntity, visibleLayerIds: Set<string>): boolean {
  if (!visibleLayerIds.has(e.layerId)) return false
  if (SKIP_3D_LAYERS.has(e.layerId)) return false
  if (e.type === 'text' || e.type === 'dimension' || e.type === 'leader' || e.type === 'point') return false
  if (e.type === 'block' && SKIP_3D_BLOCKS.has(e.blockName ?? '')) return false
  return true
}

function computeMeterBounds(entities: CadEntity[], visibleLayerIds: Set<string>, s: number): { all: Bounds2DM; struct: Bounds2DM; wallH: number } {
  let minX = Infinity
  let minY = Infinity
  let maxX = -Infinity
  let maxY = -Infinity
  let sMinX = Infinity
  let sMinY = Infinity
  let sMaxX = -Infinity
  let sMaxY = -Infinity
  let maxWallH = 0

  const expand = (x0: number, y0: number, x1: number, y1: number, structural: boolean) => {
    minX = Math.min(minX, x0, x1)
    minY = Math.min(minY, y0, y1)
    maxX = Math.max(maxX, x0, x1)
    maxY = Math.max(maxY, y0, y1)
    if (structural) {
      sMinX = Math.min(sMinX, x0, x1)
      sMinY = Math.min(sMinY, y0, y1)
      sMaxX = Math.max(sMaxX, x0, x1)
      sMaxY = Math.max(sMaxY, y0, y1)
    }
  }

  for (const e of entities) {
    if (!isRenderableIn3D(e, visibleLayerIds)) continue
    const isStruct = e.layerId === 'walls' || e.layerId === 'columns' || e.layerId === 'hatch'
    if (e.type === 'rect') {
      const x = (e.x ?? 0) * s
      const y = (e.y ?? 0) * s
      const w = (e.w ?? 0) * s
      const h = (e.h ?? 0) * s
      expand(x, y, x + w, y + h, isStruct)
      if (e.layerId === 'walls' && (e.thickness ?? 0) > 0) {
        maxWallH = Math.max(maxWallH, (e.thickness ?? 0) * s)
      }
    } else if (e.type === 'circle') {
      const cx = (e.x ?? 0) * s
      const cy = (e.y ?? 0) * s
      const r = Math.max(0.05, (e.r ?? 0.3) * s)
      expand(cx - r, cy - r, cx + r, cy + r, isStruct)
    } else if (e.type === 'line') {
      expand((e.x ?? 0) * s, (e.y ?? 0) * s, (e.x2 ?? e.x ?? 0) * s, (e.y2 ?? e.y ?? 0) * s, isStruct)
    } else if (e.type === 'block') {
      const x = (e.x ?? 0) * s
      const y = (e.y ?? 0) * s
      const pad = 0.8
      expand(x - pad, y - pad, x + pad, y + pad, false)
    } else if ((e.type === 'polyline' || e.type === 'polygon' || e.type === 'spline') && e.points?.length) {
      for (const p of e.points) expand(p.x * s, p.y * s, p.x * s, p.y * s, false)
    }
  }

  const all: Bounds2DM = Number.isFinite(minX) ? { minX, minY, maxX, maxY } : { minX: 0, minY: 0, maxX: 12, maxY: 9 }
  const struct: Bounds2DM = Number.isFinite(sMinX) ? { minX: sMinX, minY: sMinY, maxX: sMaxX, maxY: sMaxY } : all
  return { all, struct, wallH: maxWallH > 0.5 ? maxWallH : 2.9 }
}

function pickFloorTexture(e: CadEntity): TextureKind | null {
  const lbl = (e.label ?? '').toLowerCase()
  if (e.hatchPattern === 'wood') return 'wood'
  if (e.hatchPattern === 'marble') return 'marble'
  if (e.hatchPattern === 'gravel') return 'gravel'
  if (e.hatchPattern === 'grass') return 'grass'
  if (e.hatchPattern === 'concrete') return 'concrete'
  if (e.hatchPattern === 'tile') return lbl.includes('bath') || lbl.includes('wc') ? 'tile_bath' : 'tile'
  return null
}

class SceneBoundary extends Component<{ children: ReactNode; onRetry: () => void }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() {
    return { failed: true }
  }
  render() {
    return this.state.failed ? (
      <div className="grid h-full place-items-center bg-[#0d1016] p-4 text-center text-xs text-[#9aa0a6]">
        <div className="flex flex-col items-center gap-2">
          <span>3D WebGL viewport encountered a rendering error.</span>
          <button
            type="button"
            onClick={() => {
              this.setState({ failed: false })
              this.props.onRetry()
            }}
            className="rounded border border-[#3b82f6]/50 bg-[#1e3a5f] px-3 py-1 text-[11px] text-white hover:bg-[#2563eb]"
          >
            Retry 3D View
          </button>
        </div>
      </div>
    ) : (
      this.props.children
    )
  }
}

function SolidMeshGeometry({ spec, scaleM }: { spec: Solid3DSpec; scaleM: number }) {
  const geometry = useMemo(() => {
    const scaled: Solid3DSpec = {
      ...spec,
      height: spec.height * scaleM,
      z: spec.z !== undefined ? spec.z * scaleM : undefined,
      width: spec.width !== undefined ? spec.width * scaleM : undefined,
      depth: spec.depth !== undefined ? spec.depth * scaleM : undefined,
      radius: spec.radius !== undefined ? spec.radius * scaleM : undefined,
      radiusTop: spec.radiusTop !== undefined ? spec.radiusTop * scaleM : undefined,
    }
    const mesh = buildSolid3DMesh(scaled)
    const g = new BufferGeometry()
    g.setAttribute('position', new BufferAttribute(new Float32Array(mesh.positions), 3))
    g.setIndex(mesh.indices)
    const out = spec.kind === 'box' || spec.kind === 'wedge' ? g.toNonIndexed() : g
    if (out !== g) g.dispose()
    out.computeVertexNormals()
    return out
  }, [spec, scaleM])

  useEffect(() => () => geometry.dispose(), [geometry])
  return <primitive object={geometry} attach="geometry" />
}

interface SceneContentProps {
  doc: CadDocument
  style: VisualStyle
  selectedIds: Set<string>
  showRoof: boolean
  onSelect: (id: string | null) => void
}

function ExtrudedDoc({ doc, style, selectedIds, showRoof, onSelect }: SceneContentProps) {
  const wireframe = style === 'Wireframe'
  const realistic = style === 'Realistic'
  const conceptual = style === 'Conceptual'
  const showEdges = style === 'Shaded with Edges' || conceptual || wireframe
  const unitToM = unitScaleToMeters(doc.units)

  const visibleLayerIds = useMemo(
    () => new Set(doc.layers.filter((l) => l.visible && !l.frozen).map((l) => l.id)),
    [doc.layers],
  )
  const { all: bbox, struct, wallH } = useMemo(
    () => computeMeterBounds(doc.entities, visibleLayerIds, unitToM),
    [doc.entities, visibleLayerIds, unitToM],
  )

  const cx = (bbox.minX + bbox.maxX) / 2
  const cy = (bbox.minY + bbox.maxY) / 2
  const spanW = Math.max(8, bbox.maxX - bbox.minX)
  const spanD = Math.max(6, bbox.maxY - bbox.minY)
  const stW = Math.max(2, struct.maxX - struct.minX)
  const stD = Math.max(2, struct.maxY - struct.minY)
  const stCx = (struct.minX + struct.maxX) / 2
  const stCy = (struct.minY + struct.maxY) / 2

  const brickTex = useMemo(() => (realistic ? getProceduralTexture('brick') : null), [realistic])
  const plasterTex = useMemo(() => (realistic ? getProceduralTexture('plaster') : null), [realistic])
  const grassTex = useMemo(() => (realistic ? getProceduralTexture('grass') : null), [realistic])

  const hasBuilding = doc.entities.some((e) => e.layerId === 'walls' || e.layerId === 'columns')
  const baseSlabTop = hasBuilding ? 0.08 : 0

  return (
    <group position={[-cx, 0, cy]}>
      {/* Site lawn / ground apron */}
      <mesh position={[cx, -0.09, -cy]} onClick={() => onSelect(null)} receiveShadow>
        <boxGeometry args={[spanW + 6, 0.14, spanD + 6]} />
        <meshStandardMaterial
          map={grassTex ?? undefined}
          color={realistic ? (grassTex ? '#7ea37d' : '#2d4a32') : conceptual ? '#162133' : '#181c24'}
          wireframe={wireframe}
          roughness={0.94}
          metalness={0.02}
          polygonOffset
          polygonOffsetFactor={2}
        />
        {showEdges && <Edges color="#3b4860" lineWidth={0.8} />}
      </mesh>

      {/* Architectural raised concrete plinth under building footprint */}
      {hasBuilding && (
        <mesh position={[stCx, 0.03, -stCy]} onClick={() => onSelect(null)} receiveShadow castShadow>
          <boxGeometry args={[stW + 0.55, 0.1, stD + 0.55]} />
          <meshStandardMaterial
            color={realistic ? '#6f7782' : '#334155'}
            roughness={0.88}
            metalness={0.04}
            wireframe={wireframe}
            polygonOffset
            polygonOffsetFactor={1}
          />
          {showEdges && <Edges color="#475569" />}
        </mesh>
      )}

      {doc.entities
        .filter((e) => isRenderableIn3D(e, visibleLayerIds))
        .map((e) => {
          const isSel = selectedIds.has(e.id)
          const rawColor = resolveColor(e, doc.layers)
          const mat = getBaseMaterialParams(e.material, style, rawColor, e.layerId, isSel)
          const hM = Math.max(0.02, resolveDefaultEntityHeight(e, doc.units) * unitToM)

          if (e.solid3d) {
            const spec = e.solid3d
            const solidH = (spec.kind === 'sphere' ? Math.max(0.05, (spec.radius ?? e.r ?? spec.height / 2) * 2) : Math.max(0.05, spec.height)) * unitToM
            const x = (e.type === 'rect' ? (e.x ?? 0) + (e.w ?? 0) / 2 : (e.x ?? 0)) * unitToM
            const z = -(e.type === 'rect' ? (e.y ?? 0) + (e.h ?? 0) / 2 : (e.y ?? 0)) * unitToM
            const baseZ = (spec.z ?? 0) * unitToM
            return (
              <mesh
                key={e.id}
                position={[x, baseZ + solidH / 2, z]}
                rotation={[0, e.rotation ?? 0, 0]}
                castShadow
                receiveShadow
                onClick={(ev) => {
                  ev.stopPropagation()
                  onSelect(e.id)
                }}
              >
                <SolidMeshGeometry spec={spec} scaleM={unitToM} />
                <meshStandardMaterial
                  color={mat.color}
                  wireframe={wireframe}
                  roughness={mat.roughness}
                  metalness={mat.metalness}
                  transparent={mat.transparent}
                  opacity={mat.opacity}
                />
                {showEdges && <Edges color={isSel ? '#ffffff' : wireframe ? mat.color : '#1f2937'} lineWidth={isSel ? 1.5 : 0.85} />}
              </mesh>
            )
          }

          if (e.type === 'rect') {
            const w = Math.max(0.03, Math.abs(e.w ?? 0.2) * unitToM)
            const d = Math.max(0.03, Math.abs(e.h ?? 0.2) * unitToM)
            const x = ((e.x ?? 0) + (e.w ?? 0) / 2) * unitToM
            const z = -((e.y ?? 0) + (e.h ?? 0) / 2) * unitToM

            // Room floor slabs
            if (e.layerId === 'hatch') {
              const floorKind = pickFloorTexture(e)
              const floorTex = realistic && floorKind ? getProceduralTexture(floorKind) : null
              const floorColor = isSel
                ? '#38bdf8'
                : floorTex
                  ? '#ffffff'
                  : floorKind === 'wood'
                    ? '#9c6b43'
                    : floorKind === 'marble'
                      ? '#dfd9cc'
                      : floorKind === 'gravel'
                        ? '#64707d'
                        : '#94a3b8'
              return (
                <mesh
                  key={e.id}
                  position={[x, 0.085, z]}
                  receiveShadow
                  onClick={(ev) => {
                    ev.stopPropagation()
                    onSelect(e.id)
                  }}
                >
                  <boxGeometry args={[w, 0.025, d]} />
                  <meshStandardMaterial
                    map={floorTex ?? undefined}
                    color={floorColor}
                    roughness={floorKind === 'marble' ? 0.25 : floorKind === 'tile' || floorKind === 'tile_bath' ? 0.35 : 0.8}
                    metalness={floorKind === 'marble' ? 0.08 : 0.02}
                    wireframe={wireframe}
                    polygonOffset
                    polygonOffsetFactor={-1}
                  />
                  {showEdges && <Edges color={isSel ? '#ffffff' : '#334155'} />}
                </mesh>
              )
            }

            // Brick / AAC architectural walls
            if (e.layerId === 'walls') {
              const isBrick = e.hatchPattern === 'brick'
              const wallTex = realistic ? (isBrick ? brickTex : plasterTex) : null
              return (
                <mesh
                  key={e.id}
                  position={[x, baseSlabTop + hM / 2, z]}
                  castShadow
                  receiveShadow
                  onClick={(ev) => {
                    ev.stopPropagation()
                    onSelect(e.id)
                  }}
                >
                  <boxGeometry args={[w, hM, d]} />
                  <meshStandardMaterial
                    map={wallTex ?? undefined}
                    color={
                      isSel
                        ? '#38bdf8'
                        : wallTex
                          ? isBrick
                            ? '#f0d8d2'
                            : '#f1f0ec'
                          : conceptual
                            ? '#6b85a8'
                            : '#d8dee8'
                    }
                    roughness={isBrick ? 0.88 : 0.78}
                    metalness={0.02}
                    transparent={conceptual}
                    opacity={conceptual ? 0.52 : 1}
                    wireframe={wireframe}
                  />
                  {showEdges && <Edges color={isSel ? '#ffffff' : '#1f2937'} lineWidth={isSel ? 1.4 : 0.9} />}
                </mesh>
              )
            }

            // RCC Structural Columns with architectural cap
            if (e.layerId === 'columns') {
              const colH = Math.max(wallH * 1.02, hM)
              return (
                <group key={e.id} position={[x, baseSlabTop, z]}>
                  <mesh
                    position={[0, colH / 2, 0]}
                    castShadow
                    receiveShadow
                    onClick={(ev) => {
                      ev.stopPropagation()
                      onSelect(e.id)
                    }}
                  >
                    <boxGeometry args={[w, colH, d]} />
                    <meshStandardMaterial
                      color={isSel ? '#38bdf8' : realistic ? '#8f3f3c' : '#dc2626'}
                      roughness={0.78}
                      metalness={0.05}
                      wireframe={wireframe}
                    />
                    {showEdges && <Edges color={isSel ? '#fff' : '#3f1515'} />}
                  </mesh>
                  <mesh position={[0, colH + 0.03, 0]}>
                    <boxGeometry args={[w + 0.05, 0.06, d + 0.05]} />
                    <meshStandardMaterial color={isSel ? '#38bdf8' : '#94a3b8'} roughness={0.6} wireframe={wireframe} />
                  </mesh>
                </group>
              )
            }

            // Generic 3D rects
            return (
              <mesh
                key={e.id}
                position={[x, baseSlabTop + hM / 2, z]}
                castShadow
                receiveShadow
                onClick={(ev) => {
                  ev.stopPropagation()
                  onSelect(e.id)
                }}
              >
                <boxGeometry args={[w, hM, d]} />
                <meshStandardMaterial
                  color={mat.color}
                  wireframe={wireframe}
                  roughness={mat.roughness}
                  metalness={mat.metalness}
                  transparent={mat.transparent}
                  opacity={mat.opacity}
                />
                {showEdges && <Edges color={isSel ? '#ffffff' : wireframe ? mat.color : '#1f2937'} />}
              </mesh>
            )
          }

          if (e.type === 'circle') {
            const r = Math.max(0.04, (e.r ?? 0.5) * unitToM)
            return (
              <mesh
                key={e.id}
                position={[(e.x ?? 0) * unitToM, baseSlabTop + Math.max(0.05, hM) / 2, -(e.y ?? 0) * unitToM]}
                castShadow
                onClick={(ev) => {
                  ev.stopPropagation()
                  onSelect(e.id)
                }}
              >
                <cylinderGeometry args={[r, r, Math.max(0.08, hM), 24]} />
                <meshStandardMaterial color={mat.color} wireframe={wireframe} roughness={mat.roughness} metalness={mat.metalness} />
                {showEdges && <Edges color={isSel ? '#fff' : '#334155'} />}
              </mesh>
            )
          }

          if (e.type === 'block') {
            return (
              <CadBlock3D
                key={e.id}
                name={e.blockName ?? ''}
                position={[(e.x ?? 0) * unitToM, baseSlabTop, -(e.y ?? 0) * unitToM]}
                rotationY={e.rotation ?? 0}
                scaleM={(e.scale ?? 1) * unitToM}
                wallHeightM={wallH}
                selected={isSel}
                wireframe={wireframe}
                showEdges={showEdges}
                fallbackColor={mat.color}
                onSelect={() => onSelect(e.id)}
              />
            )
          }

          if (e.type === 'line') {
            const x1 = (e.x ?? 0) * unitToM
            const y1 = (e.y ?? 0) * unitToM
            const x2 = (e.x2 ?? e.x ?? 0) * unitToM
            const y2 = (e.y2 ?? e.y ?? 0) * unitToM
            const len = Math.hypot(x2 - x1, y2 - y1)
            const ang = Math.atan2(y2 - y1, x2 - x1)
            const isMep = e.layerId === 'electrical' || e.layerId === 'plumbing' || e.layerId === 'hvac'
            const thick = isMep ? 0.035 : 0.1
            const elevY = e.layerId === 'electrical' ? wallH - 0.15 : e.layerId === 'plumbing' ? 0.04 : baseSlabTop + hM / 2
            return (
              <mesh
                key={e.id}
                position={[(x1 + x2) / 2, elevY, -((y1 + y2) / 2)]}
                rotation={[0, ang, 0]}
                onClick={(ev) => {
                  ev.stopPropagation()
                  onSelect(e.id)
                }}
              >
                <boxGeometry args={[Math.max(0.03, len), isMep ? 0.035 : Math.max(0.04, hM), thick]} />
                <meshStandardMaterial color={mat.color} wireframe={wireframe} />
              </mesh>
            )
          }

          if (e.type === 'arc') {
            const cxA = (e.x ?? 0) * unitToM
            const cyA = (e.y ?? 0) * unitToM
            const r = Math.max(0.04, (e.r ?? 1) * unitToM)
            const sa = e.startAngle ?? 0
            const ea = e.endAngle ?? Math.PI / 2
            const tau = Math.PI * 2
            const span = (((ea - sa) % tau) + tau) % tau || tau
            const segs = Math.max(8, Math.min(36, Math.ceil((span / Math.PI) * 16)))
            return (
              <group key={e.id}>
                {Array.from({ length: segs }, (_, idx) => {
                  const a0 = sa + (span * idx) / segs
                  const a1 = sa + (span * (idx + 1)) / segs
                  const x1 = cxA + r * Math.cos(a0)
                  const y1 = cyA + r * Math.sin(a0)
                  const x2 = cxA + r * Math.cos(a1)
                  const y2 = cyA + r * Math.sin(a1)
                  const len = Math.hypot(x2 - x1, y2 - y1)
                  const ang = Math.atan2(y2 - y1, x2 - x1)
                  return (
                    <mesh
                      key={idx}
                      position={[(x1 + x2) / 2, baseSlabTop + hM / 2, -((y1 + y2) / 2)]}
                      rotation={[0, ang, 0]}
                      onClick={(ev) => {
                        ev.stopPropagation()
                        onSelect(e.id)
                      }}
                    >
                      <boxGeometry args={[Math.max(0.03, len + 0.02), Math.max(0.04, hM), 0.1]} />
                      <meshStandardMaterial color={mat.color} wireframe={wireframe} />
                    </mesh>
                  )
                })}
              </group>
            )
          }

          if ((e.type === 'polyline' || e.type === 'polygon' || e.type === 'spline') && e.points && e.points.length >= 2) {
            const pts = e.points
            const isMep = e.layerId === 'electrical' || e.layerId === 'plumbing' || e.layerId === 'hvac'
            const elevY = e.layerId === 'electrical' ? baseSlabTop + wallH - 0.14 : e.layerId === 'plumbing' ? 0.05 : baseSlabTop + hM / 2
            const barH = isMep ? 0.03 : Math.max(0.04, hM)
            const barD = isMep ? 0.03 : 0.1
            const count = e.closed || e.type === 'polygon' ? pts.length : pts.length - 1
            return (
              <group key={e.id}>
                {Array.from({ length: count }, (_, idx) => {
                  const p1 = pts[idx]
                  const p2 = pts[(idx + 1) % pts.length]
                  const x1 = p1.x * unitToM
                  const y1 = p1.y * unitToM
                  const x2 = p2.x * unitToM
                  const y2 = p2.y * unitToM
                  const len = Math.hypot(x2 - x1, y2 - y1)
                  const ang = Math.atan2(y2 - y1, x2 - x1)
                  return (
                    <mesh
                      key={idx}
                      position={[(x1 + x2) / 2, elevY, -((y1 + y2) / 2)]}
                      rotation={[0, ang, 0]}
                      onClick={(ev) => {
                        ev.stopPropagation()
                        onSelect(e.id)
                      }}
                    >
                      <boxGeometry args={[Math.max(0.03, len + 0.015), barH, barD]} />
                      <meshStandardMaterial
                        color={isMep ? rawColor : mat.color}
                        transparent={isMep && !conceptual}
                        opacity={isMep && !conceptual ? 0.55 : 1}
                        wireframe={wireframe}
                      />
                    </mesh>
                  )
                })}
              </group>
            )
          }

          return null
        })}

      {/* Optional Modern Flat Terrace Roof Slab + Parapet Wall */}
      {showRoof && hasBuilding && (
        <group position={[stCx, baseSlabTop + wallH + 0.16, -stCy]}>
          <mesh castShadow receiveShadow>
            <boxGeometry args={[stW + 0.5, 0.18, stD + 0.5]} />
            <meshStandardMaterial color={realistic ? '#e5e7eb' : '#94a3b8'} roughness={0.72} wireframe={wireframe} />
            {showEdges && <Edges color="#334155" />}
          </mesh>
          {/* Perimeter parapet */}
          {[
            { pos: [0, 0.36, (stD + 0.5) / 2 - 0.09] as [number, number, number], size: [stW + 0.5, 0.56, 0.18] as [number, number, number] },
            { pos: [0, 0.36, -(stD + 0.5) / 2 + 0.09] as [number, number, number], size: [stW + 0.5, 0.56, 0.18] as [number, number, number] },
            { pos: [(stW + 0.5) / 2 - 0.09, 0.36, 0] as [number, number, number], size: [0.18, 0.56, stD + 0.14] as [number, number, number] },
            { pos: [-(stW + 0.5) / 2 + 0.09, 0.36, 0] as [number, number, number], size: [0.18, 0.56, stD + 0.14] as [number, number, number] },
          ].map((p, idx) => (
            <mesh key={idx} position={p.pos} castShadow receiveShadow>
              <boxGeometry args={p.size} />
              <meshStandardMaterial color={realistic ? '#cbd5e1' : '#64748b'} roughness={0.78} wireframe={wireframe} />
              {showEdges && <Edges color="#334155" />}
            </mesh>
          ))}
        </group>
      )}
    </group>
  )
}

function CameraController({ span, bg, preset, nonce }: { span: number; bg: string; preset: CamPreset; nonce: number }) {
  const { camera, scene, gl, invalidate, controls, size } = useThree()
  useEffect(() => {
    if (size.width <= 0 || size.height <= 0) return
    const aspect = size.width / Math.max(1, size.height)
    const aspectFit = aspect < 1.15 ? 1.38 : aspect < 1.45 ? 1.12 : 1.0
    const dist = Math.max(span * 1.4 * aspectFit, 11)
    if (preset === 'top') {
      camera.position.set(0, dist * 1.35, 0.01)
    } else if (preset === 'front') {
      camera.position.set(0, Math.max(2.6, dist * 0.25), dist * 1.25)
    } else {
      camera.position.set(dist * 0.68, dist * 0.62, dist * 0.84)
    }
    camera.near = 0.1
    camera.far = Math.max(180, span * 12)
    camera.updateProjectionMatrix()
    if (controls && 'target' in controls) {
      const target = (controls as { target: { set: (x: number, y: number, z: number) => void }; update?: () => void }).target
      target.set(0, 1.1, 0)
      ;(controls as { update?: () => void }).update?.()
    } else {
      camera.lookAt(0, 1.1, 0)
    }
    scene.background = new Color(bg)
    const raf = requestAnimationFrame(() => {
      gl.render(scene, camera)
      invalidate()
    })
    return () => cancelAnimationFrame(raf)
  }, [span, bg, preset, nonce, camera, scene, gl, invalidate, controls, size.width, size.height])

  useEffect(() => {
    scene.background = new Color(bg)
    invalidate()
  }, [bg, scene, invalidate])
  return null
}

export default function CadViewport3D({ doc, selectedIds, onSelect, defaultSplitStyle }: Props) {
  const [localStyle, setLocalStyle] = useState<VisualStyle | null>(defaultSplitStyle ?? null)
  const [preset, setPreset] = useState<CamPreset>('iso')
  const [camNonce, setCamNonce] = useState(0)
  const [showRoof, setShowRoof] = useState(false)
  const [contextLost, setContextLost] = useState(false)
  const [mountKey, setMountKey] = useState(0)
  const cleanupCtxRef = useRef<(() => void) | null>(null)

  const style: VisualStyle = localStyle ?? (doc.visualStyle === '2D Wireframe' ? 'Realistic' : doc.visualStyle)
  const unitToM = unitScaleToMeters(doc.units)
  const visibleLayerIds = useMemo(
    () => new Set(doc.layers.filter((l) => l.visible && !l.frozen).map((l) => l.id)),
    [doc.layers],
  )
  const { all: bbox } = useMemo(
    () => computeMeterBounds(doc.entities, visibleLayerIds, unitToM),
    [doc.entities, visibleLayerIds, unitToM],
  )
  const maxSpan = Math.max(8, bbox.maxX - bbox.minX, bbox.maxY - bbox.minY)
  const initDist = Math.max(maxSpan * 1.4, 10)
  const shadowExtent = Math.max(12, maxSpan * 0.9)
  const bg = style === 'Realistic' ? '#131924' : style === 'Conceptual' ? '#0f1624' : '#0d1016'

  const handleRetry = useCallback(() => {
    cleanupCtxRef.current?.()
    cleanupCtxRef.current = null
    setContextLost(false)
    setMountKey((k) => k + 1)
  }, [])

  useEffect(() => () => {
    cleanupCtxRef.current?.()
    cleanupCtxRef.current = null
  }, [])

  const pillBtn = (active: boolean, label: string, onClick: () => void, title?: string) => (
    <button
      key={label}
      type="button"
      title={title ?? label}
      onClick={onClick}
      className={`rounded px-1.5 py-0.5 text-[9px] font-medium transition ${
        active ? 'bg-[#2563eb] text-white' : 'text-[#cbd5e1] hover:bg-[#1e293b] hover:text-white'
      }`}
    >
      {label}
    </button>
  )

  return (
    <div className="relative h-full w-full min-h-0 min-w-0 overflow-hidden bg-[#0d1016]">
      <SceneBoundary onRetry={handleRetry}>
        {contextLost ? (
          <div className="grid h-full place-items-center p-4 text-center text-xs text-[#94a3b8]">
            <div className="flex flex-col items-center gap-2">
              <span>WebGL context paused — recovering GPU view...</span>
              <button
                type="button"
                onClick={handleRetry}
                className="rounded border border-[#3b82f6]/50 bg-[#1e3a5f] px-3 py-1 text-[11px] text-white"
              >
                Reload 3D View
              </button>
            </div>
          </div>
        ) : (
          <Canvas
            key={mountKey}
            shadows
            dpr={[1, 1.75]}
            camera={{ position: [initDist * 0.68, initDist * 0.62, initDist * 0.84], fov: 38, near: 0.1, far: Math.max(180, maxSpan * 12) }}
            gl={{ antialias: true, powerPreference: 'high-performance', preserveDrawingBuffer: true }}
            onCreated={({ scene, camera, gl }) => {
              cleanupCtxRef.current?.()
              const el = gl.domElement
              const onLost = (ev: Event) => {
                ev.preventDefault()
                setContextLost(true)
              }
              const onRestored = () => setContextLost(false)
              el.addEventListener('webglcontextlost', onLost, false)
              el.addEventListener('webglcontextrestored', onRestored, false)
              cleanupCtxRef.current = () => {
                el.removeEventListener('webglcontextlost', onLost, false)
                el.removeEventListener('webglcontextrestored', onRestored, false)
              }
              scene.background = new Color(bg)
              camera.lookAt(0, 1.1, 0)
              gl.render(scene, camera)
            }}
          >
            <CameraController span={maxSpan} bg={bg} preset={preset} nonce={camNonce} />
            <fog attach="fog" args={[bg, maxSpan * 2.8, maxSpan * 7.5]} />
            <ambientLight intensity={style === 'Realistic' ? 0.65 : 0.85} />
            <hemisphereLight args={['#f8fafc', '#1e293b', style === 'Realistic' ? 0.85 : 0.65]} />
            <directionalLight
              position={[maxSpan * 0.9, maxSpan * 1.25, maxSpan * 0.75]}
              intensity={style === 'Realistic' ? 1.85 : 1.15}
              color="#fff8eb"
              castShadow
              shadow-mapSize={[1024, 1024]}
              shadow-bias={-0.0005}
              shadow-normalBias={0.03}
              shadow-camera-near={1}
              shadow-camera-far={maxSpan * 5}
              shadow-camera-left={-shadowExtent}
              shadow-camera-right={shadowExtent}
              shadow-camera-top={shadowExtent}
              shadow-camera-bottom={-shadowExtent}
            />
            <directionalLight position={[-maxSpan * 0.7, maxSpan * 0.6, -maxSpan * 0.6]} intensity={0.45} color="#93c5fd" />

            <ExtrudedDoc doc={doc} style={style} selectedIds={selectedIds} showRoof={showRoof} onSelect={onSelect} />

            <Grid
              position={[0, -0.17, 0]}
              args={[Math.max(60, maxSpan * 3), Math.max(60, maxSpan * 3)]}
              cellSize={1}
              cellThickness={0.45}
              cellColor="#1e2433"
              sectionSize={5}
              sectionThickness={0.85}
              sectionColor="#2d3748"
              fadeDistance={Math.max(50, maxSpan * 3)}
              infiniteGrid
            />
            <OrbitControls makeDefault enableDamping dampingFactor={0.08} maxPolarAngle={Math.PI / 2 - 0.03} minDistance={2} maxDistance={maxSpan * 4} />
          </Canvas>
        )}
      </SceneBoundary>

      {/* Non-intrusive bottom-left 3D controls bar */}
      <div className="pointer-events-auto absolute bottom-2 left-2 z-10 flex flex-wrap items-center gap-0.5 rounded-md border border-[#2d374c] bg-[#0b1019]/88 px-1 py-0.5 backdrop-blur-sm">
        {pillBtn(style === 'Realistic', 'Real', () => setLocalStyle('Realistic'), 'Realistic textured 3D')}
        {pillBtn(style === 'Shaded with Edges', 'Edges', () => setLocalStyle('Shaded with Edges'), 'CAD shaded with edges')}
        {pillBtn(style === 'Conceptual', 'X-Ray', () => setLocalStyle('Conceptual'), 'Translucent walls X-Ray')}
        <span className="mx-0.5 h-3 w-px bg-[#2d374c]" />
        {pillBtn(preset === 'iso', 'Iso', () => { setPreset('iso'); setCamNonce((n) => n + 1) }, 'Isometric view')}
        {pillBtn(preset === 'top', 'Top', () => { setPreset('top'); setCamNonce((n) => n + 1) }, 'Top plan view')}
        {pillBtn(preset === 'front', 'Front', () => { setPreset('front'); setCamNonce((n) => n + 1) }, 'Front elevation')}
        <span className="mx-0.5 h-3 w-px bg-[#2d374c]" />
        {pillBtn(showRoof, showRoof ? 'Roof On' : 'Roof', () => setShowRoof((v) => !v), 'Toggle terrace roof & parapet')}
      </div>
    </div>
  )
}
