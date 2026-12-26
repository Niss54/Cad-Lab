import { useMemo, useRef, useState } from 'react'
import {
  applyGlobalChat,
  applyInlineEdit,
  buildFloorPlan,
  exportModelToDxf,
  type FloorPlanModel,
  type PlanElement,
} from './floorplanEngine'

interface ChatMsg {
  role: 'user' | 'assistant'
  text: string
  steps?: string[]
}

interface Props {
  initialPrompt?: string
  onBackHome: () => void
}

const MINI_QUICK_ACTIONS = ['wider 500mm', 'narrow 500mm', 'move right 400mm', 'move up 400mm', 'delete']

export default function StitchStudio({ initialPrompt, onBackHome }: Props) {
  const [model, setModel] = useState<FloorPlanModel>(() =>
    buildFloorPlan(initialPrompt || 'Design a 3BHK house 15m x 11m with modern kitchen'),
  )
  const [history, setHistory] = useState<FloorPlanModel[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [inlinePos, setInlinePos] = useState<{ x: number; y: number } | null>(null)
  const [inlineInput, setInlineInput] = useState('')
  const [chatInput, setChatInput] = useState('')
  const [messages, setMessages] = useState<ChatMsg[]>(() => {
    const start = buildFloorPlan(initialPrompt || 'Design a 3BHK house 15m x 11m with modern kitchen')
    return [
      {
        role: 'assistant',
        text: `Planned **${start.title}** (${(start.widthMm / 1000).toFixed(1)}m × ${(start.depthMm / 1000).toFixed(1)}m). Gross: ${start.grossAreaSqm} m², Carpet: ${start.carpetAreaSqm} m² (${start.carpetAreaSqft} ft²). Double-click ANY room, wall, door, window, column, or furniture on the canvas to open its inline mini chat agent.`,
        steps: start.planSteps,
      },
    ]
  })
  const canvasRef = useRef<HTMLDivElement | null>(null)

  const selectedEl = useMemo(
    () => model.elements.find((e) => e.id === selectedId) ?? null,
    [model.elements, selectedId],
  )

  // Compute SVG viewBox with comfortable margin
  const viewBox = useMemo(() => {
    let minX = 0, minY = 0, maxX = model.widthMm, maxY = model.depthMm
    for (const e of model.elements) {
      minX = Math.min(minX, e.x)
      minY = Math.min(minY, e.y)
      maxX = Math.max(maxX, e.x + e.w)
      maxY = Math.max(maxY, e.y + e.h)
    }
    const pad = 1200
    return { x: minX - pad, y: minY - pad, w: maxX - minX + pad * 2, h: maxY - minY + pad * 2 }
  }, [model])

  const commitModel = (next: FloorPlanModel, reply: string, userText: string, steps?: string[]) => {
    setHistory((h) => [...h, model])
    setModel(next)
    setMessages((m) => [
      ...m,
      { role: 'user', text: userText },
      { role: 'assistant', text: reply, steps },
    ])
  }

  const handleUndo = () => {
    if (!history.length) return
    const prev = history[history.length - 1]
    setHistory((h) => h.slice(0, -1))
    setModel(prev)
    setInlinePos(null)
    setMessages((m) => [...m, { role: 'assistant', text: 'Reverted to previous checkpoint (verified undo).' }])
  }

  const handleChatSend = (e: React.FormEvent) => {
    e.preventDefault()
    const txt = chatInput.trim()
    if (!txt) return
    setChatInput('')
    if (txt.toLowerCase() === 'undo') {
      handleUndo()
      return
    }
    const { next, reply } = applyGlobalChat(model, txt)
    commitModel(next, reply, txt, next !== model ? next.planSteps : undefined)
  }

  const handleInlineSubmit = (instruction: string) => {
    if (!selectedEl || !instruction.trim()) return
    const { next, reply } = applyInlineEdit(model, selectedEl.id, instruction)
    commitModel(next, `[Inline: ${selectedEl.label}] ${reply}`, `@${selectedEl.label}: ${instruction}`)
    setInlineInput('')
    if (/\b(delete|remove)\b/i.test(instruction)) {
      setInlinePos(null)
      setSelectedId(null)
    }
  }

  const openInlineAt = (el: PlanElement, ev: React.MouseEvent) => {
    ev.stopPropagation()
    setSelectedId(el.id)
    const rect = canvasRef.current?.getBoundingClientRect()
    if (!rect) return
    const lx = Math.min(Math.max(16, ev.clientX - rect.left + 10), Math.max(16, rect.width - 330))
    const ly = Math.min(Math.max(16, ev.clientY - rect.top + 10), Math.max(16, rect.height - 220))
    setInlinePos({ x: lx, y: ly })
    setInlineInput('')
  }

  const downloadDxf = () => {
    const blob = new Blob([exportModelToDxf(model)], { type: 'application/dxf' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `${model.title.toLowerCase().replace(/[^a-z0-9]+/g, '_')}.dxf`
    a.click()
    URL.revokeObjectURL(a.href)
  }

  return (
    <div className="grid h-full min-h-0 grid-cols-1 bg-[#191a1f] text-[#f1f3f4] lg:grid-cols-[minmax(0,1fr)_360px]">
      {/* Left / Main Interactive Floor Plan Canvas */}
      <div className="relative flex min-h-0 min-w-0 flex-col border-r border-[#222230]">
        {/* Toolbar */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#222230] bg-[#0f0f16] px-4 py-2 text-xs">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={onBackHome}
              className="rounded-lg border border-[#2a2a3a] bg-[#161622] px-2.5 py-1 text-[#cbd5e1] hover:border-[#4f7cff] hover:text-white"
            >
              ← Prompt
            </button>
            <div>
              <span className="font-semibold text-white">{model.title}</span>
              <span className="num ml-2 text-[#9ca3af]">
                {(model.widthMm / 1000).toFixed(1)}m × {(model.depthMm / 1000).toFixed(1)}m · Gross {model.grossAreaSqm} m² · Carpet {model.carpetAreaSqm} m² ({model.carpetAreaSqft} ft²)
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <span className="hidden text-[#8eb0ff] sm:inline">Double-click any element for inline AI edit</span>
            <button
              type="button"
              onClick={handleUndo}
              disabled={!history.length}
              className="rounded-lg border border-[#2a2a3a] bg-[#161622] px-2.5 py-1 text-[#cbd5e1] disabled:opacity-40"
            >
              Undo ({history.length})
            </button>
            <button
              type="button"
              onClick={downloadDxf}
              className="rounded-full bg-[#f1f3f4] px-3.5 py-1 font-semibold text-[#191a1f] hover:bg-white"
            >
              Export DXF
            </button>
          </div>
        </div>

        {/* SVG Canvas */}
        <div
          ref={canvasRef}
          className="relative flex-1 overflow-hidden"
          style={{
            backgroundImage: 'radial-gradient(circle at 1px 1px, rgba(255,255,255,0.06) 1px, transparent 0)',
            backgroundSize: '24px 24px',
          }}
          onClick={() => { setInlinePos(null); setSelectedId(null) }}
        >
          <svg
            viewBox={`${viewBox.x} ${viewBox.y} ${viewBox.w} ${viewBox.h}`}
            className="h-full w-full select-none"
          >
            {/* Flip Y so architectural +Y points UP */}
            <g transform={`translate(0, ${model.depthMm}) scale(1, -1)`}>
              {/* Rooms first, then furniture, walls, doors/windows, columns */}
              {['room', 'furniture', 'wall', 'door', 'window', 'column'].map((kind) =>
                model.elements
                  .filter((e) => e.kind === kind)
                  .map((el) => {
                    const isSel = el.id === selectedId
                    return (
                      <g
                        key={el.id}
                        className="cursor-pointer"
                        onClick={(ev) => { ev.stopPropagation(); setSelectedId(el.id) }}
                        onDoubleClick={(ev) => openInlineAt(el, ev)}
                      >
                        <rect
                          x={el.x}
                          y={el.y}
                          width={el.w}
                          height={el.h}
                          fill={el.fill}
                          stroke={isSel ? '#38bdf8' : el.color}
                          strokeWidth={isSel ? 90 : el.kind === 'wall' ? 35 : 22}
                        />
                        {(el.kind === 'room' || el.kind === 'furniture') && (
                          <text
                            x={el.x + el.w / 2}
                            y={-(el.y + el.h / 2)}
                            transform="scale(1, -1)"
                            textAnchor="middle"
                            dominantBaseline="middle"
                            fill={el.kind === 'room' ? '#eef2ff' : '#cbd5e1'}
                            fontSize={el.kind === 'room' ? Math.max(150, Math.min(240, Math.round(el.w * 0.085))) : 150}
                            fontWeight={el.kind === 'room' ? '600' : '400'}
                          >
                            {el.label}
                            {el.kind === 'room' ? ` (${((el.w * el.h) / 1e6).toFixed(1)} m²)` : ''}
                          </text>
                        )}
                      </g>
                    )
                  }),
              )}
              {/* Overall dimensions */}
              <line x1={0} y1={-600} x2={model.widthMm} y2={-600} stroke="#4f7cff" strokeWidth={24} />
              <text
                x={model.widthMm / 2}
                y={880}
                transform="scale(1, -1)"
                textAnchor="middle"
                fill="#8eb0ff"
                fontSize={280}
              >
                {model.widthMm} mm ({(model.widthMm / 1000).toFixed(1)} m)
              </text>
            </g>
          </svg>

          {/* VS Code–style Double-Click Inline Mini Chat Agent */}
          {selectedEl && inlinePos && (
            <div
              role="dialog"
              aria-label={`Inline AI edit for ${selectedEl.label}`}
              className="absolute z-30 w-80 rounded-xl border border-[#4f7cff]/70 bg-[#12121b]/95 p-3 shadow-2xl backdrop-blur-md"
              style={{ left: inlinePos.x, top: inlinePos.y }}
              onClick={(e) => e.stopPropagation()}
            >
              <div className="mb-2 flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <div className="truncate text-xs font-semibold text-white">{selectedEl.label}</div>
                  <div className="num text-[11px] text-[#9ca3af]">
                    {selectedEl.layer} · {(selectedEl.w / 1000).toFixed(2)}m × {(selectedEl.h / 1000).toFixed(2)}m
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setInlinePos(null)}
                  className="rounded px-1.5 py-0.5 text-xs text-[#9ca3af] hover:bg-[#222232] hover:text-white"
                >
                  ✕
                </button>
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  handleInlineSubmit(inlineInput)
                }}
                className="flex gap-1.5"
              >
                <input
                  type="text"
                  autoFocus
                  value={inlineInput}
                  onChange={(e) => setInlineInput(e.target.value)}
                  placeholder="Edit element… e.g. wider 600mm, rename to Study"
                  className="min-w-0 flex-1 rounded-lg border border-[#2d2d40] bg-[#0a0a10] px-2.5 py-1.5 text-xs text-white outline-none focus:border-[#4f7cff]"
                />
                <button
                  type="submit"
                  className="rounded-lg bg-[#4f7cff] px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-[#3f6df5]"
                >
                  Fix
                </button>
              </form>
              <div className="mt-2 flex flex-wrap gap-1">
                {MINI_QUICK_ACTIONS.map((qa) => (
                  <button
                    key={qa}
                    type="button"
                    onClick={() => handleInlineSubmit(qa)}
                    className="rounded-md border border-[#2a2a3a] bg-[#191926] px-2 py-0.5 text-[10px] text-[#cbd5e1] hover:border-[#4f7cff] hover:text-white"
                  >
                    {qa}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Right-Side AI Chat Sidebar (opposite of Stitch's left side) */}
      <aside aria-label="AI CAD Chat" className="flex min-h-0 flex-col bg-[#0e0e14]">
        <div className="flex items-center justify-between border-b border-[#222230] px-4 py-3">
          <div>
            <h3 className="text-sm font-semibold text-white">AI Architect Agent</h3>
            <p className="text-[11px] text-[#9ca3af]">Calculated planning · live edits · double-click any element</p>
          </div>
          <span className="rounded-full border border-[#25365e] bg-[#11192e] px-2 py-0.5 text-[10px] text-[#8eb0ff]">
            {model.bhk}BHK
          </span>
        </div>

        <div className="flex-1 space-y-3 overflow-y-auto p-4 text-xs">
          {messages.map((m, i) => (
            <div
              key={i}
              className={`rounded-xl border p-3 ${
                m.role === 'user'
                  ? 'ml-6 border-[#2c3b66] bg-[#131b30] text-[#e2e8f0]'
                  : 'mr-2 border-[#232333] bg-[#15151f] text-[#cbd5e1]'
              }`}
            >
              <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-[#9ca3af]">
                {m.role === 'user' ? 'You' : 'Cad-Lab Agent'}
              </div>
              <p className="leading-relaxed">{m.text}</p>
              {m.steps && (
                <ul className="mt-2 list-disc space-y-1 pl-4 text-[11px] text-[#9ca3af]">
                  {m.steps.map((s, si) => (
                    <li key={si}>{s}</li>
                  ))}
                </ul>
              )}
            </div>
          ))}
        </div>

        <form onSubmit={handleChatSend} className="border-t border-[#222230] p-3">
          <div className="flex gap-2">
            <input
              type="text"
              value={chatInput}
              onChange={(e) => setChatInput(e.target.value)}
              placeholder="e.g. 3BHK 16m x 12m, add balcony, undo…"
              className="min-w-0 flex-1 rounded-xl border border-[#2b2b3d] bg-[#14141e] px-3 py-2 text-xs text-white outline-none focus:border-[#4f7cff]"
            />
            <button
              type="submit"
              className="rounded-full bg-[#f1f3f4] px-4 py-2 text-xs font-semibold text-[#191a1f] hover:bg-white"
            >
              Send
            </button>
          </div>
        </form>
      </aside>
    </div>
  )
}
