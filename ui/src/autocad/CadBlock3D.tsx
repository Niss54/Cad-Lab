import { Edges } from '@react-three/drei'

export const SKIP_3D_BLOCKS = new Set([
  'NorthArrow',
  'Level',
  'Section',
  'Detail',
  'GridBubble',
  'DoorTag',
  'WindowTag',
  'SwitchBoard',
  'Socket5A',
  'Socket15A',
  'ACPoint',
])

interface Block3DProps {
  name: string
  position: [number, number, number]
  rotationY: number
  scaleM: number // local meter multiplier (1 = native meter size)
  wallHeightM: number
  selected: boolean
  wireframe: boolean
  showEdges: boolean
  fallbackColor: string
  onSelect: () => void
}

function Mat({
  color,
  roughness = 0.65,
  metalness = 0.05,
  transparent = false,
  opacity = 1,
  emissive,
  emissiveIntensity = 0,
  wireframe,
  selected,
}: {
  color: string
  roughness?: number
  metalness?: number
  transparent?: boolean
  opacity?: number
  emissive?: string
  emissiveIntensity?: number
  wireframe: boolean
  selected: boolean
}) {
  return (
    <meshStandardMaterial
      color={selected ? '#38bdf8' : color}
      roughness={roughness}
      metalness={metalness}
      transparent={transparent}
      opacity={opacity}
      emissive={emissive ?? '#000000'}
      emissiveIntensity={emissive ? emissiveIntensity : 0}
      wireframe={wireframe}
    />
  )
}

/**
 * Multi-part realistic architectural 3D models in local meter space (y = 0 is floor top).
 * Uses clean primitives (zero external GLTF/CDN fetches) so Electron .exe and web stay 100% offline.
 */
export function CadBlock3D({
  name,
  position,
  rotationY,
  scaleM,
  wallHeightM,
  selected,
  wireframe,
  showEdges,
  fallbackColor,
  onSelect,
}: Block3DProps) {
  if (SKIP_3D_BLOCKS.has(name)) return null

  const click = (ev: { stopPropagation: () => void }) => {
    ev.stopPropagation()
    onSelect()
  }
  const edgeColor = selected ? '#ffffff' : '#1e293b'
  const wallH = Math.max(2.4, wallHeightM)
  const sc = Math.max(0.1, scaleM)

  const wrap = (children: React.ReactNode, uniformScale = true) => (
    <group
      position={position}
      rotation={[0, rotationY, 0]}
      scale={uniformScale ? [sc, sc, sc] : [sc, 1, sc]}
      onClick={click}
    >
      {children}
    </group>
  )

  if (name === 'Door' || name === 'DoubleDoor') {
    const isDouble = name === 'DoubleDoor'
    const dw = isDouble ? 1.2 : 0.9
    const dh = 2.1
    const frameD = 0.28 / sc
    return wrap(
      <group>
        {/* Outer walnut frame */}
        <mesh position={[-dw / 2 - 0.03, dh / 2, 0]} castShadow>
          <boxGeometry args={[0.06, dh, frameD]} />
          <Mat color="#4a2c1b" roughness={0.6} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[dw / 2 + 0.03, dh / 2, 0]} castShadow>
          <boxGeometry args={[0.06, dh, frameD]} />
          <Mat color="#4a2c1b" roughness={0.6} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0, dh + 0.03, 0]} castShadow>
          <boxGeometry args={[dw + 0.12, 0.06, frameD]} />
          <Mat color="#4a2c1b" roughness={0.6} wireframe={wireframe} selected={selected} />
        </mesh>
        {/* Door leaf(s) slightly proud & ajar for architectural depth */}
        {isDouble ? (
          <>
            <group position={[-dw / 2, 0, 0]} rotation={[0, 0.22, 0]}>
              <mesh position={[dw / 4, dh / 2, 0]} castShadow receiveShadow>
                <boxGeometry args={[dw / 2 - 0.01, dh - 0.02, 0.05]} />
                <Mat color="#8b5a34" roughness={0.55} wireframe={wireframe} selected={selected} />
                {showEdges && <Edges color={edgeColor} />}
              </mesh>
              <mesh position={[dw / 2 - 0.08, 1.0, 0.04]}>
                <boxGeometry args={[0.03, 0.12, 0.03]} />
                <Mat color="#d4af37" metalness={0.85} roughness={0.25} wireframe={wireframe} selected={selected} />
              </mesh>
            </group>
            <group position={[dw / 2, 0, 0]} rotation={[0, -0.22, 0]}>
              <mesh position={[-dw / 4, dh / 2, 0]} castShadow receiveShadow>
                <boxGeometry args={[dw / 2 - 0.01, dh - 0.02, 0.05]} />
                <Mat color="#8b5a34" roughness={0.55} wireframe={wireframe} selected={selected} />
                {showEdges && <Edges color={edgeColor} />}
              </mesh>
              <mesh position={[-dw / 2 + 0.08, 1.0, 0.04]}>
                <boxGeometry args={[0.03, 0.12, 0.03]} />
                <Mat color="#d4af37" metalness={0.85} roughness={0.25} wireframe={wireframe} selected={selected} />
              </mesh>
            </group>
          </>
        ) : (
          <group position={[-dw / 2, 0, 0]} rotation={[0, 0.28, 0]}>
            <mesh position={[dw / 2, dh / 2, 0]} castShadow receiveShadow>
              <boxGeometry args={[dw - 0.02, dh - 0.02, 0.05]} />
              <Mat color="#96613a" roughness={0.58} wireframe={wireframe} selected={selected} />
              {showEdges && <Edges color={edgeColor} />}
            </mesh>
            {/* Brass handle */}
            <mesh position={[dw - 0.1, 1.0, 0.045]}>
              <boxGeometry args={[0.1, 0.025, 0.04]} />
              <Mat color="#e5c158" metalness={0.85} roughness={0.25} wireframe={wireframe} selected={selected} />
            </mesh>
          </group>
        )}
      </group>,
      false,
    )
  }

  if (name === 'SlidingDoor') {
    const dw = 1.8
    const dh = 2.1
    const fd = 0.28 / sc
    return wrap(
      <group>
        <mesh position={[0, dh / 2, 0]}>
          <boxGeometry args={[dw, dh, fd]} />
          <Mat color="#334155" roughness={0.35} metalness={0.7} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0, dh / 2, 0]}>
          <boxGeometry args={[dw - 0.12, dh - 0.12, fd + 0.02]} />
          <Mat color="#7dd3fc" roughness={0.08} metalness={0.2} transparent opacity={0.45} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0, dh / 2, 0]}>
          <boxGeometry args={[0.045, dh - 0.06, fd + 0.03]} />
          <Mat color="#1e293b" metalness={0.75} roughness={0.3} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
      false,
    )
  }

  if (name === 'Window') {
    const ww = 1.5
    const wh = 1.2
    const sillY = 0.95
    const fd = 0.30 / sc
    return wrap(
      <group>
        {/* Outer frame */}
        <mesh position={[0, sillY + wh / 2, 0]} castShadow>
          <boxGeometry args={[ww, wh, fd]} />
          <Mat color="#334155" roughness={0.4} metalness={0.65} wireframe={wireframe} selected={selected} />
          {showEdges && <Edges color={edgeColor} />}
        </mesh>
        {/* Glazed pane proud of frame so it catches light on both sides */}
        <mesh position={[0, sillY + wh / 2, 0]}>
          <boxGeometry args={[ww - 0.14, wh - 0.14, fd + 0.02]} />
          <Mat color="#7dd3fc" roughness={0.08} metalness={0.3} transparent opacity={0.58} wireframe={wireframe} selected={selected} />
        </mesh>
        {/* Center vertical & horizontal mullions */}
        <mesh position={[0, sillY + wh / 2, 0]}>
          <boxGeometry args={[0.045, wh - 0.06, fd + 0.035]} />
          <Mat color="#e2e8f0" roughness={0.3} metalness={0.5} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0, sillY + wh * 0.55, 0]}>
          <boxGeometry args={[ww - 0.08, 0.035, fd + 0.035]} />
          <Mat color="#e2e8f0" roughness={0.3} metalness={0.5} wireframe={wireframe} selected={selected} />
        </mesh>
        {/* Projecting stone sill ledge */}
        <mesh position={[0, sillY - 0.03, 0]} castShadow>
          <boxGeometry args={[ww + 0.14, 0.06, fd + 0.14]} />
          <Mat color="#cbd5e1" roughness={0.78} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
      false,
    )
  }

  if (name === 'Ventilator') {
    const fd = 0.30 / sc
    return wrap(
      <group>
        <mesh position={[0, 2.2, 0]}>
          <boxGeometry args={[0.75, 0.55, fd]} />
          <Mat color="#334155" metalness={0.6} roughness={0.35} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0, 2.2, 0]}>
          <boxGeometry args={[0.63, 0.43, fd + 0.02]} />
          <Mat color="#bae6fd" transparent opacity={0.55} roughness={0.25} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
      false,
    )
  }

  if (name === 'Bed' || name === 'SingleBed') {
    const bw = name === 'Bed' ? 1.8 : 1.05
    const bl = 2.0
    return wrap(
      <group>
        {/* Wooden base frame */}
        <mesh position={[0, 0.14, 0]} castShadow receiveShadow>
          <boxGeometry args={[bw, 0.28, bl]} />
          <Mat color="#5c3a21" roughness={0.6} wireframe={wireframe} selected={selected} />
          {showEdges && <Edges color={edgeColor} />}
        </mesh>
        {/* Headboard */}
        <mesh position={[0, 0.55, -bl / 2 + 0.06]} castShadow>
          <boxGeometry args={[bw + 0.06, 0.9, 0.1]} />
          <Mat color="#472b17" roughness={0.55} wireframe={wireframe} selected={selected} />
        </mesh>
        {/* White mattress */}
        <mesh position={[0, 0.37, 0.02]} castShadow receiveShadow>
          <boxGeometry args={[bw - 0.08, 0.2, bl - 0.12]} />
          <Mat color="#f1f5f9" roughness={0.85} wireframe={wireframe} selected={selected} />
        </mesh>
        {/* Duvet / comforter */}
        <mesh position={[0, 0.43, 0.26]} castShadow receiveShadow>
          <boxGeometry args={[bw - 0.04, 0.16, bl * 0.64]} />
          <Mat color={name === 'Bed' ? '#2c4c7c' : '#3a6b6e'} roughness={0.9} wireframe={wireframe} selected={selected} />
        </mesh>
        {/* Pillows */}
        {name === 'Bed' ? (
          <>
            <mesh position={[-bw * 0.24, 0.52, -bl * 0.32]} castShadow>
              <boxGeometry args={[0.58, 0.12, 0.38]} />
              <Mat color="#e2e8f0" roughness={0.88} wireframe={wireframe} selected={selected} />
            </mesh>
            <mesh position={[bw * 0.24, 0.52, -bl * 0.32]} castShadow>
              <boxGeometry args={[0.58, 0.12, 0.38]} />
              <Mat color="#e2e8f0" roughness={0.88} wireframe={wireframe} selected={selected} />
            </mesh>
          </>
        ) : (
          <mesh position={[0, 0.52, -bl * 0.32]} castShadow>
            <boxGeometry args={[0.58, 0.12, 0.38]} />
            <Mat color="#e2e8f0" roughness={0.88} wireframe={wireframe} selected={selected} />
          </mesh>
        )}
      </group>,
    )
  }

  if (name === 'Sofa' || name === 'L_Sofa') {
    const sw = name === 'L_Sofa' ? 2.4 : 2.1
    return wrap(
      <group>
        {/* Seat base */}
        <mesh position={[0, 0.22, 0]} castShadow receiveShadow>
          <boxGeometry args={[sw, 0.34, 0.85]} />
          <Mat color="#475569" roughness={0.85} wireframe={wireframe} selected={selected} />
          {showEdges && <Edges color={edgeColor} />}
        </mesh>
        {/* Backrest */}
        <mesh position={[0, 0.56, -0.34]} castShadow>
          <boxGeometry args={[sw, 0.52, 0.18]} />
          <Mat color="#3b485b" roughness={0.86} wireframe={wireframe} selected={selected} />
        </mesh>
        {/* Armrests */}
        <mesh position={[-sw / 2 + 0.09, 0.42, 0]} castShadow>
          <boxGeometry args={[0.18, 0.36, 0.85]} />
          <Mat color="#334155" roughness={0.85} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[sw / 2 - 0.09, 0.42, 0]} castShadow>
          <boxGeometry args={[0.18, 0.36, 0.85]} />
          <Mat color="#334155" roughness={0.85} wireframe={wireframe} selected={selected} />
        </mesh>
        {/* Cushion accents */}
        <mesh position={[-sw * 0.25, 0.43, 0.06]}>
          <boxGeometry args={[sw * 0.38, 0.1, 0.62]} />
          <Mat color="#64748b" roughness={0.88} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[sw * 0.25, 0.43, 0.06]}>
          <boxGeometry args={[sw * 0.38, 0.1, 0.62]} />
          <Mat color="#64748b" roughness={0.88} wireframe={wireframe} selected={selected} />
        </mesh>
        {name === 'L_Sofa' && (
          <mesh position={[sw / 2 - 0.42, 0.24, 0.72]} castShadow receiveShadow>
            <boxGeometry args={[0.84, 0.38, 0.75]} />
            <Mat color="#475569" roughness={0.85} wireframe={wireframe} selected={selected} />
          </mesh>
        )}
        {/* Throw pillow */}
        <mesh position={[-sw / 2 + 0.32, 0.56, -0.18]} rotation={[0.25, 0.2, 0]}>
          <boxGeometry args={[0.28, 0.26, 0.1]} />
          <Mat color="#d97706" roughness={0.9} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  if (name === 'Table' || name === 'Dining6') {
    const tw = name === 'Dining6' ? 1.9 : 1.5
    const td = 0.95
    const chairXs = name === 'Dining6' ? [-0.62, 0, 0.62] : [-0.45, 0.45]
    return wrap(
      <group>
        <mesh position={[0, 0.75, 0]} castShadow receiveShadow>
          <boxGeometry args={[tw, 0.06, td]} />
          <Mat color="#8c5a32" roughness={0.48} wireframe={wireframe} selected={selected} />
          {showEdges && <Edges color={edgeColor} />}
        </mesh>
        {([[-tw / 2 + 0.1, -td / 2 + 0.1], [tw / 2 - 0.1, -td / 2 + 0.1], [-tw / 2 + 0.1, td / 2 - 0.1], [tw / 2 - 0.1, td / 2 - 0.1]] as [number, number][]).map(([lx, lz], i) => (
          <mesh key={i} position={[lx, 0.37, lz]} castShadow>
            <boxGeometry args={[0.07, 0.74, 0.07]} />
            <Mat color="#5c3a21" roughness={0.6} wireframe={wireframe} selected={selected} />
          </mesh>
        ))}
        {chairXs.map((cx, i) => (
          <group key={`c${i}`}>
            <mesh position={[cx, 0.44, td / 2 + 0.28]} castShadow>
              <boxGeometry args={[0.42, 0.06, 0.4]} />
              <Mat color="#334155" roughness={0.75} wireframe={wireframe} selected={selected} />
            </mesh>
            <mesh position={[cx, 0.68, td / 2 + 0.46]} castShadow>
              <boxGeometry args={[0.42, 0.44, 0.05]} />
              <Mat color="#475569" roughness={0.75} wireframe={wireframe} selected={selected} />
            </mesh>
            <mesh position={[cx, 0.44, -td / 2 - 0.28]} castShadow>
              <boxGeometry args={[0.42, 0.06, 0.4]} />
              <Mat color="#334155" roughness={0.75} wireframe={wireframe} selected={selected} />
            </mesh>
            <mesh position={[cx, 0.68, -td / 2 - 0.46]} castShadow>
              <boxGeometry args={[0.42, 0.44, 0.05]} />
              <Mat color="#475569" roughness={0.75} wireframe={wireframe} selected={selected} />
            </mesh>
          </group>
        ))}
      </group>,
    )
  }

  if (name === 'CoffeeTable') {
    return wrap(
      <group>
        <mesh position={[0, 0.38, 0]} castShadow>
          <boxGeometry args={[1.05, 0.05, 0.56]} />
          <Mat color="#cbd5e1" roughness={0.18} metalness={0.35} transparent opacity={0.75} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0, 0.18, 0]}>
          <boxGeometry args={[0.92, 0.32, 0.44]} />
          <Mat color="#472b17" roughness={0.62} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  if (name === 'TVUnit') {
    return wrap(
      <group>
        <mesh position={[0, 0.24, 0]} castShadow receiveShadow>
          <boxGeometry args={[1.6, 0.48, 0.38]} />
          <Mat color="#5c3a21" roughness={0.55} wireframe={wireframe} selected={selected} />
          {showEdges && <Edges color={edgeColor} />}
        </mesh>
        {/* Flat-screen TV */}
        <mesh position={[0, 1.05, -0.06]} castShadow>
          <boxGeometry args={[1.35, 0.78, 0.05]} />
          <Mat color="#0b0f17" roughness={0.15} metalness={0.4} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0, 1.05, -0.032]}>
          <boxGeometry args={[1.28, 0.72, 0.01]} />
          <Mat color="#1e293b" roughness={0.1} metalness={0.5} emissive="#0f2b4c" emissiveIntensity={0.3} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  if (name === 'Wardrobe') {
    return wrap(
      <group>
        <mesh position={[0, 1.05, 0]} castShadow receiveShadow>
          <boxGeometry args={[1.6, 2.1, 0.56]} />
          <Mat color="#7c5030" roughness={0.58} wireframe={wireframe} selected={selected} />
          {showEdges && <Edges color={edgeColor} />}
        </mesh>
        <mesh position={[-0.04, 1.05, 0.29]}>
          <boxGeometry args={[0.025, 0.32, 0.025]} />
          <Mat color="#cbd5e1" metalness={0.85} roughness={0.25} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0.04, 1.05, 0.29]}>
          <boxGeometry args={[0.025, 0.32, 0.025]} />
          <Mat color="#cbd5e1" metalness={0.85} roughness={0.25} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  if (name === 'StudyDesk') {
    return wrap(
      <group>
        <mesh position={[0, 0.74, 0]} castShadow>
          <boxGeometry args={[1.2, 0.05, 0.6]} />
          <Mat color="#9c6b43" roughness={0.5} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[-0.56, 0.37, 0]}>
          <boxGeometry args={[0.05, 0.74, 0.56]} />
          <Mat color="#334155" roughness={0.6} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0.56, 0.37, 0]}>
          <boxGeometry args={[0.05, 0.74, 0.56]} />
          <Mat color="#334155" roughness={0.6} wireframe={wireframe} selected={selected} />
        </mesh>
        {/* Monitor */}
        <mesh position={[0, 1.02, -0.14]} castShadow>
          <boxGeometry args={[0.56, 0.34, 0.03]} />
          <Mat color="#0f172a" roughness={0.2} metalness={0.4} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  if (name === 'KitchenCounter') {
    return wrap(
      <group>
        <mesh position={[0, 0.42, 0]} castShadow receiveShadow>
          <boxGeometry args={[2.35, 0.84, 0.6]} />
          <Mat color="#cbd5e1" roughness={0.5} wireframe={wireframe} selected={selected} />
          {showEdges && <Edges color={edgeColor} />}
        </mesh>
        {/* Dark granite countertop */}
        <mesh position={[0, 0.86, 0]} castShadow receiveShadow>
          <boxGeometry args={[2.4, 0.05, 0.64]} />
          <Mat color="#1f2937" roughness={0.2} metalness={0.25} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  if (name === 'Stove') {
    return wrap(
      <group>
        <mesh position={[0, 0.9, 0]}>
          <boxGeometry args={[0.72, 0.04, 0.5]} />
          <Mat color="#111827" roughness={0.25} metalness={0.6} wireframe={wireframe} selected={selected} />
        </mesh>
        {([[-0.18, -0.11], [0.18, -0.11], [-0.18, 0.11], [0.18, 0.11]] as [number, number][]).map(([bx, bz], i) => (
          <mesh key={i} position={[bx, 0.935, bz]}>
            <cylinderGeometry args={[0.065, 0.075, 0.025, 16]} />
            <Mat color="#475569" metalness={0.8} roughness={0.3} wireframe={wireframe} selected={selected} />
          </mesh>
        ))}
      </group>,
    )
  }

  if (name === 'Sink') {
    return wrap(
      <group>
        <mesh position={[0, 0.89, 0]}>
          <boxGeometry args={[0.78, 0.04, 0.46]} />
          <Mat color="#cbd5e1" metalness={0.85} roughness={0.22} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0, 1.03, -0.16]}>
          <cylinderGeometry args={[0.018, 0.022, 0.24, 12]} />
          <Mat color="#e2e8f0" metalness={0.9} roughness={0.15} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  if (name === 'Chimney') {
    return wrap(
      <group>
        <mesh position={[0, 1.62, 0]} castShadow>
          <boxGeometry args={[0.75, 0.14, 0.5]} />
          <Mat color="#94a3b8" metalness={0.82} roughness={0.25} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0, 2.08, -0.06]} castShadow>
          <boxGeometry args={[0.32, 0.8, 0.26]} />
          <Mat color="#cbd5e1" metalness={0.8} roughness={0.25} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  if (name === 'Fridge') {
    return wrap(
      <group>
        <mesh position={[0, 0.9, 0]} castShadow receiveShadow>
          <boxGeometry args={[0.74, 1.8, 0.68]} />
          <Mat color="#cbd5e1" metalness={0.55} roughness={0.28} wireframe={wireframe} selected={selected} />
          {showEdges && <Edges color={edgeColor} />}
        </mesh>
        <mesh position={[0, 1.18, 0.345]}>
          <boxGeometry args={[0.72, 0.02, 0.02]} />
          <Mat color="#334155" wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0.26, 0.86, 0.36]}>
          <boxGeometry args={[0.03, 0.42, 0.04]} />
          <Mat color="#475569" metalness={0.85} roughness={0.2} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  if (name === 'WashMachine') {
    return wrap(
      <group>
        <mesh position={[0, 0.42, 0]} castShadow>
          <boxGeometry args={[0.62, 0.84, 0.6]} />
          <Mat color="#f1f5f9" roughness={0.35} wireframe={wireframe} selected={selected} />
          {showEdges && <Edges color={edgeColor} />}
        </mesh>
        <mesh position={[0, 0.42, 0.31]} rotation={[Math.PI / 2, 0, 0]}>
          <cylinderGeometry args={[0.2, 0.2, 0.03, 20]} />
          <Mat color="#1e293b" metalness={0.5} roughness={0.18} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  if (name === 'Toilet') {
    return wrap(
      <group>
        <mesh position={[0, 0.2, 0.1]} castShadow>
          <cylinderGeometry args={[0.18, 0.14, 0.4, 18]} />
          <Mat color="#f8fafc" roughness={0.15} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0, 0.4, 0.1]}>
          <cylinderGeometry args={[0.19, 0.19, 0.04, 18]} />
          <Mat color="#e2e8f0" roughness={0.18} wireframe={wireframe} selected={selected} />
        </mesh>
        {/* Cistern */}
        <mesh position={[0, 0.56, -0.18]} castShadow>
          <boxGeometry args={[0.4, 0.42, 0.2]} />
          <Mat color="#f8fafc" roughness={0.16} wireframe={wireframe} selected={selected} />
          {showEdges && <Edges color={edgeColor} />}
        </mesh>
      </group>,
    )
  }

  if (name === 'WashBasin') {
    return wrap(
      <group>
        <mesh position={[0, 0.4, 0]} castShadow>
          <cylinderGeometry args={[0.09, 0.12, 0.8, 14]} />
          <Mat color="#f1f5f9" roughness={0.18} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0, 0.82, 0.04]} castShadow>
          <boxGeometry args={[0.52, 0.12, 0.42]} />
          <Mat color="#f8fafc" roughness={0.15} wireframe={wireframe} selected={selected} />
          {showEdges && <Edges color={edgeColor} />}
        </mesh>
        <mesh position={[0, 1.35, -0.16]}>
          <boxGeometry args={[0.48, 0.65, 0.03]} />
          <Mat color="#bae6fd" metalness={0.85} roughness={0.08} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  if (name === 'Shower') {
    return wrap(
      <group>
        <mesh position={[0, 0.03, 0]}>
          <boxGeometry args={[0.88, 0.06, 0.88]} />
          <Mat color="#e2e8f0" roughness={0.35} wireframe={wireframe} selected={selected} />
        </mesh>
        {/* Frameless glass screen */}
        <mesh position={[-0.42, 1.0, 0]}>
          <boxGeometry args={[0.03, 1.95, 0.86]} />
          <Mat color="#7dd3fc" transparent opacity={0.35} roughness={0.08} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0, 2.02, -0.32]}>
          <cylinderGeometry args={[0.1, 0.1, 0.04, 16]} />
          <Mat color="#cbd5e1" metalness={0.9} roughness={0.18} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  if (name === 'Bathtub') {
    return wrap(
      <group>
        <mesh position={[0, 0.28, 0]} castShadow>
          <boxGeometry args={[1.65, 0.56, 0.76]} />
          <Mat color="#f8fafc" roughness={0.16} wireframe={wireframe} selected={selected} />
          {showEdges && <Edges color={edgeColor} />}
        </mesh>
        <mesh position={[0, 0.54, 0]}>
          <boxGeometry args={[1.45, 0.05, 0.58]} />
          <Mat color="#7dd3fc" transparent opacity={0.6} roughness={0.08} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  if (name === 'Geyser') {
    return wrap(
      <group>
        <mesh position={[0, 1.75, 0]} castShadow>
          <cylinderGeometry args={[0.18, 0.18, 0.52, 18]} />
          <Mat color="#f8fafc" roughness={0.25} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  if (name === 'FloorTrap') {
    return wrap(
      <mesh position={[0, 0.085, 0]}>
        <boxGeometry args={[0.16, 0.015, 0.16]} />
        <Mat color="#94a3b8" metalness={0.8} roughness={0.35} wireframe={wireframe} selected={selected} />
      </mesh>,
    )
  }

  if (name === 'OverheadTank') {
    return wrap(
      <group>
        {/* 4-leg elevated steel stand */}
        {([[-0.42, -0.42], [0.42, -0.42], [-0.42, 0.42], [0.42, 0.42]] as [number, number][]).map(([lx, lz], i) => (
          <mesh key={i} position={[lx, 0.65, lz]} castShadow>
            <boxGeometry args={[0.06, 1.3, 0.06]} />
            <Mat color="#334155" metalness={0.75} roughness={0.4} wireframe={wireframe} selected={selected} />
          </mesh>
        ))}
        <mesh position={[0, 1.32, 0]}>
          <boxGeometry args={[1.0, 0.06, 1.0]} />
          <Mat color="#475569" metalness={0.7} roughness={0.45} wireframe={wireframe} selected={selected} />
        </mesh>
        {/* Blue 1000L cylindrical tank */}
        <mesh position={[0, 1.98, 0]} castShadow>
          <cylinderGeometry args={[0.52, 0.52, 1.25, 24]} />
          <Mat color="#0284c7" roughness={0.42} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0, 2.66, 0]}>
          <cylinderGeometry args={[0.2, 0.22, 0.12, 18]} />
          <Mat color="#0369a1" roughness={0.4} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  if (name === 'Manhole') {
    return wrap(
      <group>
        <mesh position={[0, 0.05, 0]}>
          <cylinderGeometry args={[0.38, 0.4, 0.1, 20]} />
          <Mat color="#64748b" roughness={0.85} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0, 0.105, 0]}>
          <cylinderGeometry args={[0.28, 0.28, 0.02, 20]} />
          <Mat color="#334155" metalness={0.7} roughness={0.45} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  if (name === 'Stairs') {
    const steps = 12
    const run = 2.85 / steps
    const rise = wallH / steps
    return wrap(
      <group>
        {Array.from({ length: steps }, (_, i) => (
          <mesh
            key={i}
            position={[0, (i + 1) * rise * 0.5, -1.4 + i * run + run / 2]}
            castShadow
            receiveShadow
          >
            <boxGeometry args={[1.15, (i + 1) * rise, run + 0.02]} />
            <Mat color={i % 2 === 0 ? '#cbd5e1' : '#b8c4d4'} roughness={0.78} wireframe={wireframe} selected={selected} />
            {showEdges && <Edges color={edgeColor} />}
          </mesh>
        ))}
        {/* Handrail posts */}
        <mesh position={[0.52, wallH * 0.55 + 0.45, 0]} rotation={[-Math.atan2(wallH, 2.85), 0, 0]}>
          <boxGeometry args={[0.04, 0.04, Math.hypot(wallH, 2.85)]} />
          <Mat color="#1e293b" metalness={0.8} roughness={0.3} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
      false,
    )
  }

  if (name === 'ACIndoor') {
    return wrap(
      <group>
        <mesh position={[0, 2.25, 0]} castShadow>
          <boxGeometry args={[0.92, 0.28, 0.22]} />
          <Mat color="#f8fafc" roughness={0.28} wireframe={wireframe} selected={selected} />
          {showEdges && <Edges color={edgeColor} />}
        </mesh>
        <mesh position={[0, 2.13, 0.1]}>
          <boxGeometry args={[0.84, 0.04, 0.04]} />
          <Mat color="#334155" wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  if (name === 'ExhaustFan') {
    return wrap(
      <group>
        <mesh position={[0, 2.05, 0]}>
          <boxGeometry args={[0.38, 0.38, 0.12]} />
          <Mat color="#e2e8f0" roughness={0.4} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0, 2.05, 0.065]} rotation={[Math.PI / 2, 0, 0]}>
          <cylinderGeometry args={[0.14, 0.14, 0.03, 16]} />
          <Mat color="#1e293b" wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  if (name === 'CeilingFan') {
    return wrap(
      <group>
        <mesh position={[0, wallH - 0.16, 0]}>
          <cylinderGeometry args={[0.02, 0.02, 0.32, 10]} />
          <Mat color="#94a3b8" metalness={0.7} roughness={0.35} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0, wallH - 0.34, 0]}>
          <cylinderGeometry args={[0.12, 0.12, 0.08, 16]} />
          <Mat color="#cbd5e1" roughness={0.3} wireframe={wireframe} selected={selected} />
        </mesh>
        {[0, 2.094, 4.188].map((ang, i) => (
          <group key={i} position={[0, wallH - 0.34, 0]} rotation={[0, ang, 0]}>
            <mesh position={[0.34, 0, 0]}>
              <boxGeometry args={[0.56, 0.015, 0.12]} />
              <Mat color="#f8fafc" roughness={0.35} wireframe={wireframe} selected={selected} />
            </mesh>
          </group>
        ))}
      </group>,
      false,
    )
  }

  if (name === 'TubeLight' || name === 'Light' || name === 'WallLight') {
    return wrap(
      <mesh position={[0, wallH - 0.08, 0]}>
        <boxGeometry args={[name === 'TubeLight' ? 1.05 : 0.28, 0.05, name === 'TubeLight' ? 0.1 : 0.28]} />
        <Mat color="#fef9c3" emissive="#fde68a" emissiveIntensity={0.85} roughness={0.2} wireframe={wireframe} selected={selected} />
      </mesh>,
      false,
    )
  }

  if (name === 'DBPanel') {
    return wrap(
      <mesh position={[0, 1.45, 0]}>
        <boxGeometry args={[0.42, 0.56, 0.14]} />
        <Mat color="#64748b" metalness={0.5} roughness={0.4} wireframe={wireframe} selected={selected} />
      </mesh>,
    )
  }

  if (name === 'Car') {
    return wrap(
      <group>
        {/* Lower chassis */}
        <mesh position={[0, 0.52, 0]} castShadow receiveShadow>
          <boxGeometry args={[1.76, 0.58, 4.05]} />
          <Mat color="#3b82f6" metalness={0.55} roughness={0.25} wireframe={wireframe} selected={selected} />
          {showEdges && <Edges color={edgeColor} />}
        </mesh>
        {/* Cabin greenhouse */}
        <mesh position={[0, 1.02, -0.18]} castShadow>
          <boxGeometry args={[1.52, 0.5, 2.08]} />
          <Mat color="#1e3a5f" metalness={0.45} roughness={0.18} wireframe={wireframe} selected={selected} />
        </mesh>
        {/* Tinted glass band */}
        <mesh position={[0, 1.01, -0.18]}>
          <boxGeometry args={[1.55, 0.36, 1.88]} />
          <Mat color="#7dd3fc" metalness={0.6} roughness={0.08} transparent opacity={0.6} wireframe={wireframe} selected={selected} />
        </mesh>
        {/* 4 wheels */}
        {([[-0.84, -1.25], [0.84, -1.25], [-0.84, 1.25], [0.84, 1.25]] as [number, number][]).map(([wx, wz], i) => (
          <mesh key={i} position={[wx, 0.32, wz]} rotation={[0, 0, Math.PI / 2]} castShadow>
            <cylinderGeometry args={[0.32, 0.32, 0.22, 18]} />
            <Mat color="#111827" roughness={0.85} wireframe={wireframe} selected={selected} />
          </mesh>
        ))}
        {/* Headlights & taillights */}
        <mesh position={[-0.6, 0.55, 2.03]}>
          <boxGeometry args={[0.32, 0.14, 0.04]} />
          <Mat color="#fef9c3" emissive="#fef08a" emissiveIntensity={0.8} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0.6, 0.55, 2.03]}>
          <boxGeometry args={[0.32, 0.14, 0.04]} />
          <Mat color="#fef9c3" emissive="#fef08a" emissiveIntensity={0.8} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[-0.6, 0.58, -2.03]}>
          <boxGeometry args={[0.3, 0.12, 0.04]} />
          <Mat color="#ef4444" emissive="#dc2626" emissiveIntensity={0.6} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0.6, 0.58, -2.03]}>
          <boxGeometry args={[0.3, 0.12, 0.04]} />
          <Mat color="#ef4444" emissive="#dc2626" emissiveIntensity={0.6} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  if (name === 'Gate') {
    return wrap(
      <group>
        <mesh position={[0, 0.9, 0]} castShadow>
          <boxGeometry args={[2.95, 0.08, 0.08]} />
          <Mat color="#1e293b" metalness={0.8} roughness={0.35} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0, 0.18, 0]}>
          <boxGeometry args={[2.95, 0.08, 0.08]} />
          <Mat color="#1e293b" metalness={0.8} roughness={0.35} wireframe={wireframe} selected={selected} />
        </mesh>
        {Array.from({ length: 13 }, (_, i) => (
          <mesh key={i} position={[-1.4 + i * (2.8 / 12), 0.72, 0]} castShadow>
            <boxGeometry args={[0.04, 1.35, 0.04]} />
            <Mat color="#334155" metalness={0.85} roughness={0.3} wireframe={wireframe} selected={selected} />
          </mesh>
        ))}
      </group>,
    )
  }

  if (name === 'Tree') {
    return wrap(
      <group>
        {/* Tapered bark trunk */}
        <mesh position={[0, 1.15, 0]} castShadow>
          <cylinderGeometry args={[0.12, 0.2, 2.3, 12]} />
          <Mat color="#6b4423" roughness={0.92} wireframe={wireframe} selected={selected} />
        </mesh>
        {/* Layered foliage canopy */}
        <mesh position={[0, 2.55, 0]} castShadow>
          <sphereGeometry args={[0.98, 16, 12]} />
          <Mat color="#2f7d3a" roughness={0.88} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0.45, 2.85, 0.35]} castShadow>
          <sphereGeometry args={[0.62, 14, 10]} />
          <Mat color="#3f9947" roughness={0.86} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[-0.4, 2.75, -0.3]} castShadow>
          <sphereGeometry args={[0.68, 14, 10]} />
          <Mat color="#2a6e34" roughness={0.88} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  if (name === 'Plant') {
    return wrap(
      <group>
        <mesh position={[0, 0.18, 0]} castShadow>
          <cylinderGeometry args={[0.2, 0.14, 0.36, 14]} />
          <Mat color="#b45309" roughness={0.78} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0, 0.52, 0]} castShadow>
          <sphereGeometry args={[0.3, 12, 10]} />
          <Mat color="#16a34a" roughness={0.85} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  if (name === 'Chair') {
    return wrap(
      <group>
        <mesh position={[0, 0.44, 0]} castShadow>
          <boxGeometry args={[0.46, 0.06, 0.46]} />
          <Mat color="#475569" roughness={0.75} wireframe={wireframe} selected={selected} />
        </mesh>
        <mesh position={[0, 0.72, -0.2]} castShadow>
          <boxGeometry args={[0.46, 0.48, 0.06]} />
          <Mat color="#334155" roughness={0.75} wireframe={wireframe} selected={selected} />
        </mesh>
      </group>,
    )
  }

  // Fallback for mechanical/other blocks (Pump, Valve, Bearing, Bike, etc.)
  return wrap(
    <mesh position={[0, 0.32, 0]} castShadow>
      <boxGeometry args={[0.55, 0.64, 0.55]} />
      <Mat color={fallbackColor} roughness={0.5} metalness={0.35} wireframe={wireframe} selected={selected} />
      {showEdges && <Edges color={edgeColor} />}
    </mesh>,
  )
}
