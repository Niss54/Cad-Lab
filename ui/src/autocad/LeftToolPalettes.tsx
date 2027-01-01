import { useState } from 'react'
import { blockArcPath, getBlockDef } from './blocks'
import { CadIcon, type CadIconName } from './CadIcons'
import type { CadTool } from './types'

export type HatchSwatch = 'concrete' | 'brick' | 'steel'

interface Props {
  activeTool: CadTool
  activeBlock: string | null
  activeHatch: HatchSwatch
  onSelectTool: (tool: CadTool) => void
  onPickBlock: (name: string) => void
  onPickHatch: (pattern: HatchSwatch) => void
  onOpenHatchDialog?: () => void
  onOpenToolkits?: () => void
  onCollapse?: () => void
}

type PaletteTab = 'Model' | 'Arch' | 'Furn' | 'Elec' | 'Plumb' | 'HVAC' | 'Mech' | 'Site' | 'Sym'
const TAB_BLOCKS: Record<PaletteTab, string[]> = {
  Model: ['Door', 'Window', 'Chair', 'Table', 'Bed', 'Sofa', 'Stairs', 'Plant', 'Toilet', 'Stove', 'Sink', 'Car', 'Tree', 'Light'],
  Arch: ['Door', 'DoubleDoor', 'SlidingDoor', 'Window', 'Ventilator', 'Stairs', 'Column'],
  Furn: ['Bed', 'SingleBed', 'Sofa', 'L_Sofa', 'Table', 'Dining6', 'Chair', 'CoffeeTable', 'TVUnit', 'Wardrobe', 'StudyDesk', 'KitchenCounter', 'Stove', 'Sink', 'Fridge', 'Chimney', 'WashMachine'],
  Elec: ['Light', 'CeilingFan', 'TubeLight', 'WallLight', 'SwitchBoard', 'Socket5A', 'Socket15A', 'DBPanel', 'ACPoint'],
  Plumb: ['Toilet', 'WashBasin', 'Shower', 'Bathtub', 'FloorTrap', 'Manhole', 'OverheadTank', 'Geyser', 'Sink'],
  HVAC: ['ACIndoor', 'ExhaustFan', 'DuctGrille'],
  Mech: ['BoltM10', 'HexNut', 'Bearing', 'Valve', 'Pump'],
  Site: ['Car', 'Bike', 'Gate', 'Tree', 'Plant', 'SepticTank', 'Borewell'],
  Sym: ['NorthArrow', 'Level', 'Section', 'Detail', 'GridBubble', 'DoorTag', 'WindowTag'],
}
const SYMBOL_NAMES = ['NorthArrow', 'Level', 'Section', 'Detail']

function BlockMiniIcon({ name }: { name: string }) {
  const def = getBlockDef(name)
  if (!def) return null
  const pad = Math.max(def.w, def.h) * 0.25
  const vw = def.w + pad * 2
  const vh = def.h + pad * 2
  return (
    <svg viewBox={`${-vw / 2} ${-vh / 2} ${vw} ${vh}`} className="h-7 w-7" stroke="currentColor" strokeWidth={Math.max(0.05, vw * 0.04)} fill="none">
      {def.shapes.map((s, idx) =>
        s.kind === 'rect' ? <rect key={idx} x={s.x} y={s.y} width={s.w} height={s.h} />
          : s.kind === 'circle' ? <circle key={idx} cx={s.cx} cy={s.cy} r={s.r} />
            : s.kind === 'line' ? <line key={idx} x1={s.x1} y1={s.y1} x2={s.x2} y2={s.y2} />
              : <path key={idx} d={blockArcPath(s.cx, s.cy, s.r, s.startDeg, s.endDeg)} />,
      )}
    </svg>
  )
}

function HatchSwatchIcon({ pattern }: { pattern: HatchSwatch }) {
  if (pattern === 'brick') {
    return (
      <svg viewBox="0 0 36 28" className="h-8 w-10 rounded border border-[#3b475f]">
        <rect width="36" height="28" fill="#5c2824" />
        <path d="M0 7h36M0 14h36M0 21h36M9 0v7M27 0v7M18 7v7M0 14v7M18 21v7M9 14v7M27 14v7" stroke="#c0847c" strokeWidth="1" />
      </svg>
    )
  }
  if (pattern === 'steel') {
    return (
      <svg viewBox="0 0 36 28" className="h-8 w-10 rounded border border-[#3b475f]">
        <rect width="36" height="28" fill="#1e293b" />
        <path d="M-4 8L12-8M-4 18L22-8M-4 28L32-8M4 28L40-8M14 28L40 2M24 28L40 12" stroke="#cbd5e1" strokeWidth="1.2" />
      </svg>
    )
  }
  return (
    <svg viewBox="0 0 36 28" className="h-8 w-10 rounded border border-[#3b475f]">
      <rect width="36" height="28" fill="#334155" />
      <circle cx="6" cy="7" r="1.1" fill="#e2e8f0" />
      <circle cx="24" cy="6" r="1" fill="#cbd5e1" />
      <circle cx="15" cy="18" r="1.2" fill="#e2e8f0" />
      <circle cx="30" cy="21" r="1" fill="#cbd5e1" />
      <polygon points="8,20 12,24 6,25" fill="#94a3b8" />
      <polygon points="22,12 27,15 24,18" fill="#94a3b8" />
    </svg>
  )
}

export default function LeftToolPalettes({
  activeTool,
  activeBlock,
  activeHatch,
  onSelectTool,
  onPickBlock,
  onPickHatch,
  onOpenHatchDialog,
  onOpenToolkits,
  onCollapse,
}: Props) {
  const [query, setQuery] = useState('')
  const [tab, setTab] = useState<PaletteTab>('Model')
  const [open, setOpen] = useState<Record<string, boolean>>({
    Blocks: true,
    Symbols: true,
    Hatches: true,
    Dimensions: true,
    Draw: true,
    Modify: true,
    Others: true,
  })
  const q = query.trim().toLowerCase()
  const toggle = (k: string) => setOpen((o) => ({ ...o, [k]: !o[k] }))

  const matches = (label: string) => !q || label.toLowerCase().includes(q)

  const blocks = (q && tab === 'Model'
    ? [...new Set(Object.values(TAB_BLOCKS).flat())]
    : TAB_BLOCKS[tab]
  ).filter(matches)
  const visibleBlocks = q || tab !== 'Model' ? blocks : blocks.slice(0, 6)
  const symbols = SYMBOL_NAMES.filter(matches)
  const hatches: { id: HatchSwatch; label: string }[] = [
    { id: 'concrete', label: 'Concrete' },
    { id: 'brick', label: 'Brick' },
    { id: 'steel', label: 'Steel' },
  ].filter((h) => matches(h.label)) as { id: HatchSwatch; label: string }[]

  const dimensions = ([
    { tool: 'dimension', label: 'Linear', icon: 'dimension' },
    { tool: 'dim_aligned', label: 'Aligned', icon: 'dim_aligned' },
    { tool: 'dim_angular', label: 'Angular', icon: 'dim_angular' },
  ] as { tool: CadTool; label: string; icon: CadIconName }[]).filter((d) => matches(d.label))

  const drawTools = ([
    { tool: 'line', label: 'Line', icon: 'line' },
    { tool: 'polyline', label: 'Polyline', icon: 'polyline' },
    { tool: 'circle', label: 'Circle', icon: 'circle' },
    { tool: 'arc', label: 'Arc', icon: 'arc' },
    { tool: 'rect', label: 'Rect', icon: 'rect' },
    { tool: 'spline', label: 'Spline', icon: 'spline' },
  ] as { tool: CadTool; label: string; icon: CadIconName }[]).filter((d) => matches(d.label))

  const modifyTools = ([
    { tool: 'move', label: 'Move', icon: 'move' },
    { tool: 'copy', label: 'Copy', icon: 'copy' },
    { tool: 'rotate', label: 'Rotate', icon: 'rotate' },
    { tool: 'scale', label: 'Scale', icon: 'scale' },
    { tool: 'trim', label: 'Trim', icon: 'trim' },
    { tool: 'extend', label: 'Extend', icon: 'extend' },
    { tool: 'fillet', label: 'Fillet', icon: 'fillet' },
    { tool: 'chamfer', label: 'Chamfer', icon: 'chamfer' },
  ] as { tool: CadTool; label: string; icon: CadIconName }[]).filter((d) => matches(d.label))

  const otherTools = ([
    { tool: 'text', label: 'Text', icon: 'text' },
    { tool: 'leader', label: 'Leader', icon: 'leader' },
    { tool: 'revcloud', label: 'RevCloud', icon: 'revcloud' },
    { tool: 'table', label: 'Table', icon: 'table' },
  ] as { tool: CadTool; label: string; icon: CadIconName }[]).filter((d) => matches(d.label))

  const SectionHead = ({ name }: { name: string }) => (
    <button
      type="button"
      onClick={() => toggle(name)}
      className="flex w-full items-center gap-1 py-1 text-left text-[10px] font-semibold text-[#cbd5e1] hover:text-white"
    >
      <span className="text-[8px]">{open[name] ? '▾' : '▸'}</span>
      {name}
    </button>
  )

  const tileBtn = (active: boolean, onClick: () => void, icon: React.ReactNode, label: string) => (
    <button
      key={label}
      type="button"
      title={label}
      onClick={onClick}
      className={`flex min-w-0 flex-col items-center justify-center gap-1 rounded border px-0.5 py-1.5 text-[8.2px] leading-[1.08] transition ${
        active
          ? 'border-[#3b82f6] bg-[#1e3a5f] text-white'
          : 'border-transparent bg-[#101520]/60 text-[#cbd5e1] hover:border-[#2e3a52] hover:bg-[#192130] hover:text-white'
      }`}
    >
      <span className="grid place-items-center leading-none">{icon}</span>
      <span className="max-w-full truncate">{label}</span>
    </button>
  )

  return (
    <aside className="hidden w-[196px] shrink-0 flex-col border-r border-[#273041] bg-[#131823] text-[10.5px] md:flex">
      <div className="flex h-7 shrink-0 items-center justify-between border-b border-[#242c3c] px-2.5 text-[11px] font-semibold text-[#e6ecf5]">
        <span>Tool Palettes</span>
        {onCollapse && (
          <button type="button" onClick={onCollapse} title="Collapse Tool Palettes" className="rounded px-1 text-[#8892a6] hover:bg-[#1e2636] hover:text-white">
            ×
          </button>
        )}
      </div>

      {onOpenToolkits && (
        <div className="border-b border-[#242c3c] p-1.5 pb-1">
          <button
            type="button"
            onClick={onOpenToolkits}
            className="flex w-full items-center justify-center gap-1.5 rounded-md border border-[#3b82f6]/50 bg-[#1e3a5f]/70 px-2 py-1 text-[10px] font-semibold text-[#dbeafe] hover:bg-[#2563eb] hover:text-white"
          >
            <span>Home &amp; A-Z Toolkits</span>
          </button>
        </div>
      )}

      <div className="flex gap-0.5 overflow-x-auto border-b border-[#242c3c] px-1.5 py-1 text-[8.5px]">
        {(['Model', 'Arch', 'Furn', 'Elec', 'Plumb', 'HVAC', 'Mech', 'Site', 'Sym'] as PaletteTab[]).map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setTab(t)}
            className={`shrink-0 rounded px-1.5 py-0.5 font-medium transition ${tab === t ? 'bg-[#1e3a5f] text-white' : 'text-[#8892a6] hover:bg-[#192233] hover:text-white'}`}
          >
            {t}
          </button>
        ))}
      </div>

      <div className="border-b border-[#242c3c] p-1.5">
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search Tool Palettes..."
          className="w-full rounded border border-[#2d374c] bg-[#0b0f17] px-2 py-1 text-[10px] text-white outline-none placeholder:text-[#64748b] focus:border-[#3b82f6]"
        />
      </div>

      <div className="flex-1 space-y-1.5 overflow-y-auto px-2 py-1.5">
        {blocks.length > 0 && (
          <div>
            <SectionHead name="Blocks" />
            {open.Blocks && (
              <div className="grid grid-cols-3 gap-1 pb-1">
                {visibleBlocks.map((name) =>
                  tileBtn(
                    activeTool === 'block_place' && activeBlock === name,
                    () => onPickBlock(name),
                    <BlockMiniIcon name={name} />,
                    name,
                  ),
                )}
              </div>
            )}
          </div>
        )}

        {symbols.length > 0 && (
          <div>
            <SectionHead name="Symbols" />
            {open.Symbols && (
              <div className="grid grid-cols-2 gap-1 pb-1">
                {symbols.map((name) =>
                  tileBtn(
                    activeTool === 'block_place' && activeBlock === name,
                    () => onPickBlock(name),
                    <BlockMiniIcon name={name} />,
                    name === 'NorthArrow' ? 'North' : name,
                  ),
                )}
              </div>
            )}
          </div>
        )}

        {hatches.length > 0 && (
          <div>
            <div className="flex items-center justify-between">
              <SectionHead name="Hatches" />
              {onOpenHatchDialog && (
                <button type="button" onClick={onOpenHatchDialog} className="text-[8.5px] text-[#93c5fd] hover:underline">
                  More…
                </button>
              )}
            </div>
            {open.Hatches && (
              <div className="grid grid-cols-3 gap-1 pb-1">
                {hatches.map((h) =>
                  tileBtn(
                    activeTool === 'hatch' && activeHatch === h.id,
                    () => onPickHatch(h.id),
                    <HatchSwatchIcon pattern={h.id} />,
                    h.label,
                  ),
                )}
              </div>
            )}
          </div>
        )}

        {dimensions.length > 0 && (
          <div>
            <SectionHead name="Dimensions" />
            {open.Dimensions && (
              <div className="grid grid-cols-3 gap-1 pb-1">
                {dimensions.map((d) => tileBtn(activeTool === d.tool, () => onSelectTool(d.tool), <CadIcon name={d.icon} size={18} />, d.label))}
              </div>
            )}
          </div>
        )}

        {drawTools.length > 0 && (
          <div>
            <SectionHead name="Draw" />
            {open.Draw && (
              <div className="grid grid-cols-3 gap-1 pb-1">
                {drawTools.map((d) => tileBtn(activeTool === d.tool, () => onSelectTool(d.tool), <CadIcon name={d.icon} size={18} />, d.label))}
              </div>
            )}
          </div>
        )}

        {modifyTools.length > 0 && (
          <div>
            <SectionHead name="Modify" />
            {open.Modify && (
              <div className="grid grid-cols-3 gap-1 pb-1">
                {modifyTools.map((d) => tileBtn(activeTool === d.tool, () => onSelectTool(d.tool), <CadIcon name={d.icon} size={18} />, d.label))}
              </div>
            )}
          </div>
        )}

        {otherTools.length > 0 && (
          <div>
            <SectionHead name="Others" />
            {open.Others && (
              <div className="grid grid-cols-3 gap-1 pb-1">
                {otherTools.map((d) => tileBtn(activeTool === d.tool, () => onSelectTool(d.tool), <CadIcon name={d.icon} size={18} />, d.label))}
              </div>
            )}
          </div>
        )}
      </div>
    </aside>
  )
}
