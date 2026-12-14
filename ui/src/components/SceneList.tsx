import { useState, type ReactNode } from 'react'
import type { DesignTemplate, DeviceTwin } from '../types'
import PartFeatures, { twinQualifier } from './FeatureTree'
import { IconChevron, IconDevice, IconEye, IconEyeOff, IconKeepout, IconPartGlyph } from './icons'
import type { Layers, SceneItem } from './Viewer3D'

const num = (v: number, digits = 1) => v.toLocaleString('en-US', { maximumFractionDigits: digits })

interface RowProps {
  item: SceneItem
  icon: ReactNode
  label: string
  // shown after the label and never cut off, e.g. "· approximate" or "· from your numbers"
  qualifier?: string
  title?: string
  visible: boolean
  selected: boolean
  open: boolean
  onOpen: () => void
  onSelect: () => void
  onToggle: () => void
  children?: ReactNode
}

// one scene object: expand, select and show/hide are three separate controls
function Row({ item, icon, label, qualifier, title, visible, selected, open, onOpen, onSelect, onToggle, children }: RowProps) {
  return (
    <li>
      <div className={`flex h-8 items-center gap-1 pr-1 ${selected ? 'bg-blue-soft' : 'hover:bg-surface'}`}>
        <button
          type="button"
          onClick={onOpen}
          aria-expanded={open}
          aria-label={`${open ? 'Collapse' : 'Expand'} ${label}`}
          className="grid size-7 shrink-0 place-items-center rounded-[4px] text-secondary"
        >
          <IconChevron open={open} />
        </button>
        <button
          type="button"
          onClick={onSelect}
          aria-pressed={selected}
          title={title ?? label}
          className={`flex min-w-0 flex-1 items-center gap-2 rounded-[4px] text-left text-[0.8125rem] ${visible ? 'text-ink' : 'text-muted'} ${
            selected ? 'font-medium text-blue-text' : ''
          }`}
        >
          <span className="shrink-0">{icon}</span>
          <span className="truncate">{label}</span>
          {qualifier && <span className="shrink-0 text-secondary">{qualifier}</span>}
        </button>
        <button
          type="button"
          onClick={onToggle}
          aria-pressed={visible}
          aria-label={`${visible ? 'Hide' : 'Show'} ${label}`}
          title={`${visible ? 'Hide' : 'Show'} ${item === 'part' ? 'the part' : label}`}
          className={`grid size-7 shrink-0 place-items-center rounded-[4px] hover:bg-panel ${visible ? 'text-secondary' : 'text-muted'}`}
        >
          {visible ? <IconEye size={16} /> : <IconEyeOff size={16} />}
        </button>
      </div>
      {open && children}
    </li>
  )
}

interface Props {
  // "<designer name> · d03" for the loaded part, or null when no part is loaded
  partLabel: string | null
  template: DesignTemplate | null
  params: Record<string, number>
  twin: DeviceTwin | null
  layers: Layers
  onLayers: (layers: Layers) => void
  selected: SceneItem | null
  onSelect: (item: SceneItem) => void
  className?: string
  // CAD files added "View only": show or hide each one (visible), or take it out (null)
  references?: { id: string; name: string; visible: boolean }[]
  onReference?: (id: string, visible: boolean | null) => void
}

// the right stack's top pane: only objects that are really loaded
export default function SceneList({ partLabel, template, params, twin, layers, onLayers, selected, onSelect, className = '', references = [], onReference }: Props) {
  const [collapsed, setCollapsed] = useState(false)
  const [open, setOpen] = useState<Record<SceneItem, boolean>>({ part: false, twin: false, keepouts: false })
  const flip = (item: SceneItem) => setOpen((o) => ({ ...o, [item]: !o[item] }))
  const indent = 'pl-9'
  const qualifier = twinQualifier(twin)
  const ports = twin?.ports ?? []

  return (
    <section aria-label="Scene" className={`flex min-h-0 shrink-0 flex-col border-b border-divider bg-panel ${collapsed ? '' : open.part ? 'h-[45%]' : 'h-[172px]'} ${className}`}>
      <h2>
        <button
          type="button"
          onClick={() => setCollapsed(!collapsed)}
          aria-expanded={!collapsed}
          className="pane-title flex w-full items-center gap-1 px-2 py-2 text-left"
        >
          <IconChevron open={!collapsed} className="text-secondary" />
          Scene
        </button>
      </h2>
      {!collapsed && (
        <ul className="min-h-0 overflow-y-auto pb-2">
          {partLabel && (
            <Row
              item="part"
              icon={<IconPartGlyph size={16} />}
              label={partLabel}
              visible={layers.part}
              selected={selected === 'part'}
              open={open.part}
              onOpen={() => flip('part')}
              onSelect={() => onSelect('part')}
              onToggle={() => onLayers({ ...layers, part: !layers.part })}
            >
              {template ? (
                <PartFeatures template={template} params={params} indent={indent} />
              ) : (
                <p className={`${indent} py-1 text-[0.8125rem] text-secondary`}>No template from this designer yet.</p>
              )}
            </Row>
          )}
          {twin && (
            <Row
              item="twin"
              icon={<IconDevice size={16} />}
              label={twin.name}
              qualifier={qualifier ? `· ${qualifier.word}` : undefined}
              title={qualifier?.note ? `${twin.name} · ${qualifier.word}: ${qualifier.note}` : twin.name}
              visible={layers.twin}
              selected={selected === 'twin'}
              open={open.twin}
              onOpen={() => flip('twin')}
              onSelect={() => onSelect('twin')}
              onToggle={() => onLayers({ ...layers, twin: !layers.twin })}
            >
              <p className={`${indent} num py-1 text-[0.8125rem] text-secondary`}>{twin.bbox_mm.map((v) => num(v)).join(' × ')} mm</p>
            </Row>
          )}
          {twin && ports.length > 0 && (
            <Row
              item="keepouts"
              icon={<IconKeepout size={16} />}
              label={`Port keep-outs (${ports.length})`}
              visible={layers.keepouts}
              selected={selected === 'keepouts'}
              open={open.keepouts}
              onOpen={() => flip('keepouts')}
              onSelect={() => onSelect('keepouts')}
              onToggle={() => onLayers({ ...layers, keepouts: !layers.keepouts })}
            >
              {ports.map((p) => (
                <p key={p.id} className={`${indent} num py-0.5 text-[0.8125rem] text-secondary`}>
                  {p.id} · face {p.face} · {num(p.keepout_depth_mm)} mm deep
                </p>
              ))}
            </Row>
          )}
          {references.map((r) => (
            <li key={r.id} className="flex min-h-7 items-center gap-2 pr-2 pl-7 text-[0.8125rem]">
              <IconPartGlyph size={16} className="shrink-0 text-secondary" />
              <span className="min-w-0 flex-1 truncate" title={`${r.name} · reference (not checked)`}>
                {r.name}
              </span>
              <span className="shrink-0 text-secondary">· reference</span>
              <button type="button" className="rail-btn size-7" aria-label={`${r.visible ? 'Hide' : 'Show'} ${r.name}`} aria-pressed={r.visible} onClick={() => onReference?.(r.id, !r.visible)}>
                {r.visible ? <IconEye size={16} /> : <IconEyeOff size={16} />}
              </button>
              <button type="button" className="rail-btn size-7" aria-label={`Remove ${r.name}`} onClick={() => onReference?.(r.id, null)}>
                ✕
              </button>
            </li>
          ))}
          {!partLabel && !twin && references.length === 0 && <li className="px-3 py-1 text-[0.8125rem] text-secondary">Nothing loaded yet.</li>}
        </ul>
      )}
    </section>
  )
}
