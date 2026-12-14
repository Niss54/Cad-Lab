import type { ReactNode } from 'react'
import { IconDevice, IconFit, IconFront, IconGrid, IconIso, IconKeepout, IconRight, IconTop, IconImport } from './icons'
import type { Layers, Preset } from './Viewer3D'

// the floating rail on the viewport's left edge: camera presets, then the layer toggles; nothing Caliper can't do

interface Props {
  onView: (preset: Preset) => void
  layers: Layers
  onLayers: (layers: Layers) => void
  // the part fits no device, so there is no twin and no keep-out to show
  noDevice?: boolean
  // "Import CAD": pick a STEP, STL, 3MF or OBJ file
  onImport?: () => void
}

const NO_DEVICE_TIP = 'This part fits no device'

const VIEWS: { preset: Preset; label: string; icon: ReactNode }[] = [
  { preset: 'fit', label: 'Fit the part', icon: <IconFit size={19} /> },
  { preset: 'iso', label: 'Iso view', icon: <IconIso size={19} /> },
  { preset: 'front', label: 'Front view', icon: <IconFront size={19} /> },
  { preset: 'right', label: 'Right view', icon: <IconRight size={19} /> },
  { preset: 'top', label: 'Top view', icon: <IconTop size={19} /> },
]

const TOGGLES: { key: keyof Layers; label: string; icon: ReactNode }[] = [
  { key: 'twin', label: 'Device twin', icon: <IconDevice size={19} /> },
  { key: 'keepouts', label: 'Port keep-outs', icon: <IconKeepout size={19} /> },
  { key: 'grid', label: 'Bed grid', icon: <IconGrid size={19} /> },
]

export default function ViewRail({ onView, layers, onLayers, noDevice = false, onImport }: Props) {
  return (
    <div
      role="toolbar"
      aria-label="View"
      aria-orientation="vertical"
      className="absolute top-14 left-4 z-10 flex w-[3.125rem] flex-col items-center gap-0.5 rounded-[4px] border border-divider bg-chrome py-1.5"
    >
      {VIEWS.map((v) => (
        <button key={v.preset} type="button" className="rail-btn tip" aria-label={v.label} data-tip={v.label} onClick={() => onView(v.preset)}>
          {v.icon}
        </button>
      ))}
      <span className="my-1 h-px w-7 bg-divider" aria-hidden />
      {TOGGLES.map((t) => {
        // a disabled button can't show a tooltip in every browser, so an off toggle stays focusable and says why
        const off = noDevice && t.key !== 'grid'
        const tip = off ? NO_DEVICE_TIP : `${layers[t.key] ? 'Hide' : 'Show'} ${t.label.toLowerCase()}`
        return (
          <button
            key={t.key}
            type="button"
            className={`rail-btn tip ${off ? 'cursor-not-allowed text-muted hover:bg-transparent' : ''}`}
            aria-label={off ? `${t.label}: ${NO_DEVICE_TIP}` : t.label}
            aria-pressed={off ? false : layers[t.key]}
            aria-disabled={off || undefined}
            data-tip={tip}
            onClick={off ? undefined : () => onLayers({ ...layers, [t.key]: !layers[t.key] })}
          >
            {t.icon}
          </button>
        )
      })}
      {onImport && (
        <>
          <span className="my-1 h-px w-7 bg-divider" aria-hidden />
          <button type="button" className="rail-btn tip" aria-label="Import CAD" data-tip="Import CAD (STEP, STL, 3MF, OBJ)" onClick={onImport}>
            <IconImport size={19} />
          </button>
        </>
      )}
    </div>
  )
}
