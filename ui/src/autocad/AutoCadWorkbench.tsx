import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { aiEditCadElement, getPreset, isAiReady, loadAiConfig, type AiConfig } from '../ai/aiProviders'
import { runPromptDesignPipeline } from '../ai/designPipeline'
import AiSettingsModal from '../ai/AiSettingsModal'
import { blockArcPath, getBlockDef } from './blocks'
import { runBlockify } from './blockify'
import { runCadScript } from './cadScript'
import { DesignCenterDialog, DimensionStyleDialog, HatchGradientDialog, InputPromptDialog, InsertBlockDialog } from './CadDialogs'
import { CadIcon, type CadIconName } from './CadIcons'
import CadViewport3D from './CadViewport3D'
import { COMMAND_ALIASES, COMMAND_HELP, parseCoordInput } from './commands'
import { constraintAnchorPoint, solveSketchConstraints, type SolveReport } from './constraintSolver'
import { applyGuidedCopyWithBreak, computeGuidedPlacement, extractGuideForSources, type GuidedPlacement } from './copyGuided'
import { getPlotTable, listPlotTables } from './ctb'
import { computeDrawingDiff, createSnapshot, pushSnapshotRing, type DrawingDiffReport, type DrawingSnapshot } from './drawingDiff'
import { buildBomSchedule, type BomRow } from './dynamicBlocks'
import { exportDocToDxf, exportDocToSvg, importDxfFull } from './dxfIO'
import { buildHatchSvgPath, createHatchAtPoint } from './hatchEngine'
import { formatSavedTime, loadAutosaveDesktop, loadAutosaveSync, saveAutosave } from './localPersistence'
import MouseGestures, { DEFAULT_GESTURES, GESTURE_DEAD_ZONE_PX, resolveGestureIndex } from './MouseGestures'
import { BomScheduleDialog, ConstraintsDrawer, MacroConsoleDialog, XrefManagerDialog } from './P3Panels'
import { ActivityDiffDialog, ImageTracerDialog } from './V71Panels'
import { ensureToolkitLayers, type HomePlanResult } from './homeDesignToolkit'
import { ToolkitsDialog } from './ToolkitsDialog'
import { buildBatchPublishHtml, computeViewportWorldBox, getSheetMeta } from './paperSpace'
import PaperSpaceView from './PaperSpaceView'
import { parsePatText, type CompiledPat } from './patParser'
import PlotStyleEditor from './PlotStyleEditor'
import QuadCursor, { type QuadAction } from './QuadCursor'
import { detachXref, parseXrefFileContent, setXrefOpacity, toggleXrefVisibility } from './xrefEngine'
import {
  applyOrthoPolar,
  auditDrawing,
  build15x10MetricPlan,
  build36x24Plan,
  buildRevCloudPath,
  buildStarterFloorPlan,
  computeAngleDeg,
  createDocument,
  dist,
  drawingBBox,
  entityArea,
  entityBBox,
  entityLength,
  explodeEntity,
  formatFeetInches,
  hitTestEntity,
  hatchFill,
  mirrorEntity,
  nextId,
  polygonPoints,
  resolveColor,
  resolveLinetype,
  resolveLineweight,
  rotateEntity,
  scaleEntity,
  translateEntity,
} from './geometry'
import LeftToolPalettes, { type HatchSwatch } from './LeftToolPalettes'
import { buildArrayEntities, chamferTwoEntities, extendEntityToNearest, filletTwoEntities, offsetEntityPro, powerTrimSweep, trimEntityAtIntersections } from './modifyTools'
import { ActivityHistoryPopover, DEFAULT_MODIFY_STATE, ModifyToolBar, OsnapSettingsPopover, type ModifyBarState } from './P0Overlays'
import RightDockPanels from './RightDockPanels'
import { DEFAULT_OSNAP_MASK, findSnapPro, normalizeAngle } from './snapEngine'
import { CadSpatialIndex } from './spatialIndex'
import { commitDimStyleTransaction, commitEntityTransaction, commitLayerTransaction, redoTransaction, undoTransaction } from './transactions'
import UpdateButton, { type UpdateInfo, type UpdateProgress } from './UpdateButton'
import {
  PAPER_SIZES_MM,
  type CadDocument,
  type CadEntity,
  type CadLayer,
  type CadTool,
  type DraftingSettings,
  type PlotSettings,
  type RasterUnderlay,
  type RibbonTab,
  type SketchConstraint,
  type SketchConstraintType,
  type SnapResult,
  type Vec2,
  type VisualStyle,
} from './types'

declare global {
  interface Window {
    cadDesktop?: {
      isDesktop: boolean
      version: string
      openFile: () => Promise<{ path: string; name: string; content: string } | null>
      saveFile: (opts: { path?: string | null; defaultName: string; content: string; filters?: { name: string; extensions: string[] }[] }) => Promise<{ path: string; name: string } | null>
      printToPdf: (opts: { paperSize: string; landscape: boolean; defaultName: string }) => Promise<{ path: string } | null>
      nativeInfo: () => Promise<{ rustParser: boolean; cppSidecar: boolean; platform: string; version?: string }>
      checkUpdate?: () => Promise<UpdateInfo>
      downloadAndInstallUpdate?: () => Promise<{ ok: boolean; path?: string; verified?: boolean; error?: string }>
      openReleasePage?: (url: string) => Promise<{ ok: boolean }>
      onUpdateProgress?: (cb: (data: UpdateProgress) => void) => () => void
      minimize?: () => Promise<void>
      maximize?: () => Promise<boolean>
      close?: () => Promise<void>
    }
  }
}

export type ExternalCadTab = 'design' | 'review' | 'results' | 'perf' | 'collab' | 'interop' | 'verify'

interface Props {
  onOpenExternalTab?: (tab: ExternalCadTab) => void
  onBackToLanding?: () => void
  isDesktop?: boolean
}

const RIBBON_TABS: RibbonTab[] = [
  'Home',
  'Insert',
  'Annotate',
  'Parametric',
  'View',
  'Manage',
  'Output',
  'Add-ins',
  'Collaborate',
  'Express Tools',
  'Featured Apps',
]

export default function AutoCadWorkbench({ onOpenExternalTab, onBackToLanding, isDesktop }: Props) {
  const desktop = isDesktop ?? Boolean(window.cadDesktop?.isDesktop)

  const initialSave = useMemo(() => loadAutosaveSync(), [])
  const [docs, setDocs] = useState<CadDocument[]>(() => initialSave?.docs ?? [createDocument('Drawing1', false)])
  const [activeDocId, setActiveDocId] = useState<string>(() => {
    const list = initialSave?.docs
    if (list?.length && initialSave?.activeDocId && list.some((d) => d.id === initialSave.activeDocId)) return initialSave.activeDocId
    return list?.[0]?.id ?? ''
  })
  const doc = useMemo(() => docs.find((d) => d.id === activeDocId) ?? docs[0], [docs, activeDocId])
  const [savedAt, setSavedAt] = useState<string | null>(() => initialSave?.savedAt ?? null)
  const [aiCfg, setAiCfg] = useState<AiConfig>(() => loadAiConfig())
  const [showAiModal, setShowAiModal] = useState(false)
  const [inlineBusy, setInlineBusy] = useState(false)
  const [inlineErr, setInlineErr] = useState<string | null>(null)
  const docsRef = useRef(docs)
  const activeIdRef = useRef(activeDocId)
  docsRef.current = docs
  activeIdRef.current = activeDocId

  const [ribbonTab, setRibbonTab] = useState<RibbonTab>('Home')
  const [ribbonCollapsed, setRibbonCollapsed] = useState(false)
  const [showLeftPalette, setShowLeftPalette] = useState(true)
  const [showPlotModal, setShowPlotModal] = useState(false)
  const [showHatchDlg, setShowHatchDlg] = useState(false)
  const [showDimStyleDlg, setShowDimStyleDlg] = useState(false)
  const [showInsertDlg, setShowInsertDlg] = useState(false)
  const [showDesignCenter, setShowDesignCenter] = useState(false)
  const [vpMode, setVpMode] = useState<'single' | '2v' | '2h'>('single')
  const [matchSource, setMatchSource] = useState<CadEntity | null>(null)
  const [workspaceMode, setWorkspaceMode] = useState<'Drafting & Annotation' | '3D Modeling'>('Drafting & Annotation')
  const [searchQuery, setSearchQuery] = useState('')
  const [annoScale, setAnnoScale] = useState('1:1')

  const [tool, setTool] = useState<CadTool>('select')
  const [activeBlock, setActiveBlock] = useState<string | null>(null)
  const [activeHatch, setActiveHatch] = useState<HatchSwatch>('concrete')
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const [clipboard, setClipboard] = useState<CadEntity[]>([])
  const [draftPoints, setDraftPoints] = useState<Vec2[]>([])
  const [cursorWorld, setCursorWorld] = useState<Vec2>({ x: 0, y: 0 })
  const [cursorScreen, setCursorScreen] = useState<{ x: number; y: number } | null>(null)
  const [marquee, setMarquee] = useState<{ a: Vec2; b: Vec2 } | null>(null)
  const [lastTool, setLastTool] = useState<CadTool>('line')
  const [snap, setSnap] = useState<SnapResult | null>(null)

  const [settings, setSettings] = useState<DraftingSettings>({
    grid: true,
    snap: false,
    ortho: false,
    polar: true,
    osnap: true,
    osnapMask: DEFAULT_OSNAP_MASK,
    snapMiddlePoints: 1,
    lwDisplay: true,
    gridStep: 2,
    snapStep: 0.5,
  })
  const [showOsnapPop, setShowOsnapPop] = useState(false)
  const [showHistPop, setShowHistPop] = useState(false)
  const [showCtbEditor, setShowCtbEditor] = useState(false)
  const [showConstraintsDlg, setShowConstraintsDlg] = useState(false)
  const [showMacroDlg, setShowMacroDlg] = useState(false)
  const [showXrefDlg, setShowXrefDlg] = useState(false)
  const [showBomDlg, setShowBomDlg] = useState(false)
  const [showTracerDlg, setShowTracerDlg] = useState(false)
  const [showDiffDlg, setShowDiffDlg] = useState(false)
  const [showToolkitsDlg, setShowToolkitsDlg] = useState(false)
  const [toolkitsTab, setToolkitsTab] = useState<'home' | 'boq' | 'browse'>('home')
  const [snapshotsByDoc, setSnapshotsByDoc] = useState<Record<string, DrawingSnapshot[]>>({})
  const [diffOverlay, setDiffOverlay] = useState<{ docId: string; report: DrawingDiffReport } | null>(null)
  const [lastSolveState, setLastSolveState] = useState<{ docId: string; report: SolveReport } | null>(null)
  const [gesturesEnabled, setGesturesEnabled] = useState(true)
  const [gestureWheel, setGestureWheel] = useState<{ ox: number; oy: number; cx: number; cy: number } | null>(null)
  const rightGestureRef = useRef<{ ox: number; oy: number; active: boolean } | null>(null)
  const [guidedState, setGuidedState] = useState<{ sourceIds: string[]; sourceAngle: number; autoBreak: boolean } | null>(null)
  const [guidedPreview, setGuidedPreview] = useState<GuidedPlacement | null>(null)
  const [quadEnabled, setQuadEnabled] = useState(true)
  const [quadTarget, setQuadTarget] = useState<{ entityId: string; x: number; y: number } | null>(null)
  const quadTimerRef = useRef<number | null>(null)
  const [customPatLib, setCustomPatLib] = useState<Record<string, CompiledPat>>({})
  const patInputRef = useRef<HTMLInputElement | null>(null)
  const [modifyState, setModifyState] = useState<ModifyBarState>(DEFAULT_MODIFY_STATE)
  const [pairPick, setPairPick] = useState<{ id: string; pt: Vec2 } | null>(null)
  const [shiftHeld, setShiftHeld] = useState(false)
  const [trimTrail, setTrimTrail] = useState<Vec2[]>([])
  const trimDragRef = useRef<{ active: boolean; lastPt: Vec2; startEntities: CadEntity[]; liveEntities: CadEntity[]; count: number; extendMode: boolean } | null>(null)
  const gripStartEntitiesRef = useRef<CadEntity[] | null>(null)
  const spatialIndexRef = useRef<CadSpatialIndex>(new CadSpatialIndex())
  const entityMapRef = useRef<Map<string, CadEntity>>(new Map())

  // Keep R-Tree spatial index & entity lookup map synchronized with active document
  useMemo(() => {
    const map = new Map<string, CadEntity>()
    for (const e of doc.entities) map.set(e.id, e)
    entityMapRef.current = map
    spatialIndexRef.current.bulkLoad(doc.entities)
  }, [doc.entities])

  const findTopHit = useCallback(
    (pt: Vec2, tol: number): CadEntity | null => {
      const hitIds = spatialIndexRef.current.searchRadius(pt, tol * 1.4)
      if (!hitIds.size) return null
      for (let i = doc.entities.length - 1; i >= 0; i--) {
        const ent = doc.entities[i]
        if (!hitIds.has(ent.id)) continue
        if (hitTestEntity(ent, pt, tol)) return ent
      }
      return null
    },
    [doc.entities],
  )

  const [plot, setPlot] = useState<PlotSettings>({
    printer: 'pdf',
    paperSize: 'ISO A4',
    orientation: 'landscape',
    plotArea: 'Extents',
    fitToPaper: true,
    scale: '1:1',
    plotStyle: 'monochrome.ctb',
  })

  const [cam, setCam] = useState<{ cx: number; cy: number; scale: number }>({ cx: 14.2, cy: 10.8, scale: 14.6 })
  const panDragRef = useRef<{ startX: number; startY: number; cx: number; cy: number } | null>(null)
  const gripDragRef = useRef<{ entityId: string; grip: string } | null>(null)
  const svgRef = useRef<SVGSVGElement | null>(null)
  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const logEndRef = useRef<HTMLDivElement | null>(null)

  const [cmdInput, setCmdInput] = useState('')
  const [cmdLog, setCmdLog] = useState<string[]>(() =>
    initialSave
      ? [
          `Restored ${initialSave.docs.length} drawing(s) from local autosave (${formatSavedTime(initialSave.savedAt)}).`,
          'Double-click any element to edit by AI prompt · Configure keys via "AI Key" top-right.',
        ]
      : [
          'Cad-Lab 2026 ready · Blank canvas (Drawing1). Pick Line (L), Rect (REC), Circle (C), or drag box to select.',
          'All designs auto-save locally · Double-click any element to edit by AI prompt · Connect API keys via "AI Key".',
        ],
  )
  const [inlineEdit, setInlineEdit] = useState<{ id: string; text: string; x: number; y: number } | null>(null)
  const [promptModal, setPromptModal] = useState<{
    title: string
    label: string
    defaultValue: string
    confirmText: string
    onConfirm: (val: string) => void
  } | null>(null)
  const [nativeCaps, setNativeCaps] = useState<{ rustParser: boolean; cppSidecar: boolean } | null>(null)

  useEffect(() => {
    window.cadDesktop?.nativeInfo?.().then((c) => setNativeCaps({ rustParser: c.rustParser, cppSidecar: c.cppSidecar })).catch(() => {})
    const raf = requestAnimationFrame(() => {
      const rect = svgRef.current?.getBoundingClientRect()
      if (!rect || rect.width < 100 || rect.height < 100) return
      const b = drawingBBox(docs[0]?.entities ?? [])
      const bw = Math.max(10, b.maxX - b.minX + 5)
      const bh = Math.max(8, b.maxY - b.minY + 5)
      setCam({
        cx: (b.minX + b.maxX) / 2,
        cy: (b.minY + b.maxY) / 2,
        scale: Math.max(0.005, Math.min(80, Math.min(rect.width / bw, rect.height / bh) * 0.86)),
      })
    })
    return () => cancelAnimationFrame(raf)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    logEndRef.current?.scrollIntoView({ block: 'end' })
  }, [cmdLog])

  const pushLog = useCallback((msg: string) => {
    setCmdLog((prev) => [...prev.slice(-40), msg])
  }, [])

  const updateDoc = useCallback(
    (updater: (d: CadDocument) => CadDocument) => {
      setDocs((prev) => prev.map((d) => (d.id === doc.id ? updater(d) : d)))
    },
    [doc.id],
  )

  const commitEntities = useCallback(
    (nextEntities: CadEntity[], logMsg?: string) => {
      const label = logMsg ? logMsg.split(/[:—(]/)[0].trim().slice(0, 48) : 'Edit'
      updateDoc((d) => commitEntityTransaction(d, nextEntities, label || 'Edit').doc)
      if (logMsg) pushLog(logMsg)
    },
    [updateDoc, pushLog],
  )

  const handleUndo = useCallback(() => {
    const res = undoTransaction(doc)
    if (!res.tx && res.summary === 'Nothing to undo.') return pushLog(res.summary)
    updateDoc(() => res.doc)
    pushLog(res.summary)
  }, [doc, updateDoc, pushLog])

  const handleRedo = useCallback(() => {
    const res = redoTransaction(doc)
    if (!res.tx && res.summary === 'Nothing to redo.') return pushLog(res.summary)
    updateDoc(() => res.doc)
    pushLog(res.summary)
  }, [doc, updateDoc, pushLog])

  const handleZoomExtents = useCallback((entitiesOverride?: CadEntity[] | unknown) => {
    const ents = Array.isArray(entitiesOverride) ? (entitiesOverride as CadEntity[]) : doc.entities
    const b = drawingBBox(ents)
    const rect = svgRef.current?.getBoundingClientRect()
    const w = rect?.width ?? 760
    const h = rect?.height ?? 420
    const bw = Math.max(10, b.maxX - b.minX + 5)
    const bh = Math.max(8, b.maxY - b.minY + 5)
    setCam({
      cx: (b.minX + b.maxX) / 2,
      cy: (b.minY + b.maxY) / 2,
      scale: Math.max(0.005, Math.min(80, Math.min(w / bw, h / bh) * 0.88)),
    })
    pushLog('Command: ZOOM Extents')
  }, [doc.entities, pushLog])

  const handleNewDoc = useCallback(() => {
    const nd = createDocument(`Drawing${docs.length + 1}`, false)
    setDocs((prev) => [...prev, nd])
    setActiveDocId(nd.id)
    setSelectedIds(new Set())
    setDraftPoints([])
    setCam({ cx: 15, cy: 10, scale: 18 })
    pushLog(`Created ${nd.name}.`)
  }, [docs.length, pushLog])

  const handleSaveFile = useCallback(
    async (forceSaveAs = false) => {
      const content = JSON.stringify(
        {
          format: 'cadlab-2026-v4',
          name: doc.name,
          units: doc.units,
          layers: doc.layers,
          dimStyles: doc.dimStyles,
          entities: doc.entities,
          constraints: doc.constraints,
          customBlocks: doc.customBlocks,
        },
        null,
        2,
      )
      if (window.cadDesktop?.saveFile) {
        const res = await window.cadDesktop.saveFile({
          path: forceSaveAs ? null : doc.filePath,
          defaultName: `${doc.name}.cadlab.json`,
          content,
          filters: [{ name: 'Cad-Lab Drawing', extensions: ['json'] }, { name: 'AutoCAD DXF R2000', extensions: ['dxf'] }],
        })
        if (res) {
          updateDoc((d) => ({ ...d, name: res.name.replace(/\.(cadlab\.json|json|dxf)$/i, ''), filePath: res.path, dirty: false }))
          pushLog(`Saved: ${res.path}`)
        }
        return
      }
      const blob = new Blob([content], { type: 'application/json' })
      const a = document.createElement('a')
      a.href = URL.createObjectURL(blob)
      a.download = `${doc.name}.cadlab.json`
      a.click()
      URL.revokeObjectURL(a.href)
      updateDoc((d) => ({ ...d, dirty: false }))
      pushLog(`Downloaded ${doc.name}.cadlab.json`)
    },
    [doc, updateDoc, pushLog],
  )

  const handleExportDxf = useCallback(async () => {
    const dxf = exportDocToDxf(doc)
    if (window.cadDesktop?.saveFile) {
      const res = await window.cadDesktop.saveFile({
        path: null,
        defaultName: `${doc.name}.dxf`,
        content: dxf,
        filters: [{ name: 'AutoCAD DXF R2000', extensions: ['dxf'] }],
      })
      if (res) pushLog(`Exported DXF R2000: ${res.path}`)
      return
    }
    const blob = new Blob([dxf], { type: 'application/dxf' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `${doc.name}.dxf`
    a.click()
    URL.revokeObjectURL(a.href)
    pushLog(`Exported ${doc.name}.dxf (AC1015).`)
  }, [doc, pushLog])

  const loadOpenedText = useCallback(
    (name: string, content: string, path: string | null = null) => {
      try {
        if (name.toLowerCase().endsWith('.dxf')) {
          const parsed = importDxfFull(content, doc.layers)
          const nd: CadDocument = {
            ...createDocument(name.replace(/\.dxf$/i, ''), false),
            filePath: path,
            units: parsed.units ?? 'ft',
            entities: parsed.entities,
            customBlocks: Object.keys(parsed.customBlocks).length ? parsed.customBlocks : undefined,
          }
          setDocs((p) => [...p, nd])
          setActiveDocId(nd.id)
          const blkNote = Object.keys(parsed.customBlocks).length ? `, ${Object.keys(parsed.customBlocks).length} block(s)` : ''
          pushLog(`Opened DXF "${name}" (${parsed.entities.length} entities${blkNote}).`)
          return
        }
        const data = JSON.parse(content) as Partial<CadDocument>
        const nd: CadDocument = { ...createDocument((data.name || name).replace(/\.json$/i, ''), false), filePath: path, units: data.units ?? 'ft', entities: Array.isArray(data.entities) ? data.entities : [], layers: Array.isArray(data.layers) && data.layers.length ? data.layers : doc.layers }
        setDocs((p) => [...p, nd])
        setActiveDocId(nd.id)
        pushLog(`Opened "${name}" (${nd.entities.length} entities).`)
      } catch (err) {
        pushLog(`Open failed: ${err instanceof Error ? err.message : 'invalid file'}`)
      }
    },
    [doc.layers, pushLog],
  )

  const handleOpenFile = useCallback(async () => {
    if (window.cadDesktop?.openFile) {
      const res = await window.cadDesktop.openFile()
      if (res) loadOpenedText(res.name, res.content, res.path)
      return
    }
    fileInputRef.current?.click()
  }, [loadOpenedText])

  const activePlotTable = useMemo(() => getPlotTable(plot.plotStyle, doc.customPlotTables), [plot.plotStyle, doc.customPlotTables])

  const handleBatchPublish = useCallback(() => {
    const sheets = (['Layout1', 'Layout2'] as const).map((lt) => {
      const meta = getSheetMeta(doc, lt)
      const svgByViewport: Record<string, string> = {}
      for (const vp of meta.viewports) {
        svgByViewport[vp.id] = exportDocToSvg(doc, false, {
          plotTable: activePlotTable,
          frozenLayerIds: vp.frozenLayerIds,
          viewBox: computeViewportWorldBox(vp, doc.units),
          vpScaleDenom: vp.scaleDenom,
        })
      }
      return { meta, svgByViewport }
    })
    const html = buildBatchPublishHtml(doc, sheets, activePlotTable)
    const blob = new Blob([html], { type: 'text/html' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `${doc.name}_SheetSet.html`
    a.click()
    URL.revokeObjectURL(a.href)
    pushLog(`PUBLISH: exported ${sheets.length} sheet(s) (${activePlotTable.name}) as printable HTML bundle.`)
  }, [doc, activePlotTable, pushLog])

  const handleExecutePlot = useCallback(async () => {
    if (plot.printer === 'dxf') return handleExportDxf()
    if (plot.printer === 'svg') {
      const svg = exportDocToSvg(doc, plot.plotStyle === 'monochrome.ctb', { plotTable: activePlotTable })
      const blob = new Blob([svg], { type: 'image/svg+xml' })
      const a = document.createElement('a')
      a.href = URL.createObjectURL(blob)
      a.download = `${doc.name}.svg`
      a.click()
      URL.revokeObjectURL(a.href)
      pushLog(`Plotted ${doc.name}.svg (${plot.paperSize}, ${activePlotTable.name}).`)
      return
    }
    if (window.cadDesktop?.printToPdf) {
      const res = await window.cadDesktop.printToPdf({ paperSize: plot.paperSize.replace('ISO ', ''), landscape: plot.orientation === 'landscape', defaultName: `${doc.name}.pdf` })
      if (res) pushLog(`Plotted PDF: ${res.path}`)
      return
    }
    window.print()
    pushLog('Opened browser Print / Save as PDF dialog.')
  }, [plot, doc, activePlotTable, handleExportDxf, pushLog])

  const handleCopyClipboard = useCallback(() => {
    const items = doc.entities.filter((e) => selectedIds.has(e.id))
    if (!items.length) return pushLog('COPYCLIP: select object(s) first.')
    setClipboard(items)
    pushLog(`Copied ${items.length} object(s) to clipboard.`)
  }, [doc.entities, selectedIds, pushLog])

  const handlePasteClipboard = useCallback(() => {
    if (!clipboard.length) return pushLog('PASTECLIP: clipboard is empty.')
    const pasted = clipboard.map((e) => translateEntity({ ...e, id: nextId() }, 2.0, 2.0))
    commitEntities([...doc.entities, ...pasted], `Pasted ${pasted.length} object(s).`)
    setSelectedIds(new Set(pasted.map((e) => e.id)))
  }, [clipboard, doc.entities, commitEntities, pushLog])

  const handleEraseSelected = useCallback(() => {
    if (!selectedIds.size) return pushLog('ERASE: select object(s) first.')
    const locked = new Set(doc.layers.filter((l) => l.locked).map((l) => l.id))
    const next = doc.entities.filter((e) => !selectedIds.has(e.id) || locked.has(e.layerId))
    const diff = doc.entities.length - next.length
    setSelectedIds(new Set())
    commitEntities(next, `ERASE: removed ${diff} object(s).`)
  }, [selectedIds, doc.entities, doc.layers, commitEntities, pushLog])

  const handleExplodeSelected = useCallback(() => {
    if (!selectedIds.size) return pushLog('EXPLODE: select a polyline, rect, or block first.')
    const next: CadEntity[] = []
    let count = 0
    for (const e of doc.entities) {
      if (selectedIds.has(e.id)) {
        const parts = explodeEntity(e)
        next.push(...parts)
        count += parts.length
      } else next.push(e)
    }
    setSelectedIds(new Set())
    commitEntities(next, `EXPLODE → ${count} segment(s).`)
  }, [selectedIds, doc.entities, commitEntities, pushLog])

  useEffect(() => {
    const syncAi = () => setAiCfg(loadAiConfig())
    window.addEventListener('cadlab-ai-config-changed', syncAi)
    return () => window.removeEventListener('cadlab-ai-config-changed', syncAi)
  }, [])

  // Restore Electron desktop disk autosave if newer than localStorage
  useEffect(() => {
    if (!desktop) return
    let cancelled = false
    void loadAutosaveDesktop().then((disk) => {
      if (cancelled || !disk?.docs?.length) return
      const localTime = savedAt ? Date.parse(savedAt) : 0
      const diskTime = disk.savedAt ? Date.parse(disk.savedAt) : 0
      if (diskTime > localTime) {
        setDocs(disk.docs)
        setActiveDocId(disk.activeDocId)
        setSavedAt(disk.savedAt)
        pushLog(`Restored ${disk.docs.length} drawing(s) from desktop autosave (${formatSavedTime(disk.savedAt)}).`)
      }
    })
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [desktop])

  // Debounced local autosave on every change + immediate flush on tab close / hide
  useEffect(() => {
    const timer = window.setTimeout(() => {
      const ts = saveAutosave(docs, activeDocId)
      setSavedAt(ts)
    }, 350)
    return () => window.clearTimeout(timer)
  }, [docs, activeDocId])

  useEffect(() => {
    const flush = () => {
      saveAutosave(docsRef.current, activeIdRef.current)
    }
    const onVis = () => { if (document.visibilityState === 'hidden') flush() }
    window.addEventListener('beforeunload', flush)
    document.addEventListener('visibilitychange', onVis)
    return () => {
      window.removeEventListener('beforeunload', flush)
      document.removeEventListener('visibilitychange', onVis)
    }
  }, [])

  const applyAiPrompt = useCallback(
    async (prompt: string) => {
      if (isAiReady(aiCfg)) {
        const preset = getPreset(aiCfg.provider)
        pushLog(`AI (${preset.name} · ${aiCfg.model}) generating: "${prompt}"…`)
      }
      const res = await runPromptDesignPipeline({ cfg: aiCfg, doc, prompt })
      if (res.warnings.length > 0 && res.usedFallback) {
        pushLog(res.warnings[0])
      }
      const targetUnits = res.designIR?.units ?? doc.units
      const solidInfo =
        res.mode === '3d-solid' || res.mode === 'hybrid'
          ? ` | 3D bounds ${res.scene3d.span.x.toFixed(1)}×${res.scene3d.span.z.toFixed(1)}×${res.scene3d.span.y.toFixed(1)} ${targetUnits}, vol=${res.scene3d.totalVolume.toFixed(1)}`
          : ''
      const sourceTag = res.source === 'llm' ? `AI (${aiCfg.model})` : 'Local DesignIR'
      const logMsg = `${sourceTag}: ${res.summary}${solidInfo}`
      const label = logMsg.split(/[:—(]/)[0].trim().slice(0, 48) || 'AI Generate'
      updateDoc((d) => {
        const txDoc = commitEntityTransaction(d, res.proposedEntities, label).doc
        if (targetUnits !== txDoc.units) {
          return {
            ...txDoc,
            units: targetUnits,
            activeDimStyleId: targetUnits === 'mm' ? 'metric' : targetUnits === 'm' ? 'iso25' : 'arch-ft',
          }
        }
        return txDoc
      })
      pushLog(logMsg)
      requestAnimationFrame(() => handleZoomExtents(res.proposedEntities))
    },
    [aiCfg, doc, updateDoc, handleZoomExtents, pushLog],
  )

  const handleInlineAiSubmit = useCallback(
    async (entityId: string, prompt: string) => {
      const target = doc.entities.find((e) => e.id === entityId)
      const clean = prompt.trim()
      if (!target || !clean) return
      setInlineBusy(true)
      setInlineErr(null)
      try {
        const res = await aiEditCadElement(aiCfg, target, clean, doc.units)
        if (res.delete) {
          commitEntities(doc.entities.filter((e) => e.id !== entityId), `${res.viaAi ? `AI (${aiCfg.model})` : 'Local'}: ${res.summary}`)
          setSelectedIds(new Set())
        } else {
          commitEntities(
            doc.entities.map((e) => (e.id === entityId ? { ...e, ...res.patch } : e)),
            `${res.viaAi ? `AI (${aiCfg.model})` : 'Local'}: ${res.summary}`,
          )
        }
        setInlineEdit(null)
      } catch (err) {
        setInlineErr(err instanceof Error ? err.message : 'AI edit failed')
      } finally {
        setInlineBusy(false)
      }
    },
    [aiCfg, doc.entities, doc.units, commitEntities],
  )

  const handlePickHatch = useCallback(
    (pattern: HatchSwatch) => {
      setActiveHatch(pattern)
      const selRects = doc.entities.filter((e) => selectedIds.has(e.id) && e.type === 'rect')
      if (selRects.length > 0) {
        commitEntities(
          doc.entities.map((e) => (selectedIds.has(e.id) && e.type === 'rect' ? { ...e, hatchPattern: pattern } : e)),
          `HATCH applied (${pattern}) to ${selRects.length} region(s).`,
        )
        return
      }
      setTool('hatch')
      setDraftPoints([])
      pushLog(`Command: HATCH (${pattern}) — click a rectangle to fill.`)
    },
    [doc.entities, selectedIds, commitEntities, pushLog],
  )

  const handleSetVisualStyle = useCallback(
    (vs: VisualStyle) => {
      updateDoc((d) => ({ ...d, visualStyle: vs }))
      setWorkspaceMode(vs === '2D Wireframe' ? 'Drafting & Annotation' : '3D Modeling')
      pushLog(`Visual style → ${vs}`)
    },
    [updateDoc, pushLog],
  )

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Shift') setShiftHeld(true)
      const el = document.activeElement as HTMLElement | null
      const typing = el && (['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName) || el.isContentEditable)
      if (e.key === 'F8') { e.preventDefault(); setSettings((s) => ({ ...s, ortho: !s.ortho })); return }
      if (e.key === 'F3') { e.preventDefault(); setSettings((s) => ({ ...s, osnap: !s.osnap })); return }
      if (e.key === 'Escape') {
        if (quadTimerRef.current) window.clearTimeout(quadTimerRef.current)
        setQuadTarget(null)
        setTool('select'); setDraftPoints([]); setActiveBlock(null); setInlineEdit(null); setShowPlotModal(false); setShowMacroDlg(false); setShowXrefDlg(false); setShowBomDlg(false); setShowConstraintsDlg(false); setShowTracerDlg(false); setShowDiffDlg(false); setMarquee(null); setPairPick(null); setTrimTrail([]); setShowOsnapPop(false); setShowHistPop(false); setGuidedState(null); setGuidedPreview(null); setGestureWheel(null); rightGestureRef.current = null
        return
      }
      if (typing) {
        if (quadTimerRef.current) window.clearTimeout(quadTimerRef.current)
        setQuadTarget(null)
        return
      }
      if (e.key === ' ') {
        e.preventDefault()
        if (tool !== 'select' && draftPoints.length > 0) {
          finishMultiPoint()
          setDraftPoints([])
          setTool('select')
        } else {
          setTool(lastTool)
          setDraftPoints([])
          pushLog(`Command: ${lastTool.toUpperCase()} (repeat)`)
        }
        return
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') { e.preventDefault(); handleUndo() }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'y') { e.preventDefault(); handleRedo() }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); void handleSaveFile(e.shiftKey) }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'c') { e.preventDefault(); handleCopyClipboard() }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'v') { e.preventDefault(); handlePasteClipboard() }
      else if (e.key === 'Delete' || e.key === 'Backspace') handleEraseSelected()
    }
    const onKeyUp = (e: KeyboardEvent) => {
      if (e.key === 'Shift') setShiftHeld(false)
    }
    const onBlur = () => setShiftHeld(false)
    window.addEventListener('keydown', onKey)
    window.addEventListener('keyup', onKeyUp)
    window.addEventListener('blur', onBlur)
    return () => {
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('keyup', onKeyUp)
      window.removeEventListener('blur', onBlur)
    }
  }, [tool, draftPoints.length, lastTool, pushLog, handleUndo, handleRedo, handleSaveFile, handleCopyClipboard, handlePasteClipboard, handleEraseSelected])

  const screenToWorld = useCallback(
    (clientX: number, clientY: number): Vec2 => {
      const rect = svgRef.current?.getBoundingClientRect()
      if (!rect) return { x: 0, y: 0 }
      return {
        x: cam.cx + (clientX - rect.left - rect.width / 2) / cam.scale,
        y: cam.cy - (clientY - rect.top - rect.height / 2) / cam.scale,
      }
    },
    [cam],
  )

  const finishEntityAt = useCallback(
    (pt: Vec2) => {
      const layerId = doc.activeLayerId
      const base = {
        id: nextId(), layerId, color: 'ByLayer', linetype: 'ByLayer' as const,
        lineweight: 0, transparency: 0, material: 'ByLayer',
        thickness: layerId === 'walls' ? 9.0 : layerId === 'doors' ? 7 : 0,
      }

      if (tool === 'id_point') {
        pushLog(`ID: X = ${pt.x.toFixed(4)}, Y = ${pt.y.toFixed(4)}, Z = 0.0000`)
        return
      }
      if (tool === 'point') {
        commitEntities([...doc.entities, { ...base, type: 'point', x: pt.x, y: pt.y }], `POINT (${pt.x.toFixed(2)}, ${pt.y.toFixed(2)})`)
        return
      }
      if (tool === 'text') {
        setPromptModal({
          title: 'Add Text Annotation',
          label: 'Enter text:',
          defaultValue: 'Room Note',
          confirmText: 'Place',
          onConfirm: (label) =>
            commitEntities([...doc.entities, { ...base, type: 'text', layerId: 'text', x: pt.x, y: pt.y, text: label, fontSize: 0.85, label }], `TEXT "${label}"`),
        })
        return
      }
      if (tool === 'table') {
        const rows = 3, cols = 3, cw = 2.6, rh = 0.95
        const lines: CadEntity[] = [
          { ...base, id: nextId('tb'), type: 'rect', layerId: 'text', x: pt.x, y: pt.y, w: cols * cw, h: rows * rh, label: 'Schedule Table' },
          { ...base, id: nextId('tbt'), type: 'text', layerId: 'text', x: pt.x + (cols * cw) / 2, y: pt.y + rows * rh - 0.55, text: 'Door/Room Schedule', fontSize: 0.45 },
        ]
        for (let r = 1; r < rows; r++) lines.push({ ...base, id: nextId('tbl'), type: 'line', layerId: 'text', x: pt.x, y: pt.y + r * rh, x2: pt.x + cols * cw, y2: pt.y + r * rh })
        for (let c = 1; c < cols; c++) lines.push({ ...base, id: nextId('tbl'), type: 'line', layerId: 'text', x: pt.x + c * cw, y: pt.y, x2: pt.x + c * cw, y2: pt.y + rows * rh })
        commitEntities([...doc.entities, ...lines], 'TABLE 3×3 inserted.')
        return
      }
      if (tool === 'block_place' && activeBlock) {
        const def = getBlockDef(activeBlock)
        commitEntities(
          [...doc.entities, { ...base, type: 'block', layerId: def?.defaultLayer ?? layerId, blockName: activeBlock, x: pt.x, y: pt.y, rotation: 0, scale: 2.0, thickness: activeBlock === 'Door' ? 7 : 2.2, label: activeBlock }],
          `INSERT ${activeBlock} (${pt.x.toFixed(2)}, ${pt.y.toFixed(2)})`,
        )
        return
      }

      if (tool === 'copyguided') {
        if (!guidedState) {
          const picked = selectedIds.size > 0
            ? doc.entities.filter((e) => selectedIds.has(e.id))
            : (() => { const h = findTopHit(pt, 14 / cam.scale); return h ? [h] : [] })()
          if (!picked.length) return pushLog('COPYGUIDED: click or select entity to copy with guide alignment.')
          const { sourceAngle } = extractGuideForSources(picked, doc.entities)
          setGuidedState({ sourceIds: picked.map((e) => e.id), sourceAngle, autoBreak: true })
          setSelectedIds(new Set(picked.map((e) => e.id)))
          pushLog(`COPYGUIDED: picked ${picked.length} object(s). Move near any wall/line to auto-align & break!`)
          return
        }
        const sources = doc.entities.filter((e) => guidedState.sourceIds.includes(e.id))
        const placement = computeGuidedPlacement(sources, guidedState.sourceAngle, pt, doc.entities, 2.8, spatialIndexRef.current)
        const lockedIds = new Set(doc.layers.filter((l) => l.locked).map((l) => l.id))
        const res = applyGuidedCopyWithBreak(doc.entities, placement, lockedIds, guidedState.autoBreak)
        commitEntities(res.nextEntities, res.message)
        return
      }

      if (tool === 'hatch') {
        const res = createHatchAtPoint(pt, doc.entities, doc.layers, {
          pattern: activeHatch,
          layerId: 'hatch',
          scale: 1.0,
          angleDeg: 0,
          customPatLib,
        })
        if (res.status === 'HATCH_OK' && res.entity) {
          commitEntities([...doc.entities, res.entity], res.message)
          return
        }
        // Fallback: if user clicked directly on a rectangle outline, apply hatch fill directly
        const hit = findTopHit(pt, 12 / cam.scale)
        if (hit && hit.type === 'rect') {
          commitEntities(
            doc.entities.map((e) => (e.id === hit.id ? { ...e, hatchPattern: activeHatch } : e)),
            `HATCH (${activeHatch}) applied to ${hit.label ?? 'rectangle'}.`,
          )
          return
        }
        pushLog(res.message)
        return
      }

      if (['offset', 'array', 'fillet', 'chamfer', 'trim', 'extend'].includes(tool)) {
        const hit = findTopHit(pt, 14 / cam.scale)
        const lockedIds = new Set(doc.layers.filter((l) => l.locked).map((l) => l.id))

        if (tool === 'array' && modifyState.arrayMode === 'polar' && selectedIds.size > 0) {
          const sources = doc.entities.filter((e) => selectedIds.has(e.id))
          const res = buildArrayEntities(sources, {
            mode: 'polar',
            center: pt,
            count: modifyState.arrayCount,
            fillAngleDeg: modifyState.arrayFillDeg,
            rotateItems: modifyState.arrayRotate,
          })
          if (res.clones.length) commitEntities([...doc.entities, ...res.clones], res.message)
          else pushLog(res.message)
          return
        }

        if (!hit) return pushLog(`${tool.toUpperCase()}: click an entity.`)
        if (tool !== 'array' && lockedIds.has(hit.layerId)) {
          return pushLog(`${tool.toUpperCase()}: layer "${hit.layerId}" is locked.`)
        }

        if (tool === 'offset') {
          const res = offsetEntityPro(hit, modifyState.offsetDist, pt, modifyState.offsetJoin)
          if (res.ok) commitEntities([...doc.entities, res.entity], res.message)
          else pushLog(`OFFSET (${res.code}): ${res.reason}`)
        } else if (tool === 'array') {
          const sources = selectedIds.has(hit.id) ? doc.entities.filter((e) => selectedIds.has(e.id)) : [hit]
          if (modifyState.arrayMode === 'polar') {
            setSelectedIds(new Set(sources.map((s) => s.id)))
            pushLog('ARRAY Polar: now click rotation center point.')
          } else {
            const res = buildArrayEntities(sources, {
              mode: 'rect',
              rows: modifyState.arrayRows,
              cols: modifyState.arrayCols,
              rowSpacing: modifyState.arrayDy,
              colSpacing: modifyState.arrayDx,
            })
            if (res.clones.length) commitEntities([...doc.entities, ...res.clones], res.message)
            else pushLog(res.message)
          }
        } else if (tool === 'trim') {
          if (shiftHeld) {
            const ext = extendEntityToNearest(hit, doc.entities, pt)
            if (ext) commitEntities(doc.entities.map((e) => (e.id === hit.id ? ext : e)), 'POWER-EXTEND line to boundary.')
            else pushLog('EXTEND: no boundary ahead of entity.')
          } else {
            const res = trimEntityAtIntersections(hit, doc.entities, pt, true)
            if (res.ok) {
              const remSet = new Set(res.removeIds)
              commitEntities([...doc.entities.filter((e) => !remSet.has(e.id)), ...res.addEntities], res.message)
            } else {
              pushLog(`TRIM: ${res.reason}`)
            }
          }
        } else if (tool === 'extend') {
          const ext = extendEntityToNearest(hit, doc.entities, pt)
          if (ext) commitEntities(doc.entities.map((e) => (e.id === hit.id ? ext : e)), 'EXTEND line to boundary.')
          else pushLog('EXTEND: no boundary ahead of line.')
        } else if (tool === 'fillet' || tool === 'chamfer') {
          if (hit.type === 'rect' && !pairPick) {
            const res = tool === 'fillet'
              ? filletTwoEntities(hit, hit, pt, pt, modifyState.filletRadius)
              : chamferTwoEntities(hit, hit, pt, pt, modifyState.chamferD1, modifyState.chamferD2)
            if (res.ok) {
              const remSet = new Set(res.removeIds)
              commitEntities([...doc.entities.filter((e) => !remSet.has(e.id)), ...res.addEntities], res.message)
            } else pushLog(`${tool.toUpperCase()}: ${res.reason}`)
            return
          }
          if (!pairPick) {
            setPairPick({ id: hit.id, pt })
            pushLog(`${tool.toUpperCase()}: 1st line picked — now click 2nd line.`)
          } else {
            const first = entityMapRef.current.get(pairPick.id)
            setPairPick(null)
            if (!first) return pushLog(`${tool.toUpperCase()}: 1st entity missing.`)
            if (lockedIds.has(first.layerId)) return pushLog(`${tool.toUpperCase()}: 1st entity layer is locked.`)
            const res = tool === 'fillet'
              ? filletTwoEntities(first, hit, pairPick.pt, pt, modifyState.filletRadius)
              : chamferTwoEntities(first, hit, pairPick.pt, pt, modifyState.chamferD1, modifyState.chamferD2)
            if (res.ok) {
              const remSet = new Set(res.removeIds)
              commitEntities([...doc.entities.filter((e) => !remSet.has(e.id)), ...res.addEntities], res.message)
            } else pushLog(`${tool.toUpperCase()}: ${res.reason}`)
          }
        }
        return
      }

      const pts = [...draftPoints, pt]
      if (tool === 'dim_angular') {
        if (pts.length === 3) {
          const deg = computeAngleDeg(pts[0], pts[1], pts[2])
          commitEntities(
            [...doc.entities, { ...base, type: 'angular_dim', layerId: 'dimensions', color: '#4ade80', x: pts[0].x, y: pts[0].y, x2: pts[1].x, y2: pts[1].y, x3: pts[2].x, y3: pts[2].y, label: `${deg.toFixed(1)}°` }],
            `DIMANGULAR = ${deg.toFixed(1)}°`,
          )
          setDraftPoints([])
        } else {
          setDraftPoints(pts)
          pushLog(pts.length === 1 ? 'Specify first ray endpoint:' : 'Specify second ray endpoint:')
        }
        return
      }

      if (tool === 'line' && pts.length === 2) {
        commitEntities([...doc.entities, { ...base, type: 'line', x: pts[0].x, y: pts[0].y, x2: pts[1].x, y2: pts[1].y }], `LINE len=${dist(pts[0], pts[1]).toFixed(2)} ${doc.units} (continue, C=close, Esc/Right-click=end)`)
        setDraftPoints([pts[1]])
        setLastTool('line')
      } else if (tool === 'leader' && pts.length === 2) {
        const p0 = pts[0]
        const p1 = pts[1]
        setPromptModal({
          title: 'Leader Callout',
          label: 'Callout text:',
          defaultValue: 'Note',
          confirmText: 'Place',
          onConfirm: (note) =>
            commitEntities([...doc.entities, { ...base, type: 'leader', layerId: 'dimensions', x: p0.x, y: p0.y, x2: p1.x, y2: p1.y, text: note, fontSize: 0.6 }], `LEADER "${note}"`),
        })
        setDraftPoints([])
      } else if (tool === 'rect' && pts.length === 2) {
        const x = Math.min(pts[0].x, pts[1].x), y = Math.min(pts[0].y, pts[1].y)
        const w = Math.abs(pts[1].x - pts[0].x), h = Math.abs(pts[1].y - pts[0].y)
        if (w > 0.1 && h > 0.1) commitEntities([...doc.entities, { ...base, type: 'rect', x, y, w, h }], `RECT ${w.toFixed(1)}×${h.toFixed(1)}`)
        setDraftPoints([])
      } else if (tool === 'revcloud' && pts.length === 2) {
        const x = Math.min(pts[0].x, pts[1].x), y = Math.min(pts[0].y, pts[1].y)
        const w = Math.max(1.2, Math.abs(pts[1].x - pts[0].x)), h = Math.max(1.0, Math.abs(pts[1].y - pts[0].y))
        commitEntities([...doc.entities, { ...base, type: 'revcloud', layerId: 'dimensions', color: '#4ade80', x, y, w, h, label: 'Revision Cloud' }], `REVCLOUD ${w.toFixed(1)}×${h.toFixed(1)}`)
        setDraftPoints([])
      } else if (tool === 'circle' && pts.length === 2) {
        const r = Math.max(0.2, dist(pts[0], pts[1]))
        commitEntities([...doc.entities, { ...base, type: 'circle', x: pts[0].x, y: pts[0].y, r }], `CIRCLE r=${r.toFixed(2)}`)
        setDraftPoints([])
      } else if (tool === 'polygon' && pts.length === 2) {
        const r = Math.max(0.3, dist(pts[0], pts[1]))
        commitEntities([...doc.entities, { ...base, type: 'polygon', x: pts[0].x, y: pts[0].y, r, sides: 6, points: polygonPoints(pts[0].x, pts[0].y, r, 6), closed: true }], `POLYGON 6 sides r=${r.toFixed(2)}`)
        setDraftPoints([])
      } else if (tool === 'ellipse' && pts.length === 2) {
        commitEntities([...doc.entities, { ...base, type: 'ellipse', x: pts[0].x, y: pts[0].y, rx: Math.max(0.2, Math.abs(pts[1].x - pts[0].x)), ry: Math.max(0.2, Math.abs(pts[1].y - pts[0].y)) }], 'ELLIPSE created.')
        setDraftPoints([])
      } else if (tool === 'arc' && pts.length === 2) {
        const r = Math.max(0.3, dist(pts[0], pts[1]))
        const ang = Math.atan2(pts[1].y - pts[0].y, pts[1].x - pts[0].x)
        commitEntities([...doc.entities, { ...base, type: 'arc', x: pts[0].x, y: pts[0].y, r, startAngle: ang, endAngle: ang + Math.PI / 2 }], `ARC r=${r.toFixed(2)}`)
        setDraftPoints([])
      } else if ((tool === 'dimension' || tool === 'dim_aligned') && pts.length === 2) {
        commitEntities([...doc.entities, { ...base, type: 'dimension', layerId: 'dimensions', color: '#f8fafc', x: pts[0].x, y: pts[0].y, x2: pts[1].x, y2: pts[1].y, dimStyleId: doc.activeDimStyleId, dimOffset: 1.6 }], `${tool === 'dim_aligned' ? 'DIMALIGNED' : 'DIMLINEAR'} ${dist(pts[0], pts[1]).toFixed(2)}`)
        setDraftPoints([])
      } else if (tool === 'measure_dist' && pts.length === 2) {
        const d = dist(pts[0], pts[1])
        pushLog(`DIST = ${doc.units === 'ft' ? formatFeetInches(d) : `${d.toFixed(3)} ${doc.units}`} (ΔX=${(pts[1].x - pts[0].x).toFixed(2)}, ΔY=${(pts[1].y - pts[0].y).toFixed(2)})`)
        setDraftPoints([])
      } else if ((tool === 'move' || tool === 'stretch') && pts.length === 2) {
        const dx = pts[1].x - pts[0].x, dy = pts[1].y - pts[0].y
        commitEntities(doc.entities.map((e) => (selectedIds.has(e.id) ? translateEntity(e, dx, dy) : e)), `${tool.toUpperCase()} Δ=(${dx.toFixed(2)}, ${dy.toFixed(2)})`)
        setDraftPoints([]); setTool('select')
      } else if (tool === 'copy' && pts.length === 2) {
        const dx = pts[1].x - pts[0].x, dy = pts[1].y - pts[0].y
        const clones = doc.entities.filter((e) => selectedIds.has(e.id)).map((e) => translateEntity({ ...e, id: nextId() }, dx, dy))
        commitEntities([...doc.entities, ...clones], `COPY ${clones.length} object(s).`)
        setDraftPoints([])
      } else if (tool === 'rotate' && pts.length === 2) {
        const ang = Math.atan2(pts[1].y - pts[0].y, pts[1].x - pts[0].x)
        commitEntities(doc.entities.map((e) => (selectedIds.has(e.id) ? rotateEntity(e, pts[0], ang) : e)), `ROTATE ${((ang * 180) / Math.PI).toFixed(1)}°`)
        setDraftPoints([]); setTool('select')
      } else if (tool === 'mirror' && pts.length === 2) {
        const clones = doc.entities.filter((e) => selectedIds.has(e.id)).map((e) => mirrorEntity(e, pts[0], pts[1]))
        commitEntities([...doc.entities, ...clones], `MIRROR ${clones.length} object(s).`)
        setDraftPoints([])
      } else if (tool === 'scale' && pts.length === 2) {
        const factor = Math.max(0.25, Math.min(4, dist(pts[0], pts[1]) / 3))
        commitEntities(doc.entities.map((e) => (selectedIds.has(e.id) ? scaleEntity(e, pts[0], factor) : e)), `SCALE ×${factor.toFixed(2)}`)
        setDraftPoints([]); setTool('select')
      } else {
        setDraftPoints(pts)
      }
    },
    [tool, doc, activeBlock, activeHatch, customPatLib, draftPoints, selectedIds, cam.scale, findTopHit, modifyState, pairPick, shiftHeld, guidedState, commitEntities, pushLog],
  )

  const finishMultiPoint = useCallback(() => {
    if (tool === 'measure_area' && draftPoints.length >= 3) {
      let sum = 0
      for (let i = 0; i < draftPoints.length; i++) {
        const a = draftPoints[i], b = draftPoints[(i + 1) % draftPoints.length]
        sum += a.x * b.y - b.x * a.y
      }
      pushLog(`AREA = ${(Math.abs(sum) / 2).toFixed(2)} sq ${doc.units}`)
      setDraftPoints([])
      return
    }
    if ((tool === 'polyline' || tool === 'spline') && draftPoints.length >= 2) {
      commitEntities([...doc.entities, { id: nextId(), type: tool, layerId: doc.activeLayerId, color: 'ByLayer', linetype: 'ByLayer', lineweight: 0, transparency: 0, material: 'ByLayer', thickness: 0, points: draftPoints, closed: false }], `${tool.toUpperCase()} (${draftPoints.length} pts)`)
      setDraftPoints([])
    }
  }, [tool, draftPoints, doc, commitEntities, pushLog])

  const handleUtility = useCallback(
    (action: string) => {
      const sel = doc.entities.find((e) => selectedIds.has(e.id))
      if (action === 'measure') { setTool('measure_dist'); setDraftPoints([]); pushLog('Command: DIST — pick 2 points.') }
      else if (action === 'id') { setTool('id_point'); pushLog('Command: ID — click a point.') }
      else if (action === 'area') { setTool('measure_area'); setDraftPoints([]); pushLog('Command: AREA — click vertices, double-click to finish.') }
      else if (action === 'list') {
        if (sel) {
          const extra =
            sel.type === 'hatch' && sel.hatchCentroid && sel.hatchInertia
              ? ` | centroid=(${sel.hatchCentroid.x.toFixed(2)}, ${sel.hatchCentroid.y.toFixed(2)}) | Ixx=${sel.hatchInertia.ixx.toFixed(2)}, Iyy=${sel.hatchInertia.iyy.toFixed(2)}`
              : sel.type === 'block' && sel.attribs
                ? ` | attribs=${JSON.stringify(sel.attribs)}`
                : ''
          pushLog(`LIST: ${sel.type.toUpperCase()} | layer=${sel.layerId} | len=${entityLength(sel).toFixed(2)} | area=${entityArea(sel).toFixed(2)}${extra}`)
        } else {
          pushLog(`LIST: ${doc.entities.length} objects across ${doc.layers.length} layers (select one for details).`)
        }
      } else if (action === 'check') {
        pushLog(auditDrawing(doc))
      } else if (action === 'ai') {
        setPromptModal({
          title: 'AI Floor Plan Generator',
          label: 'Describe your floor plan or diagram (e.g. 3BHK 36x24):',
          defaultValue: '3BHK 36x24',
          confirmText: 'Generate',
          onConfirm: (prompt) => void applyAiPrompt(prompt),
        })
      }
    },
    [doc, selectedIds, pushLog, applyAiPrompt],
  )

  const handleLoadTemplate = useCallback(
    (tpl: '30x20' | '36x24' | '15x10m') => {
      const ents = tpl === '36x24' ? build36x24Plan() : tpl === '15x10m' ? build15x10MetricPlan() : buildStarterFloorPlan(30, 20, 2)
      const name = tpl === '36x24' ? 'Plan_36x24' : tpl === '15x10m' ? 'Metric_15x10m' : 'Drawing_30x20'
      const units = tpl === '15x10m' ? 'm' : 'ft'
      const nd: CadDocument = { ...createDocument(name, false), units, activeDimStyleId: units === 'm' ? 'iso25' : 'arch-ft', entities: ents }
      setDocs((prev) => [...prev, nd])
      setActiveDocId(nd.id)
      setSelectedIds(new Set())
      setDraftPoints([])
      setTimeout(() => {
        const rect = svgRef.current?.getBoundingClientRect()
        if (!rect) return
        const b = drawingBBox(ents)
        const bw = Math.max(8, b.maxX - b.minX + (units === 'm' ? 2.5 : 5))
        const bh = Math.max(6, b.maxY - b.minY + (units === 'm' ? 2.5 : 5))
        setCam({ cx: (b.minX + b.maxX) / 2, cy: (b.minY + b.maxY) / 2, scale: Math.max(0.005, Math.min(80, Math.min(rect.width / bw, rect.height / bh) * 0.86)) })
      }, 40)
      pushLog(`Opened template "${name}" (${ents.length} entities, ${units}).`)
    },
    [pushLog],
  )

  const handleRunBlockify = useCallback(() => {
    const lockedIds = new Set(doc.layers.filter((l) => l.locked).map((l) => l.id))
    const res = runBlockify(doc.entities, lockedIds, Object.keys(doc.customBlocks ?? {}).length)
    if (res.blocksCreated > 0) {
      updateDoc((d) => {
        const merged = { ...(d.customBlocks ?? {}), ...res.newBlocks }
        return commitEntityTransaction({ ...d, customBlocks: merged }, res.entities, `Blockify (${res.blocksCreated} blk)`).doc
      })
      setSelectedIds(new Set())
    }
    pushLog(res.summary)
  }, [doc.entities, doc.layers, doc.customBlocks, updateDoc, pushLog])

  const handleQuadAction = useCallback(
    (act: QuadAction, target: CadEntity) => {
      setQuadTarget(null)
      setSelectedIds(new Set([target.id]))
      if (act.kind === 'tool') {
        setTool(act.tool)
        setDraftPoints([])
        setPairPick(null)
        pushLog(`Quad → ${act.label.toUpperCase()}`)
      } else if (act.cmd === 'delete') {
        const locked = new Set(doc.layers.filter((l) => l.locked).map((l) => l.id))
        if (locked.has(target.layerId)) return pushLog(`Layer "${target.layerId}" is locked.`)
        commitEntities(doc.entities.filter((e) => e.id !== target.id), `ERASE ${target.type}`)
        setSelectedIds(new Set())
      } else if (act.cmd === 'explode') {
        const parts = explodeEntity(target)
        commitEntities([...doc.entities.filter((e) => e.id !== target.id), ...parts], `EXPLODE → ${parts.length} segment(s).`)
        setSelectedIds(new Set())
      } else if (act.cmd === 'hatch_dlg') {
        setShowHatchDlg(true)
      } else if (act.cmd === 'blockify') {
        handleRunBlockify()
      }
    },
    [doc.entities, doc.layers, commitEntities, pushLog, handleRunBlockify],
  )

  const handleGroupSelected = useCallback(() => {
    if (selectedIds.size < 2) return pushLog('GROUP: select 2 or more objects (Shift+click).')
    const gid = nextId('grp')
    commitEntities(doc.entities.map((e) => (selectedIds.has(e.id) ? { ...e, groupId: gid } : e)), `GROUP: linked ${selectedIds.size} object(s) (${gid}).`)
  }, [selectedIds, doc.entities, commitEntities, pushLog])

  const activeSolve = lastSolveState && lastSolveState.docId === doc.id ? lastSolveState.report : null

  const handleAddConstraint = useCallback(
    (type: SketchConstraintType, value?: number) => {
      const sel = Array.from(selectedIds)
      const binary = type === 'coincident' || type === 'parallel' || type === 'perpendicular' || type === 'equal'
      if (binary && sel.length < 2) {
        return pushLog(`CONSTRAINT ${type.toUpperCase()}: select 2 entities first (Shift+click).`)
      }
      if (!sel.length) {
        return pushLog(`CONSTRAINT ${type.toUpperCase()}: select an entity first.`)
      }
      const ea = doc.entities.find((e) => e.id === sel[0])
      if (!ea) return
      const nc: SketchConstraint = {
        id: nextId('c'),
        type,
        a: sel[0],
        ...(binary ? { b: sel[1] } : {}),
        ...(type === 'fix' ? { fixPoint: { x: ea.x ?? 0, y: ea.y ?? 0 } } : {}),
        ...(type === 'distance' ? { value: value ?? Math.max(0.5, entityLength(ea) || 10) } : {}),
        ...(type === 'radius' ? { value: value ?? Math.max(0.2, ea.r ?? 5) } : {}),
        ...(type === 'angle' ? { value: value ?? 45 } : {}),
      }
      updateDoc((d) => ({ ...d, dirty: true, constraints: [...(d.constraints ?? []), nc] }))
      setShowConstraintsDlg(true)
      pushLog(`Added ${type.toUpperCase()}${nc.value !== undefined ? `=${nc.value}` : ''} constraint (${nc.id}).`)
    },
    [selectedIds, doc.entities, updateDoc, pushLog],
  )

  const handleSolveConstraints = useCallback(
    (overrideConstraints?: SketchConstraint[]) => {
      const list = overrideConstraints ?? doc.constraints ?? []
      const res = solveSketchConstraints(doc.entities, list)
      setLastSolveState({ docId: doc.id, report: res })
      if (res.status !== 'conflict' && list.length > 0) {
        updateDoc((d) => commitEntityTransaction({ ...d, constraints: list }, res.updatedEntities, 'Parametric Solve').doc)
      } else if (overrideConstraints) {
        updateDoc((d) => ({ ...d, dirty: true, constraints: list }))
      }
      pushLog(res.message)
    },
    [doc.id, doc.entities, doc.constraints, updateDoc, pushLog],
  )

  const handleDeleteConstraint = useCallback(
    (id: string) => {
      const next = (doc.constraints ?? []).filter((c) => c.id !== id)
      updateDoc((d) => ({ ...d, dirty: true, constraints: next }))
      if (next.length === 0) setLastSolveState(null)
      else handleSolveConstraints(next)
      pushLog(`Removed constraint ${id}.`)
    },
    [doc.constraints, updateDoc, handleSolveConstraints, pushLog],
  )

  const handleRunMacro = useCallback(
    (mode: 'js' | 'lisp', code: string, dryRun = false) => {
      const res = runCadScript(doc, mode, code, { dryRun })
      const added = res.addedCount
      const modified = res.modifiedCount ?? 0
      const deleted = res.deletedCount ?? 0
      const touched = added + modified + deleted
      if (res.ok && !dryRun && touched > 0) {
        updateDoc((d) => commitEntityTransaction(d, res.entities, `Macro (${mode.toUpperCase()}) +${added}/~${modified}/-${deleted}`).doc)
        requestAnimationFrame(() => handleZoomExtents(res.entities))
      }
      pushLog(
        res.ok
          ? `${dryRun ? '[DRY RUN] ' : ''}MACRO (${mode.toUpperCase()}): +${added} added, ~${modified} modified, -${deleted} deleted.`
          : `MACRO ERROR${res.errorLine ? ` (line ${res.errorLine})` : ''}: ${res.error}`,
      )
      return {
        ok: res.ok,
        logs: res.logs,
        error: res.error,
        errorLine: res.errorLine,
        addedCount: added,
        modifiedCount: modified,
        deletedCount: deleted,
        durationMs: res.durationMs,
        steps: res.steps,
        dryRun: res.dryRun,
      }
    },
    [doc, updateDoc, handleZoomExtents, pushLog],
  )

  const handleAttachXref = useCallback(
    (name: string, content: string) => {
      try {
        const xr = parseXrefFileContent(name, content, doc.layers)
        updateDoc((d) => ({ ...d, dirty: true, xrefs: [...d.xrefs, xr] }))
        pushLog(`XREF attached "${name}" (${xr.entityCount} entities, locked underlay).`)
      } catch (err) {
        pushLog(`XREF attach failed: ${err instanceof Error ? err.message : 'invalid file'}`)
      }
    },
    [doc.layers, updateDoc, pushLog],
  )

  const bomRows = useMemo(() => buildBomSchedule(doc), [doc])

  const docSnapshots = snapshotsByDoc[doc.id] ?? []
  const activeDiff = diffOverlay && diffOverlay.docId === doc.id ? diffOverlay.report : null

  const handleSaveSnapshot = useCallback(
    (label?: string) => {
      const snap = createSnapshot(doc, label)
      setSnapshotsByDoc((prev) => ({ ...prev, [doc.id]: pushSnapshotRing(prev[doc.id] ?? [], snap) }))
      pushLog(`SNAPSHOT saved: "${snap.label}" (${snap.entityCount} entities).`)
    },
    [doc, pushLog],
  )

  const handleCompareEntities = useCallback(
    (baseEntities: CadEntity[], baseLabel: string) => {
      const report = computeDrawingDiff(baseEntities, doc.entities, { baseLabel, targetLabel: doc.name })
      setDiffOverlay({ docId: doc.id, report })
      pushLog(report.summary)
    },
    [doc.id, doc.entities, doc.name, pushLog],
  )

  const handleCompareFile = useCallback(
    (name: string, content: string) => {
      try {
        let ents: CadEntity[] = []
        if (name.toLowerCase().endsWith('.dxf')) {
          ents = importDxfFull(content, doc.layers).entities
        } else {
          const parsed = JSON.parse(content) as { entities?: CadEntity[] }
          if (Array.isArray(parsed.entities)) ents = parsed.entities
        }
        handleCompareEntities(ents, name)
      } catch (err) {
        pushLog(`DIFF file parse failed: ${err instanceof Error ? err.message : 'invalid file'}`)
      }
    },
    [doc.layers, handleCompareEntities, pushLog],
  )

  const handleRestoreSnapshot = useCallback(
    (snap: DrawingSnapshot) => {
      commitEntities(
        snap.entities.map((e) => ({
          ...e,
          points: e.points ? e.points.map((p) => ({ ...p })) : undefined,
          attribs: e.attribs ? { ...e.attribs } : undefined,
        })),
        `RESTORE snapshot "${snap.label}" (${snap.entityCount} entities).`,
      )
      setDiffOverlay(null)
      setTimeout(handleZoomExtents, 40)
    },
    [commitEntities, handleZoomExtents],
  )

  const handleInsertTraced = useCallback(
    (tracedEntities: CadEntity[], underlay: RasterUnderlay | null, summary: string) => {
      updateDoc((d) => {
        const hasTraced = d.layers.some((l) => l.id === 'traced')
        const layers = hasTraced
          ? d.layers
          : [...d.layers, { id: 'traced', name: 'TRACED', color: '#22d3ee', visible: true, frozen: false, locked: false, linetype: 'Continuous' as const, lineweight: 0.35 }]
        const nextRasters = underlay ? [...(d.rasters ?? []), underlay] : d.rasters
        return commitEntityTransaction({ ...d, layers, rasters: nextRasters }, [...d.entities, ...tracedEntities], 'Image Trace').doc
      })
      setShowTracerDlg(false)
      pushLog(summary)
      setTimeout(handleZoomExtents, 50)
    },
    [updateDoc, pushLog, handleZoomExtents],
  )

  const handleApplyHomePlan = useCallback(
    (plan: HomePlanResult, openIn3DSplit: boolean) => {
      updateDoc((d) => {
        const mergedLayers = ensureToolkitLayers(d.layers)
        const baseDoc: CadDocument = {
          ...d,
          layers: mergedLayers,
          units: plan.units,
          activeDimStyleId: plan.units === 'mm' ? 'metric' : plan.units === 'm' ? 'iso25' : 'arch-ft',
        }
        return commitEntityTransaction(baseDoc, plan.entities, `Home Plan (${plan.typology.toUpperCase()})`).doc
      })
      if (openIn3DSplit) setVpMode('2v')
      setShowToolkitsDlg(false)
      pushLog(`TOOLKIT HOME: ${plan.summary}`)
      requestAnimationFrame(() => handleZoomExtents(plan.entities))
    },
    [updateDoc, pushLog, handleZoomExtents],
  )

  const handleInsertScheduleTable = useCallback(
    (csvTitle: string, rows: string[][]) => {
      if (!rows.length) return
      const b = drawingBBox(doc.entities)
      const scale = doc.units === 'mm' ? 1000 : doc.units === 'ft' ? 1 : 0.35
      const ox = Number.isFinite(b.maxX) ? b.maxX + 3 * scale : 0
      const oy = Number.isFinite(b.maxY) ? b.maxY : 12 * scale
      const cols = Math.max(1, rows[0].length)
      const cw = 3.6 * scale
      const rh = 1.05 * scale
      const totalH = (rows.length + 1) * rh
      const base = {
        layerId: 'schedule',
        color: 'ByLayer',
        linetype: 'ByLayer' as const,
        lineweight: 0,
        transparency: 0,
        material: 'ByLayer',
        thickness: 0,
      }
      const ents: CadEntity[] = [
        { ...base, id: nextId('sch'), type: 'rect', x: ox, y: oy - totalH, w: cols * cw, h: totalH, label: csvTitle },
        { ...base, id: nextId('sch'), type: 'text', x: ox + (cols * cw) / 2, y: oy - rh * 0.65, text: csvTitle, fontSize: 0.52 * scale },
      ]
      rows.forEach((row, rIdx) => {
        const yLine = oy - rh * (rIdx + 1)
        const yText = yLine - rh * 0.65
        ents.push({ ...base, id: nextId('sch'), type: 'line', x: ox, y: yLine, x2: ox + cols * cw, y2: yLine })
        row.forEach((cell, cIdx) => {
          ents.push({ ...base, id: nextId('sch'), type: 'text', x: ox + cw * (cIdx + 0.5), y: yText, text: String(cell).slice(0, 22), fontSize: (rIdx === 0 ? 0.42 : 0.36) * scale })
        })
      })
      for (let c = 1; c < cols; c++) {
        ents.push({ ...base, id: nextId('sch'), type: 'line', x: ox + c * cw, y: oy - rh, x2: ox + c * cw, y2: oy - totalH })
      }
      updateDoc((d) => commitEntityTransaction({ ...d, layers: ensureToolkitLayers(d.layers) }, [...d.entities, ...ents], csvTitle).doc)
      setShowToolkitsDlg(false)
      pushLog(`Inserted "${csvTitle}" (${rows.length - 1} rows).`)
      requestAnimationFrame(() => handleZoomExtents([...doc.entities, ...ents]))
    },
    [doc.entities, doc.units, updateDoc, pushLog, handleZoomExtents],
  )

  const handleInsertBomTable = useCallback(
    (rows: BomRow[]) => {
      if (!rows.length) return
      const b = drawingBBox(doc.entities)
      const ox = Number.isFinite(b.maxX) ? b.maxX + 3 : 0
      const oy = Number.isFinite(b.maxY) ? b.maxY : 12
      const cw = 3.2
      const cols = 4
      const rh = 1.05
      const totalH = (rows.length + 2) * rh
      const base = {
        layerId: 'text',
        color: 'ByLayer',
        linetype: 'ByLayer' as const,
        lineweight: 0,
        transparency: 0,
        material: 'ByLayer',
        thickness: 0,
      }
      const ents: CadEntity[] = [
        { ...base, id: nextId('bom'), type: 'rect', x: ox, y: oy - totalH, w: cols * cw, h: totalH, label: 'BOM Schedule' },
        { ...base, id: nextId('bom'), type: 'text', x: ox + (cols * cw) / 2, y: oy - rh * 0.65, text: `BOM SCHEDULE (${doc.name})`, fontSize: 0.55 },
        { ...base, id: nextId('bom'), type: 'line', x: ox, y: oy - rh, x2: ox + cols * cw, y2: oy - rh },
        { ...base, id: nextId('bom'), type: 'text', x: ox + cw * 0.5, y: oy - rh * 1.65, text: 'BLOCK', fontSize: 0.42 },
        { ...base, id: nextId('bom'), type: 'text', x: ox + cw * 1.5, y: oy - rh * 1.65, text: 'MARK', fontSize: 0.42 },
        { ...base, id: nextId('bom'), type: 'text', x: ox + cw * 2.5, y: oy - rh * 1.65, text: 'QTY', fontSize: 0.42 },
        { ...base, id: nextId('bom'), type: 'text', x: ox + cw * 3.5, y: oy - rh * 1.65, text: 'SPEC', fontSize: 0.42 },
      ]
      rows.forEach((r, idx) => {
        const yLine = oy - rh * (idx + 2)
        const yText = yLine - rh * 0.65
        ents.push(
          { ...base, id: nextId('bom'), type: 'line', x: ox, y: yLine, x2: ox + cols * cw, y2: yLine },
          { ...base, id: nextId('bom'), type: 'text', x: ox + cw * 0.5, y: yText, text: r.blockName, fontSize: 0.38 },
          { ...base, id: nextId('bom'), type: 'text', x: ox + cw * 1.5, y: yText, text: r.mark, fontSize: 0.38 },
          { ...base, id: nextId('bom'), type: 'text', x: ox + cw * 2.5, y: yText, text: String(r.count), fontSize: 0.38 },
          { ...base, id: nextId('bom'), type: 'text', x: ox + cw * 3.5, y: yText, text: r.sampleSize.slice(0, 12), fontSize: 0.34 },
        )
      })
      for (let c = 1; c < cols; c++) {
        ents.push({ ...base, id: nextId('bom'), type: 'line', x: ox + c * cw, y: oy - rh, x2: ox + c * cw, y2: oy - totalH })
      }
      commitEntities([...doc.entities, ...ents], `BOM schedule (${rows.length} rows) inserted.`)
      setShowBomDlg(false)
      setTimeout(handleZoomExtents, 40)
    },
    [doc.entities, doc.name, commitEntities, handleZoomExtents],
  )

  const handleCommandSubmit = useCallback(
    (rawInput?: string) => {
      const raw = (rawInput ?? cmdInput).trim()
      if (quadTimerRef.current) window.clearTimeout(quadTimerRef.current)
      setQuadTarget(null)
      if (!raw) return finishMultiPoint()
      setCmdInput('')
      if (/^ai\s+/i.test(raw)) return applyAiPrompt(raw.replace(/^ai\s+/i, ''))
      const lastPt = draftPoints[draftPoints.length - 1] ?? null
      const lower = raw.toLowerCase()
      // Close active Polyline / Line loop with "C"
      if ((lower === 'c' || lower === 'close') && draftPoints.length >= 2 && (tool === 'polyline' || tool === 'spline')) {
        commitEntities([...doc.entities, { id: nextId(), type: tool, layerId: doc.activeLayerId, color: 'ByLayer', linetype: 'ByLayer', lineweight: 0, transparency: 0, material: 'ByLayer', thickness: 0, points: draftPoints, closed: true }], `${tool.toUpperCase()} closed (${draftPoints.length} pts).`)
        setDraftPoints([])
        return
      }
      // Direct-distance entry: plain number like "12" draws exact length along cursor angle!
      const numVal = Number(raw)
      if (Number.isFinite(numVal) && numVal > 0 && lastPt && ['line', 'polyline', 'spline', 'circle', 'polygon', 'arc', 'move', 'copy', 'stretch', 'dimension', 'dim_aligned'].includes(tool)) {
        const dx = cursorWorld.x - lastPt.x
        const dy = cursorWorld.y - lastPt.y
        const ang = Math.hypot(dx, dy) > 1e-4 ? Math.atan2(dy, dx) : 0
        finishEntityAt({ x: lastPt.x + Math.cos(ang) * numVal, y: lastPt.y + Math.sin(ang) * numVal })
        return
      }
      const coord = parseCoordInput(raw, lastPt)
      if (coord && tool !== 'select') return finishEntityAt(coord)

      const key = lower
      if (key === 'check' || key === 'audit') return handleUtility('check')
      if (key === 'list' || key === 'li') return handleUtility('list')
      const found = COMMAND_ALIASES[key]
      if (!found) return pushLog(`Unknown command "${raw}". Type HELP.`)
      if (found.action === 'tool' && found.tool) {
        setTool(found.tool); if (found.tool !== 'select') setLastTool(found.tool); setDraftPoints([]); setMatchSource(null); setPairPick(null); setTrimTrail([]); setGuidedState(null); setGuidedPreview(null); pushLog(`Command: ${found.label}`)
      } else if (found.cmd === 'erase') handleEraseSelected()
      else if (found.cmd === 'explode') handleExplodeSelected()
      else if (found.cmd === 'group') handleGroupSelected()
      else if (found.cmd === 'dimstyle') setShowDimStyleDlg(true)
      else if (found.cmd === 'hatch_dialog') setShowHatchDlg(true)
      else if (found.cmd === 'design_center') setShowDesignCenter(true)
      else if (found.cmd === 'insert_dialog') setShowInsertDlg(true)
      else if (found.cmd === 'undo') handleUndo()
      else if (found.cmd === 'redo') handleRedo()
      else if (found.cmd === 'zoom_extents') handleZoomExtents()
      else if (found.cmd === 'save') void handleSaveFile(false)
      else if (found.cmd === 'open') void handleOpenFile()
      else if (found.cmd === 'new') handleNewDoc()
      else if (found.cmd === 'plot') setShowPlotModal(true)
      else if (found.cmd === 'export_dxf') void handleExportDxf()
      else if (found.cmd === 'toggle_3d') handleSetVisualStyle(doc.visualStyle === '2D Wireframe' ? 'Shaded with Edges' : '2D Wireframe')
      else if (found.cmd === 'layers') setShowLeftPalette(true)
      else if (found.cmd === 'blocks') setShowInsertDlg(true)
      else if (found.cmd === 'osnap_settings') setShowOsnapPop((v) => !v)
      else if (found.cmd === 'history') setShowHistPop((v) => !v)
      else if (found.cmd === 'blockify') handleRunBlockify()
      else if (found.cmd === 'toggle_quad') {
        setQuadEnabled((v) => { pushLog(`Quad Cursor → ${!v ? 'ON' : 'OFF'}`); return !v })
        setQuadTarget(null)
      }
      else if (found.cmd === 'toggle_gestures') {
        setGesturesEnabled((v) => { pushLog(`Mouse Gestures → ${!v ? 'ON' : 'OFF'}`); return !v })
        setGestureWheel(null)
      }
      else if (found.cmd === 'layout_view') {
        updateDoc((d) => ({ ...d, layout: d.layout === 'Model' ? 'Layout1' : 'Layout2' }))
        pushLog('Switched to Paper Space Layout (MVIEW).')
      }
      else if (found.cmd === 'publish_all') handleBatchPublish()
      else if (found.cmd === 'import_pat') patInputRef.current?.click()
      else if (found.cmd === 'solve_constraints') { setShowConstraintsDlg(true); handleSolveConstraints() }
      else if (found.cmd === 'constraints_panel') setShowConstraintsDlg((v) => !v)
      else if (found.cmd === 'macro_console') setShowMacroDlg(true)
      else if (found.cmd === 'xref_manager') setShowXrefDlg(true)
      else if (found.cmd === 'bom_dialog') setShowBomDlg(true)
      else if (found.cmd === 'image_tracer') setShowTracerDlg(true)
      else if (found.cmd === 'activity_diff') setShowDiffDlg(true)
      else if (found.cmd === 'home_toolkit') { setToolkitsTab('home'); setShowToolkitsDlg(true) }
      else if (found.cmd === 'boq_toolkit') { setToolkitsTab('boq'); setShowToolkitsDlg(true) }
      else if (found.cmd === 'attrib_dialog') {
        const selBlk = doc.entities.find((e) => selectedIds.has(e.id) && e.type === 'block')
        if (selBlk) pushLog(`ATTRIB: edit tags for ${selBlk.blockName ?? 'block'} in Right Dock → Block / Attributes.`)
        else setShowBomDlg(true)
      }
      else if (found.cmd === 'diag') {
        const st = spatialIndexRef.current.stats()
        pushLog(`DIAG: R-Tree entities=${st.entities}, boxes=${st.boxes}, height=${st.height}, queries=${st.queries}, lastCandidates=${st.lastCandidates} | txPast=${doc.txPast?.length ?? 0}, txFuture=${doc.txFuture?.length ?? 0}`)
      }
      else if (found.cmd === 'help') pushLog(COMMAND_HELP)
    },
    [cmdInput, draftPoints, tool, doc.visualStyle, doc.txPast?.length, doc.txFuture?.length, doc.entities, selectedIds, finishMultiPoint, applyAiPrompt, finishEntityAt, handleUtility, pushLog, handleEraseSelected, handleExplodeSelected, handleGroupSelected, handleRunBlockify, handleBatchPublish, handleSolveConstraints, updateDoc, handleUndo, handleRedo, handleZoomExtents, handleSaveFile, handleOpenFile, handleNewDoc, handleExportDxf, handleSetVisualStyle],
  )

  const handleCanvasPointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    if (rightGestureRef.current?.active) {
      const { ox, oy } = rightGestureRef.current
      if (Math.hypot(e.clientX - ox, e.clientY - oy) >= GESTURE_DEAD_ZONE_PX || gestureWheel) {
        setGestureWheel({ ox, oy, cx: e.clientX, cy: e.clientY })
      }
      return
    }
    if (panDragRef.current) {
      const dx = (e.clientX - panDragRef.current.startX) / cam.scale
      const dy = (e.clientY - panDragRef.current.startY) / cam.scale
      setCam((c) => ({ ...c, cx: panDragRef.current!.cx - dx, cy: panDragRef.current!.cy + dy }))
      return
    }
    const raw = screenToWorld(e.clientX, e.clientY)
    if (trimDragRef.current?.active) {
      const st = trimDragRef.current
      const prev = st.lastPt
      if (dist(prev, raw) > 0.12) {
        const lockedIds = new Set(doc.layers.filter((l) => l.locked).map((l) => l.id))
        const extMode = e.shiftKey || shiftHeld
        const sweep = powerTrimSweep(st.liveEntities, prev, raw, lockedIds, extMode, spatialIndexRef.current)
        st.lastPt = raw
        if (extMode) st.extendMode = true
        setTrimTrail((t) => [...t.slice(-60), raw])
        if (sweep.changed) {
          st.count += sweep.count
          st.liveEntities = sweep.nextEntities
          spatialIndexRef.current.bulkLoad(sweep.nextEntities)
          updateDoc((d) => ({ ...d, dirty: true, entities: sweep.nextEntities }))
        }
      }
      return
    }
    if (gripDragRef.current) {
      const { entityId, grip } = gripDragRef.current
      updateDoc((d) => ({
        ...d,
        dirty: true,
        entities: d.entities.map((ent) => {
          if (ent.id !== entityId) return ent
          if (ent.type === 'line' && grip === 'p1') return { ...ent, x: raw.x, y: raw.y }
          if (ent.type === 'line' && grip === 'p2') return { ...ent, x2: raw.x, y2: raw.y }
          if (ent.type === 'rect' && grip === 'br') return { ...ent, w: Math.max(0.2, raw.x - (ent.x ?? 0)), h: Math.max(0.2, raw.y - (ent.y ?? 0)) }
          if (ent.type === 'circle' && grip === 'r') return { ...ent, r: Math.max(0.2, dist({ x: ent.x ?? 0, y: ent.y ?? 0 }, raw)) }
          return ent
        }),
      }))
      return
    }
    const anchor = draftPoints[draftPoints.length - 1] ?? null
    const sn = findSnapPro(raw, doc.entities, doc.layers, settings, 14 / cam.scale, {
      anchor,
      index: spatialIndexRef.current,
      entityMap: entityMapRef.current,
    })
    setSnap(sn)
    const rect = svgRef.current?.getBoundingClientRect()
    if (rect) setCursorScreen({ x: e.clientX - rect.left, y: e.clientY - rect.top })
    const nextW = applyOrthoPolar(sn ? sn.point : raw, anchor, settings)
    setCursorWorld(nextW)
    if (tool === 'copyguided' && guidedState) {
      const sources = doc.entities.filter((ent) => guidedState.sourceIds.includes(ent.id))
      if (sources.length) {
        setGuidedPreview(computeGuidedPlacement(sources, guidedState.sourceAngle, nextW, doc.entities, 2.8, spatialIndexRef.current))
      }
    } else if (guidedPreview) {
      setGuidedPreview(null)
    }
    if (marquee) {
      setMarquee({ ...marquee, b: raw })
      setQuadTarget(null)
    } else if (quadEnabled && tool === 'select' && !draftPoints.length) {
      if (quadTimerRef.current) window.clearTimeout(quadTimerRef.current)
      const cx = e.clientX
      const cy = e.clientY
      quadTimerRef.current = window.setTimeout(() => {
        const hovered = findTopHit(raw, 14 / cam.scale)
        if (hovered) setQuadTarget({ entityId: hovered.id, x: cx, y: cy })
        else setQuadTarget(null)
      }, 320)
    }
  }

  const finishPointerInteractions = (ev?: React.PointerEvent<SVGSVGElement>) => {
    if (rightGestureRef.current?.active) {
      const { ox, oy } = rightGestureRef.current
      rightGestureRef.current = null
      const wasWheel = Boolean(gestureWheel)
      setGestureWheel(null)
      if (wasWheel && ev) {
        const idx = resolveGestureIndex(ev.clientX - ox, ev.clientY - oy)
        if (idx !== null) {
          const item = DEFAULT_GESTURES[idx]
          if (item.action.kind === 'tool') {
            setTool(item.action.tool)
            setDraftPoints([])
            setPairPick(null)
            pushLog(`Gesture → ${item.label.toUpperCase()}`)
          } else if (item.action.cmd === 'undo') {
            handleUndo()
          } else if (item.action.cmd === 'zoom_extents') {
            handleZoomExtents()
          }
        }
      }
      return
    }
    panDragRef.current = null
    if (gripDragRef.current) {
      const before = gripStartEntitiesRef.current
      gripDragRef.current = null
      gripStartEntitiesRef.current = null
      if (before) {
        updateDoc((d) => commitEntityTransaction({ ...d, entities: before }, d.entities, 'Grip Edit').doc)
      }
    }
    if (trimDragRef.current?.active) {
      const st = trimDragRef.current
      trimDragRef.current = null
      setTrimTrail([])
      if (st.count > 0) {
        const label = st.extendMode ? `PowerExtend (${st.count})` : `PowerTrim (${st.count})`
        updateDoc((d) => commitEntityTransaction({ ...d, entities: st.startEntities }, st.liveEntities, label).doc)
        pushLog(`${label} completed.`)
      }
    }
    finishMarqueeSelect()
  }

  const finishMarqueeSelect = () => {
    if (!marquee) return
    const { a, b } = marquee
    const dx = Math.abs(b.x - a.x)
    const dy = Math.abs(b.y - a.y)
    setMarquee(null)
    if (dx < 0.15 && dy < 0.15) return
    const minX = Math.min(a.x, b.x), maxX = Math.max(a.x, b.x)
    const minY = Math.min(a.y, b.y), maxY = Math.max(a.y, b.y)
    const isWindow = b.x >= a.x // left->right = blue window (fully inside), right->left = green crossing (intersects)
    const candIds = spatialIndexRef.current.searchEntityIds({ minX, minY, maxX, maxY })
    const picked: string[] = []
    for (const id of candIds) {
      const ent = entityMapRef.current.get(id)
      if (!ent) continue
      const eb = entityBBox(ent)
      const match = isWindow
        ? eb.minX >= minX && eb.maxX <= maxX && eb.minY >= minY && eb.maxY <= maxY
        : eb.maxX >= minX && eb.minX <= maxX && eb.maxY >= minY && eb.minY <= maxY
      if (match) picked.push(ent.id)
    }
    setSelectedIds(new Set(picked))
    if (picked.length) pushLog(`${isWindow ? 'WINDOW' : 'CROSSING'} select: ${picked.length} object(s).`)
  }

  const handleCanvasPointerDown = (e: React.PointerEvent<SVGSVGElement>) => {
    if (e.button === 2 && gesturesEnabled) {
      if (quadTimerRef.current) window.clearTimeout(quadTimerRef.current)
      setQuadTarget(null)
      rightGestureRef.current = { ox: e.clientX, oy: e.clientY, active: true }
      return
    }
    if (e.button === 1 || tool === 'pan') {
      panDragRef.current = { startX: e.clientX, startY: e.clientY, cx: cam.cx, cy: cam.cy }
      return
    }
    if (e.button !== 0) return
    if (quadTimerRef.current) window.clearTimeout(quadTimerRef.current)
    setQuadTarget(null)
    const pt = snap ? snap.point : applyOrthoPolar(screenToWorld(e.clientX, e.clientY), draftPoints[draftPoints.length - 1] ?? null, settings)
    if (tool === 'trim') {
      const hit = findTopHit(pt, 12 / cam.scale)
      if (!hit) {
        const startPt = screenToWorld(e.clientX, e.clientY)
        trimDragRef.current = { active: true, lastPt: startPt, startEntities: doc.entities, liveEntities: doc.entities, count: 0, extendMode: e.shiftKey || shiftHeld }
        setTrimTrail([startPt])
        return
      }
      finishEntityAt(pt)
      return
    }
    if (tool === 'matchprop') {
      const hit = findTopHit(pt, 12 / cam.scale)
      if (!hit) return pushLog('MATCHPROP: click an entity.')
      if (!matchSource) {
        setMatchSource(hit)
        pushLog(`MATCHPROP source picked (${hit.layerId}). Now click target entity.`)
      } else {
        commitEntities(
          doc.entities.map((ent) =>
            ent.id === hit.id
              ? { ...ent, layerId: matchSource.layerId, color: matchSource.color, linetype: matchSource.linetype, lineweight: matchSource.lineweight }
              : ent,
          ),
          `MATCHPROP applied layer "${matchSource.layerId}" & style.`,
        )
      }
      return
    }
    if (tool === 'select') {
      const hit = findTopHit(pt, 12 / cam.scale)
      if (!hit) {
        setSelectedIds(new Set())
        setMarquee({ a: screenToWorld(e.clientX, e.clientY), b: screenToWorld(e.clientX, e.clientY) })
      } else if (e.shiftKey) setSelectedIds((prev) => { const s = new Set(prev); if (s.has(hit.id)) s.delete(hit.id); else s.add(hit.id); return s })
      else setSelectedIds(new Set([hit.id]))
      return
    }
    finishEntityAt(pt)
  }

  const visibleLayerIds = useMemo(() => new Set(doc.layers.filter((l) => l.visible && !l.frozen).map((l) => l.id)), [doc.layers])
  const selectedEntity = useMemo(() => (selectedIds.size === 1 ? doc.entities.find((e) => selectedIds.has(e.id)) ?? null : null), [doc.entities, selectedIds])
  const dimStyle = useMemo(() => doc.dimStyles.find((s) => s.id === doc.activeDimStyleId) ?? doc.dimStyles[0], [doc.dimStyles, doc.activeDimStyleId])

  const vb = useMemo(() => {
    const rect = svgRef.current?.getBoundingClientRect()
    const w = (rect?.width ?? 760) / cam.scale
    const h = (rect?.height ?? 420) / cam.scale
    return { x: cam.cx - w / 2, y: cam.cy - h / 2, w, h }
  }, [cam])

  const propBounds = useMemo(() => {
    if (!selectedEntity) return { x: cam.cx, y: cam.cy, w: vb.w, h: vb.h }
    const b = entityBBox(selectedEntity)
    return { x: (b.minX + b.maxX) / 2, y: (b.minY + b.maxY) / 2, w: b.maxX - b.minX, h: b.maxY - b.minY }
  }, [selectedEntity, cam.cx, cam.cy, vb.w, vb.h])

  const ribbonBtn = (t: CadTool, label: string, icon: CadIconName, compact = false) => (
    <button
      type="button"
      title={label}
      onClick={() => { setTool(t); setDraftPoints([]); setPairPick(null); setTrimTrail([]); pushLog(`Command: ${label.toUpperCase()}`) }}
      className={`flex shrink-0 items-center justify-center rounded whitespace-nowrap transition ${
        compact ? 'h-[26px] gap-1 px-1.5 text-[9.5px]' : 'h-[54px] min-w-[40px] flex-col gap-1 px-1 text-[9px] leading-none'
      } ${
        tool === t ? 'bg-[#1e3a5f] text-white ring-1 ring-[#3b82f6]' : 'text-[#cbd5e1] hover:bg-[#1f293d] hover:text-white'
      }`}
    >
      <CadIcon name={icon} size={compact ? 14 : 20} />
      <span>{label}</span>
    </button>
  )

  const ribbonPanel = (title: string, children: React.ReactNode, last = false) => (
    <div className={`flex shrink-0 flex-col justify-between ${last ? '' : 'border-r border-[#273145] pr-2'}`}>
      <div className="flex flex-1 items-center gap-1">{children}</div>
      <span className="mt-0.5 text-center text-[8.5px] leading-none tracking-wide text-[#7c889e]">{title}</span>
    </div>
  )

  const ribbonLargeBtn = (label: string, icon: CadIconName, onClick: () => void, active = false, title?: string) => (
    <button
      type="button"
      title={title ?? label}
      onClick={onClick}
      className={`flex h-[54px] min-w-[48px] shrink-0 flex-col items-center justify-center gap-1 rounded px-2 text-[9px] leading-none whitespace-nowrap transition ${
        active ? 'bg-[#1d4ed8] font-medium text-white' : 'text-[#cbd5e1] hover:bg-[#1f293d] hover:text-white'
      }`}
    >
      <CadIcon name={icon} size={20} />
      <span>{label}</span>
    </button>
  )

  const ribbonActionBtn = (label: string, icon: CadIconName, onClick: () => void, accent = false, title?: string) => (
    <button
      type="button"
      title={title ?? label}
      onClick={onClick}
      className={`flex h-[26px] shrink-0 items-center justify-center gap-1 rounded px-1.5 text-[9.5px] whitespace-nowrap transition ${
        accent ? 'bg-[#2563eb] font-semibold text-white hover:bg-[#1d4ed8]' : 'bg-[#1f293d] text-[#e2e8f0] hover:bg-[#2a3852]'
      }`}
    >
      <CadIcon name={icon} size={13} />
      <span>{label}</span>
    </button>
  )

  return (
    <div className="flex h-full w-full flex-col overflow-hidden bg-[#0e1118] text-[#e2e8f0] select-none">
      <input ref={fileInputRef} type="file" accept=".json,.dxf" className="hidden" onChange={(e) => {
        const f = e.target.files?.[0]; if (!f) return
        const r = new FileReader(); r.onload = () => loadOpenedText(f.name, String(r.result ?? '')); r.readAsText(f); e.target.value = ''
      }} />
      <input ref={patInputRef} type="file" accept=".pat" className="hidden" onChange={(e) => {
        const f = e.target.files?.[0]; if (!f) return
        const r = new FileReader()
        r.onload = () => {
          const parsed = parsePatText(String(r.result ?? ''))
          const names = Object.keys(parsed)
          if (!names.length) return pushLog(`IMPORTPAT: no valid patterns found in "${f.name}".`)
          setCustomPatLib((prev) => ({ ...prev, ...parsed }))
          pushLog(`IMPORTPAT: loaded ${names.length} pattern(s) (${names.slice(0, 5).join(', ')}).`)
        }
        r.readAsText(f)
        e.target.value = ''
      }} />

      {/* Title Bar */}
      <header className="flex h-9 shrink-0 items-center justify-between border-b border-[#252c3b] bg-[#0b0e14] px-2.5 text-xs" style={desktop ? ({ WebkitAppRegion: 'drag' } as React.CSSProperties) : undefined}>
        <div className="flex items-center gap-2" style={{ WebkitAppRegion: 'no-drag' } as React.CSSProperties}>
          {onBackToLanding && !desktop && (
            <button type="button" onClick={onBackToLanding} className="rounded px-1.5 py-0.5 text-[#8892a6] hover:bg-[#1e2433] hover:text-white">←</button>
          )}
          <div className="grid h-5 w-5 place-items-center rounded-[4px] bg-gradient-to-br from-[#dc2626] to-[#991b1b] text-[11px] font-black text-white">C</div>
          <div className="hidden items-center gap-0.5 border-r border-[#252c3b] pr-2 text-[#cbd5e1] sm:flex">
            <button type="button" title="New Drawing" aria-label="New Drawing" onClick={handleNewDoc} className="rounded p-1 hover:bg-[#1e2433] hover:text-white"><CadIcon name="new" size={15} /></button>
            <button type="button" title="Open File" aria-label="Open File" onClick={() => void handleOpenFile()} className="rounded p-1 hover:bg-[#1e2433] hover:text-white"><CadIcon name="open" size={15} /></button>
            <button type="button" title="Save (Ctrl+S)" aria-label="Save (Ctrl+S)" onClick={() => void handleSaveFile(false)} className="rounded p-1 hover:bg-[#1e2433] hover:text-white"><CadIcon name="save" size={15} /></button>
            <button type="button" title="Plot - Model" aria-label="Plot - Model" onClick={() => setShowPlotModal(true)} className="rounded p-1 hover:bg-[#1e2433] hover:text-white"><CadIcon name="plot" size={15} /></button>
            <button type="button" title="Undo (Ctrl+Z)" aria-label="Undo (Ctrl+Z)" onClick={handleUndo} className="rounded p-1 hover:bg-[#1e2433] hover:text-white"><CadIcon name="undo" size={15} /></button>
            <button type="button" title="Redo (Ctrl+Y)" aria-label="Redo (Ctrl+Y)" onClick={handleRedo} className="rounded p-1 hover:bg-[#1e2433] hover:text-white"><CadIcon name="redo" size={15} /></button>
            <button type="button" title="Transaction History & R-Tree Stats (HIST)" onClick={() => setShowHistPop((v) => !v)} className={`shrink-0 whitespace-nowrap rounded px-1.5 py-0.5 text-[9.5px] font-medium ${showHistPop ? 'bg-[#1e3a5f] text-white' : 'text-[#93c5fd] hover:bg-[#1e2433]'}`}>
              Hist{doc.txPast?.length ? ` (${doc.txPast.length})` : ''}
            </button>
          </div>
          <span className="min-w-0 truncate whitespace-nowrap font-semibold tracking-tight text-white">
            Cad-Lab 2026 <span className="font-normal text-[#8892a6]">- {doc.name}.dxf{doc.dirty ? '*' : ''}</span>
          </span>
        </div>

        <form onSubmit={(e) => { e.preventDefault(); handleCommandSubmit(searchQuery); setSearchQuery('') }} className="hidden w-40 shrink-0 lg:block xl:w-64" style={{ WebkitAppRegion: 'no-drag' } as React.CSSProperties}>
          <input value={searchQuery} onChange={(e) => setSearchQuery(e.target.value)} placeholder="Type a keyword or phrase..." className="w-full rounded border border-[#2c3445] bg-[#151a24] px-2.5 py-1 text-[11px] text-white outline-none placeholder:text-[#64748b] focus:border-[#3b82f6]" />
        </form>

        <div className="flex shrink-0 items-center gap-2" style={{ WebkitAppRegion: 'no-drag' } as React.CSSProperties}>
          <button
            type="button"
            onClick={() => setShowAiModal(true)}
            title={isAiReady(aiCfg) ? `AI Connected: ${getPreset(aiCfg.provider).name} (${aiCfg.model})` : 'Configure AI API Key (OpenRouter, OpenAI, Gemini, Groq, NVIDIA, Ollama)'}
            className={`flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border px-2 py-0.5 text-[10.5px] font-medium transition ${
              isAiReady(aiCfg)
                ? 'border-[#14532d] bg-[#052e16]/70 text-[#86efac] hover:border-[#22c55e]'
                : 'border-[#713f12] bg-[#2a1f0b]/80 text-[#fde047] hover:border-[#eab308]'
            }`}
          >
            <span className={`h-1.5 w-1.5 rounded-full ${isAiReady(aiCfg) ? 'bg-[#4ade80]' : 'bg-[#facc15]'}`} />
            <span>{isAiReady(aiCfg) ? getPreset(aiCfg.provider).name.replace('Google ', '').replace(' NIM', '') : 'AI Key'}</span>
          </button>
          <UpdateButton desktop={desktop} />
          <div className="flex items-center gap-1.5 rounded-full bg-[#151a24] py-0.5 pl-0.5 pr-2.5 text-[11px] text-[#e2e8f0]">
            <span className="grid h-5 w-5 place-items-center rounded-full bg-[#0284c7] text-[10px] font-bold text-white">N</span>
            <span>Niss54</span>
          </div>
          {desktop && (
            <div className="flex items-center gap-0.5 pl-1">
              <button type="button" onClick={() => void window.cadDesktop?.minimize?.()} className="px-2 py-0.5 text-[#9aa0a6] hover:bg-[#1e2433] hover:text-white">─</button>
              <button type="button" onClick={() => void window.cadDesktop?.maximize?.()} className="px-2 py-0.5 text-[#9aa0a6] hover:bg-[#1e2433] hover:text-white">□</button>
              <button type="button" onClick={() => void window.cadDesktop?.close?.()} className="px-2 py-0.5 text-[#9aa0a6] hover:bg-[#b91c1c] hover:text-white">✕</button>
            </div>
          )}
        </div>
      </header>

      {/* Ribbon Tabs + Collapse Toggle (AutoCAD 2026 style) */}
      <nav className="flex h-7 shrink-0 items-center gap-0.5 overflow-x-auto border-b border-[#252c3b] bg-[#12161f] px-2 text-[11px]">
        {RIBBON_TABS.map((tab) => (
          <button
            key={tab}
            type="button"
            onClick={() => {
              setRibbonTab(tab)
              setRibbonCollapsed(false)
              if (tab === 'Insert') setShowLeftPalette(true)
            }}
            className={`whitespace-nowrap border-b-2 px-2 py-1 transition ${
              ribbonTab === tab ? 'border-[#3b82f6] bg-[#1a2232] font-medium text-white' : 'border-transparent text-[#8892a6] hover:text-white'
            }`}
          >
            {tab}
          </button>
        ))}
        <div className="ml-auto flex shrink-0 items-center gap-1.5 pl-2">
          {nativeCaps?.rustParser && (
            <span className="hidden rounded bg-[#0f2b1d] px-1.5 py-0.5 text-[9.5px] text-[#4ade80] lg:inline">
              Rust + C++ Native
            </span>
          )}
          <button
            type="button"
            title={ribbonCollapsed ? 'Expand Ribbon' : 'Minimize Ribbon'}
            aria-label={ribbonCollapsed ? 'Expand Ribbon' : 'Minimize Ribbon'}
            onClick={() => setRibbonCollapsed((c) => !c)}
            className="grid h-5 w-5 place-items-center rounded text-[#94a3b8] hover:bg-[#1e2636] hover:text-white"
          >
            <CadIcon name={ribbonCollapsed ? 'chevron_down' : 'chevron_up'} size={13} />
          </button>
        </div>
      </nav>

      {/* Compact AutoCAD 2026 Vector Ribbon Toolbar — fits 1280px+ with zero clipping */}
      {!ribbonCollapsed && (
      <section className="flex h-[82px] shrink-0 items-stretch gap-2 overflow-x-auto overflow-y-hidden border-b border-[#252c3b] bg-[#171c27] px-2 py-1.5">
        {ribbonTab === 'Home' && (
          <>
            {ribbonPanel(
              'Modify',
              <>
                <button
                  type="button"
                  onClick={() => { setTool('select'); setDraftPoints([]) }}
                  className={`flex h-[54px] shrink-0 flex-col items-center justify-center gap-1 rounded px-2 text-[9px] font-medium leading-none transition ${
                    tool === 'select' ? 'bg-[#1d4ed8] text-white' : 'bg-[#101622] text-[#cbd5e1] hover:bg-[#1f293d]'
                  }`}
                >
                  <CadIcon name="select" size={20} />
                  <span>Select</span>
                </button>
                <div className="grid shrink-0 grid-cols-5 gap-0.5">
                  {ribbonBtn('move', 'Move', 'move', true)}
                  {ribbonBtn('copy', 'Copy', 'copy', true)}
                  {ribbonBtn('scale', 'Scale', 'scale', true)}
                  {ribbonBtn('rotate', 'Rotate', 'rotate', true)}
                  {ribbonBtn('mirror', 'Mirror', 'mirror', true)}
                  {ribbonBtn('trim', 'Trim', 'trim', true)}
                  {ribbonBtn('extend', 'Extend', 'extend', true)}
                  {ribbonBtn('fillet', 'Fillet', 'fillet', true)}
                  {ribbonBtn('chamfer', 'Chamfer', 'chamfer', true)}
                  {ribbonBtn('array', 'Array', 'array', true)}
                </div>
              </>,
            )}

            {ribbonPanel(
              'Draw',
              <div className="flex shrink-0 items-center gap-0.5">
                {ribbonBtn('line', 'Line', 'line')}
                {ribbonBtn('polyline', 'Polyline', 'polyline')}
                {ribbonBtn('circle', 'Circle', 'circle')}
                {ribbonBtn('arc', 'Arc', 'arc')}
                {ribbonBtn('rect', 'Rect', 'rect')}
                {ribbonBtn('revcloud', 'Cloud', 'revcloud')}
              </div>,
            )}

            {ribbonPanel(
              'Annotation',
              <div className="flex shrink-0 items-center gap-0.5">
                {ribbonBtn('text', 'Text', 'text')}
                {ribbonBtn('dimension', 'Dim', 'dimension')}
                {ribbonBtn('leader', 'Leader', 'leader')}
                {ribbonBtn('table', 'Table', 'table')}
                {ribbonLargeBtn('Style', 'dimstyle', () => setShowDimStyleDlg(true), false, 'Dimension Style Manager')}
              </div>,
            )}

            {ribbonPanel(
              'Layers & Block',
              <div className="flex shrink-0 flex-col gap-0.5">
                <select
                  value={doc.activeLayerId}
                  onChange={(e) => updateDoc((d) => ({ ...d, activeLayerId: e.target.value }))}
                  className="h-[26px] w-[112px] rounded border border-[#2f394e] bg-[#0c1017] px-1.5 text-[10px] text-white"
                >
                  {doc.layers.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
                </select>
                <div className="flex items-center gap-0.5">
                  {ribbonActionBtn('Insert', 'insert', () => setShowInsertDlg(true))}
                  {ribbonActionBtn('Hatch', 'hatch', () => setShowHatchDlg(true))}
                </div>
              </div>,
            )}

            {ribbonPanel(
              'Utilities',
              <div className="flex shrink-0 flex-col gap-0.5">
                <div className="flex items-center gap-0.5">
                  {ribbonActionBtn('Match', 'matchprop', () => { setTool('matchprop'); setMatchSource(null); pushLog('MATCHPROP: click source object.') }, tool === 'matchprop')}
                  {ribbonActionBtn('Blockify', 'insert', handleRunBlockify, false, 'Auto-convert repeated geometry into blocks (BLOCKIFY)')}
                </div>
                <div className="flex items-center gap-0.5">
                  {ribbonActionBtn('Guided', 'copy', () => { setTool('copyguided'); setGuidedState(null); setGuidedPreview(null); pushLog('COPYGUIDED: click an object near a wall/line.') }, tool === 'copyguided', 'CopyGuided: auto-align & auto-break walls (CG)')}
                  {ribbonActionBtn('Design Ctr', 'design_center', () => setShowDesignCenter(true))}
                  {ribbonActionBtn('Toolkits', 'grid', () => { setToolkitsTab('home'); setShowToolkitsDlg(true) }, showToolkitsDlg, 'A-to-Z Toolkits & Real Home Design Studio (HOME / TOOLKITS / BOQ)')}
                </div>
              </div>,
            )}

            {ribbonPanel(
              'Clipboard',
              <div className="flex shrink-0 flex-col gap-0.5">
                {ribbonActionBtn('Copy', 'copy', handleCopyClipboard)}
                {ribbonActionBtn('Paste', 'new', handlePasteClipboard)}
              </div>,
            )}

            {ribbonPanel(
              'View / Output',
              <div className="grid shrink-0 grid-cols-2 gap-0.5">
                {ribbonActionBtn('Fit', 'fit', handleZoomExtents)}
                {ribbonActionBtn(
                  doc.visualStyle === '2D Wireframe' ? '3D' : '2D',
                  'cube_3d',
                  () => handleSetVisualStyle(doc.visualStyle === '2D Wireframe' ? 'Shaded with Edges' : '2D Wireframe'),
                  doc.visualStyle !== '2D Wireframe',
                  'Toggle 2D / 3D View',
                )}
                {ribbonActionBtn('Plot', 'plot', () => setShowPlotModal(true), true)}
                {ribbonActionBtn('DXF', 'dxf', () => void handleExportDxf())}
              </div>,
              true,
            )}
          </>
        )}

        {ribbonTab === 'Insert' && (
          <>
            {ribbonPanel('Blocks', <>{ribbonLargeBtn('Insert', 'insert', () => setShowInsertDlg(true), true, 'Insert Block')}{ribbonLargeBtn('Design Ctr', 'design_center', () => setShowDesignCenter(true))}{ribbonLargeBtn('Palettes', 'palettes', () => setShowLeftPalette(true))}{ribbonLargeBtn('BOM', 'table', () => setShowBomDlg(true), false, 'BOM / Block Schedule (BOM)')}</>)}
            {ribbonPanel('References', <>{ribbonLargeBtn('XREF', 'design_center', () => setShowXrefDlg(true), doc.xrefs.length > 0, 'External Reference Underlays (XREF)')}{ribbonLargeBtn('Trace', 'rect', () => setShowTracerDlg(true), Boolean(doc.rasters?.length), 'Image Tracer: PNG/JPG → vector walls (TRACE)')}{ribbonLargeBtn('Open', 'open', () => void handleOpenFile(), false, 'Open DXF / JSON')}{ribbonLargeBtn('New', 'new', handleNewDoc)}</>)}
            {ribbonPanel('Templates', <>{ribbonLargeBtn("30'×20'", 'template', () => handleLoadTemplate('30x20'), false, "30'×20' 2BHK Plan")}{ribbonLargeBtn("36'×24'", 'template', () => handleLoadTemplate('36x24'), false, "36'×24' 3BHK Plan")}{ribbonLargeBtn('15×10m', 'template', () => handleLoadTemplate('15x10m'), false, '15×10m Metric 3BHK')}</>, true)}
          </>
        )}

        {ribbonTab === 'Annotate' && (
          <>
            {ribbonPanel('Text', <>{ribbonBtn('text', 'Text', 'text')}{ribbonBtn('leader', 'Leader', 'leader')}{ribbonBtn('table', 'Table', 'table')}</>)}
            {ribbonPanel('Dimensions', <>{ribbonBtn('dimension', 'Linear', 'dimension')}{ribbonBtn('dim_aligned', 'Aligned', 'dim_aligned')}{ribbonBtn('dim_angular', 'Angular', 'dim_angular')}{ribbonLargeBtn('DimStyle', 'dimstyle', () => setShowDimStyleDlg(true), true)}</>)}
            {ribbonPanel('Markup & Hatch', <>{ribbonBtn('revcloud', 'RevCloud', 'revcloud')}{ribbonLargeBtn('Hatch', 'hatch', () => setShowHatchDlg(true))}</>, true)}
          </>
        )}

        {ribbonTab === 'Parametric' && (
          <>
            {ribbonPanel(
              'Geometric & Dim Constraints',
              <div className="grid shrink-0 grid-cols-4 gap-0.5">
                {ribbonActionBtn('Coinc.', 'osnap', () => handleAddConstraint('coincident'), false, 'Coincident endpoints (2 selected)')}
                {ribbonActionBtn('Horiz', 'line', () => handleAddConstraint('horizontal'), false, 'Horizontal line (1 selected)')}
                {ribbonActionBtn('Vert', 'line', () => handleAddConstraint('vertical'), false, 'Vertical line (1 selected)')}
                {ribbonActionBtn('Fix', 'id_point', () => handleAddConstraint('fix'), false, 'Fix start point (1 selected)')}
                {ribbonActionBtn('Par.', 'offset', () => handleAddConstraint('parallel'), false, 'Parallel lines (2 selected)')}
                {ribbonActionBtn('Perp.', 'ortho', () => handleAddConstraint('perpendicular'), false, 'Perpendicular lines (2 selected)')}
                {ribbonActionBtn('Equal', 'scale', () => handleAddConstraint('equal'), false, 'Equal length (2 selected)')}
                {ribbonActionBtn('Dist', 'dimension', () => { setShowConstraintsDlg(true); handleAddConstraint('distance') }, false, 'Distance constraint')}
              </div>,
            )}
            {ribbonPanel(
              'Solver & MUC',
              <div className="flex items-center gap-1">
                {ribbonLargeBtn(
                  activeSolve ? (activeSolve.status === 'conflict' ? 'MUC!' : activeSolve.status === 'fully' ? 'DOF 0' : `DOF ${activeSolve.dof}`) : 'Solve',
                  'check',
                  () => { setShowConstraintsDlg(true); handleSolveConstraints() },
                  Boolean(activeSolve && activeSolve.status !== 'conflict') || !activeSolve,
                  'Run 2D Constraint Solver & MUC Conflict Check (CSOLVE)',
                )}
                {ribbonLargeBtn(
                  `Rules${doc.constraints?.length ? ` (${doc.constraints.length})` : ''}`,
                  'list',
                  () => setShowConstraintsDlg((v) => !v),
                  showConstraintsDlg,
                  'Open Parametric Constraints Drawer (CONS)',
                )}
              </div>,
            )}
            {ribbonPanel('Drafting', <div className="grid shrink-0 grid-cols-2 gap-0.5">{ribbonActionBtn('Ortho', 'ortho', () => setSettings((s) => ({ ...s, ortho: !s.ortho })), settings.ortho, 'Ortho Mode (F8)')}{ribbonActionBtn('OSNAP', 'osnap', () => setSettings((s) => ({ ...s, osnap: !s.osnap })), settings.osnap, 'Object Snap (F3)')}{ribbonActionBtn('Polar', 'polar', () => setSettings((s) => ({ ...s, polar: !s.polar })), settings.polar)}{ribbonActionBtn('Grid', 'grid', () => setSettings((s) => ({ ...s, grid: !s.grid })), settings.grid)}</div>)}
            {ribbonPanel('Verify', <>{ribbonLargeBtn('Audit', 'check', () => handleUtility('check'))}{onOpenExternalTab && ribbonLargeBtn('Verify CI', 'verify', () => onOpenExternalTab('verify'), true)}</>, true)}
          </>
        )}

        {ribbonTab === 'View' && (
          <>
            {ribbonPanel('Model Viewports', <>{ribbonLargeBtn('Single', 'vp_1', () => setVpMode('single'), vpMode === 'single')}{ribbonLargeBtn('Split 2V', 'vp_2v', () => setVpMode('2v'), vpMode === '2v')}{ribbonLargeBtn('Split 2H', 'vp_2h', () => setVpMode('2h'), vpMode === '2h')}</>)}
            {ribbonPanel('Visual Style', <>{ribbonLargeBtn('2D Wire', 'grid', () => handleSetVisualStyle('2D Wireframe'), doc.visualStyle === '2D Wireframe')}{ribbonLargeBtn('Shaded', 'cube_3d', () => handleSetVisualStyle('Shaded with Edges'), doc.visualStyle === 'Shaded with Edges')}{ribbonLargeBtn('Concept', 'cube_3d', () => handleSetVisualStyle('Conceptual'), doc.visualStyle === 'Conceptual')}{ribbonLargeBtn('Realistic', 'cube_3d', () => handleSetVisualStyle('Realistic'), doc.visualStyle === 'Realistic')}</>)}
            {ribbonPanel('Navigate', <>{ribbonLargeBtn('Extents', 'fit', handleZoomExtents)}{ribbonLargeBtn('Palettes', 'palettes', () => setShowLeftPalette((s) => !s))}</>, true)}
          </>
        )}

        {ribbonTab === 'Manage' && (
          <>
            {ribbonPanel('History', <>{ribbonLargeBtn('Undo', 'undo', handleUndo)}{ribbonLargeBtn('Redo', 'redo', handleRedo)}{ribbonLargeBtn('Diff', 'check', () => setShowDiffDlg(true), Boolean(activeDiff), 'Activity Insights & Visual DXF Diff (DIFF)')}</>)}
            {ribbonPanel('Automation & Refs', <>{ribbonLargeBtn('Macro', 'ai', () => setShowMacroDlg(true), true, 'JS Macro & AutoLISP-lite Console (MACRO)')}{ribbonLargeBtn('XREF', 'design_center', () => setShowXrefDlg(true), doc.xrefs.length > 0, 'External Reference Manager (XREF)')}{ribbonLargeBtn('Trace', 'rect', () => setShowTracerDlg(true), Boolean(doc.rasters?.length), 'Image Tracer (TRACE)')}{ribbonLargeBtn('BOM', 'table', () => setShowBomDlg(true), false, 'BOM / Block Schedule (BOM)')}</>)}
            {ribbonPanel('Standards', <>{ribbonLargeBtn('DimStyle', 'dimstyle', () => setShowDimStyleDlg(true))}{ribbonLargeBtn('Hatch', 'hatch', () => setShowHatchDlg(true))}{ribbonLargeBtn('AI Keys', 'ai', () => setShowAiModal(true))}</>)}
            {ribbonPanel('Performance', <>{ribbonLargeBtn('Audit', 'check', () => handleUtility('check'))}{onOpenExternalTab && ribbonLargeBtn('Profiler', 'perf', () => onOpenExternalTab('perf'))}</>, true)}
          </>
        )}

        {ribbonTab === 'Output' && (
          <>
            {ribbonPanel('Plot & Export', <>{ribbonLargeBtn('Plot PDF', 'plot', () => setShowPlotModal(true), true)}{ribbonLargeBtn('Vector SVG', 'svg', () => { setPlot((p) => ({ ...p, printer: 'svg' })); setShowPlotModal(true) })}{ribbonLargeBtn('DXF R2000', 'dxf', () => void handleExportDxf())}</>)}
            {ribbonPanel('Save', <>{ribbonLargeBtn('Save', 'save', () => void handleSaveFile(false))}{ribbonLargeBtn('Save As', 'new', () => void handleSaveFile(true))}</>, true)}
          </>
        )}

        {ribbonTab === 'Add-ins' && (
          <>
            {ribbonPanel('AI Assistant', <>{ribbonLargeBtn('AI Keys', 'ai', () => setShowAiModal(true), true)}{ribbonLargeBtn('AI Plan', 'template', () => handleUtility('ai'))}</>)}
            {ribbonPanel('Engineering Suites', <>{onOpenExternalTab && ribbonLargeBtn('Interop', 'interop', () => onOpenExternalTab('interop'))}{onOpenExternalTab && ribbonLargeBtn('Verify', 'verify', () => onOpenExternalTab('verify'))}</>, true)}
          </>
        )}

        {ribbonTab === 'Collaborate' && (
          <>
            {ribbonPanel('Local Revisions', <>{ribbonLargeBtn('Snapshot', 'save', () => handleSaveSnapshot(), false, 'Save Revision Snapshot')}{ribbonLargeBtn('Diff', 'check', () => setShowDiffDlg(true), Boolean(activeDiff), 'Visual DXF / Revision Diff (DIFF)')}{ribbonLargeBtn('Share DXF', 'dxf', () => void handleExportDxf())}</>)}
            {ribbonPanel('Team Hub', <>{onOpenExternalTab && ribbonLargeBtn('Collab Hub', 'collab', () => onOpenExternalTab('collab'), true)}</>, true)}
          </>
        )}

        {ribbonTab === 'Express Tools' && (
          <>
            {ribbonPanel('Modify Fast', <>{ribbonLargeBtn('Blockify', 'insert', handleRunBlockify, true, 'Auto-convert repeated geometry into blocks')}{ribbonLargeBtn('Macro', 'ai', () => setShowMacroDlg(true), false, 'JS Macro & AutoLISP-lite Console')}{ribbonLargeBtn('Explode', 'explode', handleExplodeSelected)}{ribbonLargeBtn('Group', 'group', handleGroupSelected)}{ribbonBtn('offset', 'Offset', 'offset')}</>)}
            {ribbonPanel('Measure', <>{ribbonLargeBtn('Dist', 'measure_dist', () => handleUtility('measure'))}{ribbonLargeBtn('Area', 'measure_area', () => handleUtility('area'))}{ribbonLargeBtn('ID Point', 'id_point', () => handleUtility('id'))}</>, true)}
          </>
        )}

        {ribbonTab === 'Featured Apps' && (
          <>
            {ribbonPanel('Cad-Lab Suites', <>{onOpenExternalTab && ribbonLargeBtn('3D Design', 'cube_3d', () => onOpenExternalTab('design'))}{onOpenExternalTab && ribbonLargeBtn('Perf', 'perf', () => onOpenExternalTab('perf'))}{onOpenExternalTab && ribbonLargeBtn('Interop', 'interop', () => onOpenExternalTab('interop'))}{onOpenExternalTab && ribbonLargeBtn('Verify', 'verify', () => onOpenExternalTab('verify'))}</>, true)}
          </>
        )}
      </section>
      )}

      {/* Main 3-Column Body */}
      <div className="flex min-h-0 flex-1 overflow-hidden">
        {/* LEFT: Searchable Tool Palettes (Blocks / Hatches / Dimensions / Draw / Modify / Others) */}
        {showLeftPalette && (
          <LeftToolPalettes
            activeTool={tool}
            activeBlock={activeBlock}
            activeHatch={activeHatch}
            onSelectTool={(t) => { setTool(t); setDraftPoints([]); pushLog(`Command: ${t.toUpperCase()}`) }}
            onPickBlock={(name) => { setActiveBlock(name); setTool('block_place'); setDraftPoints([]); pushLog(`INSERT ${name} — click canvas to place.`) }}
            onPickHatch={handlePickHatch}
            onOpenHatchDialog={() => setShowHatchDlg(true)}
            onOpenToolkits={() => { setToolkitsTab('home'); setShowToolkitsDlg(true) }}
            onCollapse={() => setShowLeftPalette(false)}
          />
        )}

        {/* CENTER: Tabs + Canvas + Model Strip + Full-width Command Line */}
        <div className="flex min-w-0 flex-1 flex-col bg-[#080b10]">
          {/* Document Tab Bar */}
          <div className="flex h-7 shrink-0 items-center justify-between border-b border-[#242c3c] bg-[#0e1219] px-1.5 text-[10.5px]">
            <div className="flex items-center gap-1 overflow-x-auto">
              {docs.map((d) => (
                <button
                  key={d.id}
                  type="button"
                  onClick={() => setActiveDocId(d.id)}
                  className={`flex items-center gap-2 rounded-t border-t px-2.5 py-1 transition ${
                    d.id === doc.id ? 'border-[#3b82f6] bg-[#161c28] font-medium text-white' : 'border-transparent text-[#8892a6] hover:text-white'
                  }`}
                >
                  <span>{d.name}{d.dirty ? '*' : ''}</span>
                  {docs.length > 1 && (
                    <span
                      onClick={(e) => {
                        e.stopPropagation()
                        const rest = docs.filter((x) => x.id !== d.id)
                        setDocs(rest)
                        if (activeDocId === d.id && rest[0]) setActiveDocId(rest[0].id)
                      }}
                      className="text-[#64748b] hover:text-white"
                    >
                      ×
                    </span>
                  )}
                </button>
              ))}
              <button type="button" onClick={handleNewDoc} title="New Drawing" className="px-2 py-0.5 text-[#8892a6] hover:text-white">+</button>
            </div>
            {!showLeftPalette && (
              <button type="button" onClick={() => setShowLeftPalette(true)} className="rounded bg-[#1a2232] px-2 py-0.5 text-[9.5px] text-[#93c5fd]">
                Tool Palettes
              </button>
            )}
          </div>

          {/* Interactive 2D/3D Canvas */}
          <div className="relative min-h-0 flex-1 overflow-hidden">
            {doc.layout === 'Model' && (
            <div className="pointer-events-none absolute top-2 left-2.5 z-10 text-[10.5px] text-[#94a3b8]">
              [-][{doc.visualStyle === '2D Wireframe' ? 'Top' : '3D Iso'}][{doc.visualStyle}]
              {tool !== 'select' && <span className="ml-2 rounded bg-[#1d4ed8]/80 px-1.5 py-0.5 text-[9px] text-white">{tool.toUpperCase()}</span>}
              {snap && snap.kind !== 'grid' && <span className="ml-2 rounded bg-[#052e16]/90 px-1.5 py-0.5 text-[8.5px] text-[#4ade80]">{snap.kind.toUpperCase()}</span>}
            </div>
            )}

            {doc.layout === 'Model' && activeDiff && (
              <div className="absolute top-2.5 left-1/2 z-20 flex -translate-x-1/2 items-center gap-2 rounded-full border border-[#334155] bg-[#0e1420]/95 px-3 py-1 text-[10px] shadow-xl backdrop-blur">
                <span className="font-semibold text-white">DIFF vs {activeDiff.baseLabel}</span>
                <span className="num font-bold text-[#4ade80]">+{activeDiff.added.length}</span>
                <span className="num font-bold text-[#f87171]">−{activeDiff.removed.length}</span>
                <span className="num font-bold text-[#fbbf24]">~{activeDiff.moved.length}</span>
                <button type="button" onClick={() => setShowDiffDlg(true)} className="rounded bg-[#1e293b] px-2 py-0.5 text-[#93c5fd] hover:bg-[#334155]">Details</button>
                <button type="button" onClick={() => setDiffOverlay(null)} className="rounded px-1 text-[#fca5a5] hover:bg-[#7f1d1d]" title="Clear diff overlay">×</button>
              </div>
            )}

            {doc.layout === 'Model' && !activeDiff && doc.entities.length === 0 && doc.visualStyle === '2D Wireframe' && !['trim', 'fillet', 'chamfer', 'offset', 'array'].includes(tool) && (
              <div className="absolute top-2.5 left-1/2 z-10 flex max-w-[calc(100%-210px)] -translate-x-1/2 flex-wrap items-center justify-center gap-1.5 rounded-full border border-[#2d374c] bg-[#0e1420]/90 px-3 py-1 text-[10px] text-[#cbd5e1] shadow-lg">
                <span className="whitespace-nowrap">Blank canvas ready:</span>
                <button type="button" onClick={() => { setTool('line'); setLastTool('line'); setDraftPoints([]); pushLog('Command: LINE — click points (type length + Enter, Esc/Right-click to stop).') }} className="rounded bg-[#1d4ed8] px-2 py-0.5 text-white hover:bg-[#2563eb]">Line</button>
                <button type="button" onClick={() => { setTool('rect'); setLastTool('rect'); setDraftPoints([]) }} className="rounded bg-[#1e293b] px-2 py-0.5 hover:bg-[#334155]">Rect</button>
                <button type="button" onClick={() => { setTool('circle'); setLastTool('circle'); setDraftPoints([]) }} className="rounded bg-[#1e293b] px-2 py-0.5 hover:bg-[#334155]">Circle</button>
                <button type="button" onClick={() => setShowDesignCenter(true)} className="text-[#93c5fd] hover:underline">Templates</button>
              </div>
            )}

            <ModifyToolBar
              tool={tool}
              state={modifyState}
              pendingFirstId={pairPick?.id ?? null}
              selectedCount={selectedIds.size}
              units={doc.units}
              shiftHeld={shiftHeld}
              onChange={(patch) => setModifyState((s) => ({ ...s, ...patch }))}
              onApplyArray={() => {
                const sources = doc.entities.filter((e) => selectedIds.has(e.id))
                const res = buildArrayEntities(sources, {
                  mode: 'rect',
                  rows: modifyState.arrayRows,
                  cols: modifyState.arrayCols,
                  rowSpacing: modifyState.arrayDy,
                  colSpacing: modifyState.arrayDx,
                })
                if (res.clones.length) commitEntities([...doc.entities, ...res.clones], res.message)
                else pushLog(res.message)
              }}
              onCancel={() => { setTool('select'); setPairPick(null); setTrimTrail([]) }}
            />

            {/* Dynamic Input HUD beside cursor while drafting */}
            {cursorScreen && draftPoints.length > 0 && doc.visualStyle === '2D Wireframe' && (() => {
              const p0 = draftPoints[draftPoints.length - 1]
              const segLen = dist(p0, cursorWorld)
              const deg = ((Math.atan2(cursorWorld.y - p0.y, cursorWorld.x - p0.x) * 180) / Math.PI + 360) % 360
              const wBox = Math.abs(cursorWorld.x - draftPoints[0].x)
              const hBox = Math.abs(cursorWorld.y - draftPoints[0].y)
              const label =
                tool === 'rect' || tool === 'revcloud'
                  ? `W ${wBox.toFixed(2)} × H ${hBox.toFixed(2)} ${doc.units}`
                  : tool === 'circle' || tool === 'polygon' || tool === 'arc'
                    ? `R ${segLen.toFixed(2)} ${doc.units}`
                    : `L ${segLen.toFixed(2)} ${doc.units}  ∠ ${deg.toFixed(1)}°`
              return (
                <div
                  className="pointer-events-none absolute z-20 rounded border border-[#3b82f6]/80 bg-[#0b0f17]/95 px-2 py-0.5 font-mono text-[10px] text-[#93c5fd] shadow-lg"
                  style={{ left: Math.min(cursorScreen.x + 16, 680), top: Math.max(28, cursorScreen.y - 24) }}
                >
                  {label}
                </div>
              )
            })()}

            {/* AutoCAD 2026-style ViewCube + Crisp Vector Navigation Bar (Model Space only) */}
            {doc.layout === 'Model' && (
            <div className="absolute top-2 right-2.5 bottom-2 z-10 flex flex-col items-center gap-1 overflow-y-auto text-[9px] text-[#cbd5e1]">
              <div className="relative grid h-[74px] w-[74px] shrink-0 place-items-center rounded-full border border-[#263145] bg-[#0c111a]/75 shadow-inner">
                <span className="absolute top-0.5 text-[8px] font-bold tracking-wider text-[#93c5fd]">N</span>
                <span className="absolute bottom-0.5 text-[8px] font-semibold text-[#94a3b8]">S</span>
                <span className="absolute left-1.5 text-[8px] font-semibold text-[#94a3b8]">W</span>
                <span className="absolute right-1.5 text-[8px] font-semibold text-[#94a3b8]">E</span>
                <button
                  type="button"
                  title="Toggle 2D TOP / 3D ISO View"
                  onClick={() => handleSetVisualStyle(doc.visualStyle === '2D Wireframe' ? 'Shaded with Edges' : '2D Wireframe')}
                  className="grid h-10 w-10 place-items-center rounded-md border border-[#566987] bg-gradient-to-b from-[#253147] to-[#172030] text-[9.5px] font-bold tracking-wide text-white shadow-lg transition hover:border-[#38bdf8] hover:from-[#2c3c58]"
                >
                  {doc.visualStyle === '2D Wireframe' ? 'TOP' : 'ISO'}
                </button>
              </div>
              <span className="shrink-0 rounded border border-[#334155] bg-[#121722]/95 px-2 py-0.5 text-[8px] font-medium tracking-wide text-[#cbd5e1]">WCS ▾</span>
              <div className="flex shrink-0 flex-col gap-0.5 rounded-md border border-[#2d374c] bg-[#0e1420]/95 p-0.5 shadow-xl">
                <button type="button" title="Zoom In" aria-label="Zoom In" onClick={() => setCam((c) => ({ ...c, scale: Math.min(120, c.scale * 1.2) }))} className="grid h-6 w-6 place-items-center rounded text-[#cbd5e1] hover:bg-[#1e3a5f] hover:text-white"><CadIcon name="zoom_in" size={14} /></button>
                <button type="button" title="Zoom Out" aria-label="Zoom Out" onClick={() => setCam((c) => ({ ...c, scale: Math.max(0.005, c.scale * 0.82) }))} className="grid h-6 w-6 place-items-center rounded text-[#cbd5e1] hover:bg-[#1e3a5f] hover:text-white"><CadIcon name="zoom_out" size={14} /></button>
                <button type="button" title="Zoom Extents" aria-label="Zoom Extents" onClick={handleZoomExtents} className="grid h-6 w-6 place-items-center rounded text-[#cbd5e1] hover:bg-[#1e3a5f] hover:text-white"><CadIcon name="fit" size={14} /></button>
                <button type="button" title="Pan" aria-label="Pan" onClick={() => setTool((t) => (t === 'pan' ? 'select' : 'pan'))} className={`grid h-6 w-6 place-items-center rounded ${tool === 'pan' ? 'bg-[#1d4ed8] text-white' : 'text-[#cbd5e1] hover:bg-[#1e3a5f] hover:text-white'}`}><CadIcon name="pan" size={14} /></button>
                <div className="my-0.5 h-px bg-[#243044]" />
                <button type="button" title="Single Viewport" aria-label="Single Viewport" onClick={() => setVpMode('single')} className={`grid h-6 w-6 place-items-center rounded ${vpMode === 'single' ? 'bg-[#1e3a5f] text-white' : 'text-[#94a3b8] hover:bg-[#1e3a5f] hover:text-white'}`}><CadIcon name="vp_1" size={14} /></button>
                <button type="button" title="2 Vertical Viewports (2D + 3D)" aria-label="2 Vertical Viewports (2D + 3D)" onClick={() => setVpMode('2v')} className={`grid h-6 w-6 place-items-center rounded ${vpMode === '2v' ? 'bg-[#1e3a5f] text-white' : 'text-[#94a3b8] hover:bg-[#1e3a5f] hover:text-white'}`}><CadIcon name="vp_2v" size={14} /></button>
                <button type="button" title="2 Horizontal Viewports (2D + 3D)" aria-label="2 Horizontal Viewports (2D + 3D)" onClick={() => setVpMode('2h')} className={`grid h-6 w-6 place-items-center rounded ${vpMode === '2h' ? 'bg-[#1e3a5f] text-white' : 'text-[#94a3b8] hover:bg-[#1e3a5f] hover:text-white'}`}><CadIcon name="vp_2h" size={14} /></button>
              </div>
            </div>
            )}

            <div className={`grid h-full w-full min-h-0 min-w-0 overflow-hidden ${vpMode === '2v' && doc.layout === 'Model' ? 'grid-cols-2 divide-x divide-[#2d374c]' : vpMode === '2h' && doc.layout === 'Model' ? 'grid-rows-2 divide-y divide-[#2d374c]' : 'grid-cols-1'}`}>
            {doc.layout !== 'Model' ? (
              <PaperSpaceView
                doc={doc}
                sheet={getSheetMeta(doc, doc.layout)}
                plotTable={activePlotTable}
                onUpdateSheet={(nextSheet) =>
                  updateDoc((d) => ({
                    ...d,
                    dirty: true,
                    layoutsMeta: { ...(d.layoutsMeta ?? {}), [nextSheet.layout]: nextSheet },
                  }))
                }
                onOpenPlot={() => setShowPlotModal(true)}
                onBatchPublish={handleBatchPublish}
              />
            ) : doc.visualStyle !== '2D Wireframe' && doc.layout === 'Model' && vpMode === 'single' ? (
              <CadViewport3D doc={doc} selectedIds={selectedIds} onSelect={(id) => setSelectedIds(id ? new Set([id]) : new Set())} />
            ) : (
              <svg
                ref={svgRef}
                viewBox={`${vb.x} ${-vb.y - vb.h} ${vb.w} ${vb.h}`}
                onPointerMove={handleCanvasPointerMove}
                onPointerDown={handleCanvasPointerDown}
                onPointerUp={(ev) => finishPointerInteractions(ev)}
                onPointerLeave={(ev) => { finishPointerInteractions(ev); setCursorScreen(null); if (quadTimerRef.current) window.clearTimeout(quadTimerRef.current) }}
                onContextMenu={(e) => {
                  e.preventDefault()
                  if (gestureWheel) return
                  if (draftPoints.length >= 2 && ['polyline', 'spline', 'measure_area'].includes(tool)) {
                    finishMultiPoint()
                  } else if (tool !== 'select') {
                    setDraftPoints([])
                    setTool('select')
                    pushLog('Command ended.')
                  }
                }}
                onDoubleClick={(e) => {
                  if (['polyline', 'spline', 'measure_area'].includes(tool)) return finishMultiPoint()
                  const pt = screenToWorld(e.clientX, e.clientY)
                  const hit = [...doc.entities].reverse().find((ent) => hitTestEntity(ent, pt, 14 / cam.scale))
                  if (hit) {
                    setSelectedIds(new Set([hit.id]))
                    setInlineErr(null)
                    setInlineEdit({ id: hit.id, text: '', x: e.clientX, y: e.clientY })
                  }
                }}
                onWheel={(e) => {
                  e.preventDefault()
                  setCam((c) => ({ ...c, scale: Math.max(0.005, Math.min(120, c.scale * (e.deltaY < 0 ? 1.14 : 0.88))) }))
                }}
                className={`h-full w-full ${tool === 'pan' ? 'cursor-grab' : 'cursor-crosshair'}`}
              >
                <defs>
                  <pattern id="hatch-concrete" width="1.2" height="1.2" patternUnits="userSpaceOnUse">
                    <rect width="1.2" height="1.2" fill="#334155" fillOpacity="0.45" />
                    <circle cx="0.25" cy="0.3" r="0.06" fill="#cbd5e1" />
                    <circle cx="0.85" cy="0.2" r="0.05" fill="#94a3b8" />
                    <polygon points="0.45,0.75 0.65,0.9 0.4,1.0" fill="#cbd5e1" opacity="0.7" />
                  </pattern>
                  <pattern id="hatch-brick" width="1.2" height="0.8" patternUnits="userSpaceOnUse">
                    <rect width="1.2" height="0.8" fill="#5c2824" fillOpacity="0.45" />
                    <path d="M0 0h1.2M0 0.4h1.2M0.6 0v0.4M0 0.4v0.4M1.2 0.4v0.4" stroke="#fca5a5" strokeWidth="0.045" opacity="0.75" />
                  </pattern>
                  <pattern id="hatch-steel" width="0.8" height="0.8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                    <rect width="0.8" height="0.8" fill="#1e293b" fillOpacity="0.45" />
                    <line x1="0" y1="0" x2="0" y2="0.8" stroke="#cbd5e1" strokeWidth="0.06" opacity="0.75" />
                  </pattern>
                  <pattern id="hatch-angle" width="0.9" height="0.9" patternUnits="userSpaceOnUse">
                    <path d="M0 0h0.9M0 0v0.9" stroke="#38bdf8" strokeWidth="0.06" opacity="0.75" />
                  </pattern>
                  <pattern id="hatch-ansi31" width="0.8" height="0.8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                    <line x1="0" y1="0" x2="0" y2="0.8" stroke="#38bdf8" strokeWidth="0.055" opacity="0.8" />
                  </pattern>
                  <pattern id="hatch-ansi32" width="1.1" height="1.1" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                    <path d="M0 0v1.1M0.28 0v1.1" stroke="#cbd5e1" strokeWidth="0.05" opacity="0.8" />
                  </pattern>
                  <pattern id="hatch-ansi33" width="0.9" height="0.9" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                    <line x1="0" y1="0" x2="0" y2="0.9" stroke="#fde047" strokeWidth="0.055" strokeDasharray="0.22 0.14" opacity="0.8" />
                  </pattern>
                  <pattern id="hatch-ansi34" width="1.2" height="1.2" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                    <path d="M0 0v1.2M0.22 0v1.2M0.44 0v1.2" stroke="#93c5fd" strokeWidth="0.045" opacity="0.8" />
                  </pattern>
                  <linearGradient id="hatch-gradient" x1="0%" y1="0%" x2="100%" y2="100%">
                    <stop offset="0%" stopColor="#38bdf8" stopOpacity="0.65" />
                    <stop offset="100%" stopColor="#1e3a8a" stopOpacity="0.75" />
                  </linearGradient>
                </defs>

                <g transform="scale(1, -1)">
                  {settings.grid && (
                    <g opacity={0.52}>
                      {Array.from({ length: Math.ceil(vb.w / 2) + 2 }, (_, i) => Math.floor(vb.x / 2) * 2 + i * 2).map((gx) => (
                        <line key={`gx_${gx}`} x1={gx} y1={vb.y - 2} x2={gx} y2={vb.y + vb.h + 2} stroke={gx === 0 ? '#ef4444' : gx % 10 === 0 ? '#2a354a' : '#161e2b'} strokeWidth={gx === 0 ? 0.11 : gx % 10 === 0 ? 0.08 : 0.045} opacity={gx === 0 ? 0.5 : 1} />
                      ))}
                      {Array.from({ length: Math.ceil(vb.h / 2) + 2 }, (_, i) => Math.floor(vb.y / 2) * 2 + i * 2).map((gy) => (
                        <line key={`gy_${gy}`} x1={vb.x - 2} y1={gy} x2={vb.x + vb.w + 2} y2={gy} stroke={gy === 0 ? '#4ade80' : gy % 10 === 0 ? '#2a354a' : '#161e2b'} strokeWidth={gy === 0 ? 0.11 : gy % 10 === 0 ? 0.08 : 0.045} opacity={gy === 0 ? 0.5 : 1} />
                      ))}
                    </g>
                  )}

                  {(doc.rasters ?? []).filter((r) => r.visible).map((r) => (
                    <image
                      key={r.id}
                      href={r.dataUrl}
                      x={r.x}
                      y={-(r.y + r.h)}
                      width={r.w}
                      height={r.h}
                      transform="scale(1, -1)"
                      opacity={r.opacity}
                      preserveAspectRatio="none"
                      pointerEvents="none"
                    />
                  ))}

                  {doc.xrefs.filter((xr) => xr.visible && xr.entities?.length).map((xr) => (
                    <g key={xr.id} opacity={xr.opacity} pointerEvents="none">
                      {(xr.entities ?? []).map((e) => {
                        const xc = '#94a3b8'
                        if (e.type === 'line') return <line key={`${xr.id}_${e.id}`} x1={e.x} y1={e.y} x2={e.x2} y2={e.y2} stroke={xc} strokeWidth={0.07} />
                        if (e.type === 'rect') return <rect key={`${xr.id}_${e.id}`} x={e.x} y={e.y} width={e.w} height={e.h} fill="none" stroke={xc} strokeWidth={0.07} />
                        if (e.type === 'circle') return <circle key={`${xr.id}_${e.id}`} cx={e.x} cy={e.y} r={e.r} fill="none" stroke={xc} strokeWidth={0.07} />
                        if (e.type === 'ellipse') return <ellipse key={`${xr.id}_${e.id}`} cx={e.x} cy={e.y} rx={e.rx} ry={e.ry} fill="none" stroke={xc} strokeWidth={0.07} />
                        if (e.type === 'arc') {
                          const r = e.r ?? 2, sa = e.startAngle ?? 0, ea = e.endAngle ?? Math.PI / 2
                          const large = normalizeAngle(ea - sa) > Math.PI ? 1 : 0
                          return <path key={`${xr.id}_${e.id}`} d={`M ${(e.x ?? 0) + r * Math.cos(sa)} ${(e.y ?? 0) + r * Math.sin(sa)} A ${r} ${r} 0 ${large} 1 ${(e.x ?? 0) + r * Math.cos(ea)} ${(e.y ?? 0) + r * Math.sin(ea)}`} fill="none" stroke={xc} strokeWidth={0.07} />
                        }
                        if ((e.type === 'polyline' || e.type === 'polygon' || e.type === 'spline') && e.points?.length) {
                          const dStr = e.points.map((p, idx) => `${idx === 0 ? 'M' : 'L'} ${p.x} ${p.y}`).join(' ') + (e.closed ? ' Z' : '')
                          return <path key={`${xr.id}_${e.id}`} d={dStr} fill="none" stroke={xc} strokeWidth={0.07} />
                        }
                        if (e.type === 'text') return <text key={`${xr.id}_${e.id}`} x={e.x} y={-(e.y ?? 0)} transform="scale(1, -1)" textAnchor="middle" fill={xc} fontSize={e.fontSize ?? 0.7}>{e.text}</text>
                        return null
                      })}
                    </g>
                  ))}

                  {doc.entities.filter((e) => visibleLayerIds.has(e.layerId)).map((e) => {
                    const isSel = selectedIds.has(e.id)
                    const isPaired = pairPick?.id === e.id
                    const c = isPaired ? '#fbbf24' : isSel ? '#38bdf8' : resolveColor(e, doc.layers)
                    const dash = resolveLinetype(e, doc.layers)
                    const sw = isPaired || isSel ? 0.14 : Math.max(0.065, (settings.lwDisplay ? resolveLineweight(e, doc.layers) : 0.2) * 0.22)

                    if (e.type === 'line') return <line key={e.id} x1={e.x} y1={e.y} x2={e.x2} y2={e.y2} stroke={c} strokeWidth={sw} strokeDasharray={dash} />
                    if (e.type === 'leader') return (
                      <g key={e.id}>
                        <line x1={e.x} y1={e.y} x2={e.x2} y2={e.y2} stroke={c} strokeWidth={0.08} />
                        <text x={(e.x2 ?? 0) + 0.25} y={-(e.y2 ?? 0)} transform="scale(1, -1)" fill={c} fontSize={e.fontSize ?? 0.58}>{e.text}</text>
                      </g>
                    )
                    if (e.type === 'rect') {
                      const hatch = hatchFill(e, isSel ? '#38bdf8' : e.hatchColor || c)
                      const fill = hatch?.fill ?? (e.layerId === 'walls' ? 'rgba(226,232,240,0.08)' : 'none')
                      return <rect key={e.id} x={e.x} y={e.y} width={e.w} height={e.h} rx={e.cornerRadius ?? 0} ry={e.cornerRadius ?? 0} fill={fill} fillOpacity={hatch?.fillOpacity ?? 1} stroke={c} strokeWidth={sw} strokeDasharray={dash} />
                    }
                    if (e.type === 'revcloud') return <path key={e.id} d={buildRevCloudPath(e.x ?? 0, e.y ?? 0, e.w ?? 2, e.h ?? 2, 1.0, e.rotation)} fill="rgba(74,222,128,0.05)" stroke={c} strokeWidth={sw * 1.1} />
                    if (e.type === 'angular_dim') {
                      const vx = e.x ?? 0, vy = e.y ?? 0, ax = e.x2 ?? vx + 2, ay = e.y2 ?? vy, bx = e.x3 ?? vx, by = e.y3 ?? vy + 2
                      const deg = computeAngleDeg({ x: vx, y: vy }, { x: ax, y: ay }, { x: bx, y: by })
                      const r = Math.min(2.6, Math.max(0.8, Math.hypot(ax - vx, ay - vy) * 0.42))
                      return (
                        <g key={e.id} stroke={c} strokeWidth={0.07}>
                          <line x1={vx} y1={vy} x2={ax} y2={ay} />
                          <line x1={vx} y1={vy} x2={bx} y2={by} />
                          <circle cx={vx} cy={vy} r={r} fill="none" strokeDasharray="0.2 0.15" />
                          <text x={vx + r * 0.85} y={-(vy + r * 0.55)} transform="scale(1, -1)" fill={c} stroke="none" fontSize={0.75} fontWeight="600">{deg.toFixed(1)}°</text>
                        </g>
                      )
                    }
                    if (e.type === 'circle') return <circle key={e.id} cx={e.x} cy={e.y} r={e.r} fill="none" stroke={c} strokeWidth={sw} />
                    if (e.type === 'ellipse') return <ellipse key={e.id} cx={e.x} cy={e.y} rx={e.rx} ry={e.ry} fill="none" stroke={c} strokeWidth={sw} />
                    if (e.type === 'arc') {
                      const r = e.r ?? 2, sa = e.startAngle ?? 0, ea = e.endAngle ?? Math.PI / 2
                      const large = normalizeAngle(ea - sa) > Math.PI ? 1 : 0
                      return <path key={e.id} d={`M ${(e.x ?? 0) + r * Math.cos(sa)} ${(e.y ?? 0) + r * Math.sin(sa)} A ${r} ${r} 0 ${large} 1 ${(e.x ?? 0) + r * Math.cos(ea)} ${(e.y ?? 0) + r * Math.sin(ea)}`} fill="none" stroke={c} strokeWidth={sw} />
                    }
                    if ((e.type === 'polyline' || e.type === 'polygon' || e.type === 'spline') && e.points?.length) {
                      const dStr = e.points.map((p, idx) => `${idx === 0 ? 'M' : 'L'} ${p.x} ${p.y}`).join(' ') + (e.closed ? ' Z' : '')
                      const hatch = e.closed ? hatchFill(e, isSel ? '#38bdf8' : e.hatchColor || c) : null
                      return <path key={e.id} d={dStr} fill={hatch?.fill ?? 'none'} fillOpacity={hatch?.fillOpacity} stroke={c} strokeWidth={sw} />
                    }
                    if (e.type === 'point') return <circle key={e.id} cx={e.x} cy={e.y} r={0.18} fill={c} />
                    if (e.type === 'text') return <text key={e.id} x={e.x} y={-(e.y ?? 0)} transform="scale(1, -1)" textAnchor="middle" fill={c} fontSize={e.fontSize ?? 0.8} fontFamily="Inter, Arial, sans-serif">{e.text}</text>
                    if (e.type === 'dimension') {
                      const x1 = e.x ?? 0, y1 = e.y ?? 0, x2 = e.x2 ?? x1, y2 = e.y2 ?? y1
                      const len = Math.hypot(x2 - x1, y2 - y1) || 1
                      const nx = -(y2 - y1) / len, ny = (x2 - x1) / len
                      const off = e.dimOffset ?? 2.0
                      const ax = x1 + nx * off, ay = y1 + ny * off, bx = x2 + nx * off, by = y2 + ny * off
                      const mx = (ax + bx) / 2, my = (ay + by) / 2
                      const dc = isSel ? '#38bdf8' : e.color !== 'ByLayer' ? e.color : dimStyle.color
                      const label = doc.units === 'ft' ? formatFeetInches(len) : `${len.toFixed(dimStyle.precision)} ${doc.units}`
                      return (
                        <g key={e.id}>
                          <line x1={x1} y1={y1} x2={ax} y2={ay} stroke={dc} strokeWidth={0.055} opacity={0.78} />
                          <line x1={x2} y1={y2} x2={bx} y2={by} stroke={dc} strokeWidth={0.055} opacity={0.78} />
                          <line x1={ax} y1={ay} x2={bx} y2={by} stroke={dc} strokeWidth={0.075} />
                          <circle cx={ax} cy={ay} r={0.16} fill={dc} />
                          <circle cx={bx} cy={by} r={0.16} fill={dc} />
                          <text x={mx} y={-(my + 0.45)} transform="scale(1, -1)" textAnchor="middle" fill={dc} fontSize={0.92} fontWeight="600">{label}</text>
                        </g>
                      )
                    }
                    if (e.type === 'hatch' && e.points?.length) {
                      const d = buildHatchSvgPath(e.points, e.holes ?? [])
                      const hc = isSel ? '#38bdf8' : e.hatchColor || c
                      const fill = e.hatchPattern === 'solid' ? hc : 'none'
                      return (
                        <g key={e.id}>
                          <path d={d} fill={fill} fillOpacity={e.hatchPattern === 'solid' ? 0.55 : 0} fillRule="evenodd" stroke={hc} strokeWidth={0.07} strokeDasharray="0.2 0.14" />
                          {(e.hatchLines ?? []).map((seg, idx) => (
                            <line key={idx} x1={seg.x1} y1={seg.y1} x2={seg.x2} y2={seg.y2} stroke={hc} strokeWidth={0.055} opacity={0.85} />
                          ))}
                        </g>
                      )
                    }
                    if (e.type === 'block') {
                      const def = getBlockDef(e.blockName, doc.customBlocks)
                      if (!def) return null
                      const sc = e.scale ?? 1
                      const vis = e.visibilityState
                      const shapes =
                        e.blockName === 'Door' && vis === 'Closed'
                          ? def.shapes.filter((s) => s.kind !== 'arc')
                          : def.shapes
                      return (
                        <g key={e.id} transform={`translate(${e.x ?? 0}, ${e.y ?? 0}) rotate(${((e.rotation ?? 0) * 180) / Math.PI}) scale(${sc}, ${e.mirrored ? -sc : sc})`}>
                          {shapes.map((s, idx) =>
                            s.kind === 'rect' ? <rect key={idx} x={s.x} y={s.y} width={s.w} height={s.h} fill={s.fill ?? 'none'} stroke={c} strokeWidth={0.07 / sc} />
                              : s.kind === 'circle' ? <circle key={idx} cx={s.cx} cy={s.cy} r={s.r} fill={s.fill ?? 'none'} stroke={c} strokeWidth={0.07 / sc} />
                                : s.kind === 'line' ? <line key={idx} x1={s.x1} y1={s.y1} x2={s.x2} y2={s.y2} stroke={c} strokeWidth={0.065 / sc} strokeDasharray={s.dashed ? '0.09 0.07' : undefined} />
                                  : <path key={idx} d={blockArcPath(s.cx, s.cy, s.r, s.startDeg, s.endDeg)} fill="none" stroke={c} strokeWidth={0.065 / sc} />,
                          )}
                          {e.blockName === 'Door' && vis === 'Closed' && (
                            <line x1={0} y1={0} x2={def.w} y2={0} stroke={c} strokeWidth={0.09 / sc} />
                          )}
                          {e.blockName === 'Door' && vis === 'Double Swing' && (
                            <g transform={`translate(${def.w}, 0) scale(-1, 1)`}>
                              {def.shapes.filter((s) => s.kind === 'arc').map((s, idx) => (
                                <path key={`ds_${idx}`} d={blockArcPath(s.cx, s.cy, s.r, s.startDeg, s.endDeg)} fill="none" stroke={c} strokeWidth={0.06 / sc} strokeDasharray="0.1 0.08" />
                              ))}
                            </g>
                          )}
                        </g>
                      )
                    }
                    return null
                  })}

                  {activeDiff && (
                    <g pointerEvents="none">
                      {[...activeDiff.removed.map((d) => ({ key: d.key, ent: d.before, color: '#ef4444', dash: '0.45 0.25' })), ...activeDiff.added.map((d) => ({ key: d.key, ent: d.after, color: '#22c55e', dash: undefined })), ...activeDiff.moved.map((d) => ({ key: d.key, ent: d.after, color: '#f59e0b', dash: undefined }))].map(({ key, ent, color, dash }) => {
                        if (!ent) return null
                        if (ent.type === 'line') return <line key={`df_${key}`} x1={ent.x} y1={ent.y} x2={ent.x2} y2={ent.y2} stroke={color} strokeWidth={0.28} strokeOpacity={0.78} strokeDasharray={dash} />
                        if (ent.type === 'rect') return <rect key={`df_${key}`} x={ent.x} y={ent.y} width={ent.w} height={ent.h} fill={color} fillOpacity={0.1} stroke={color} strokeWidth={0.26} strokeOpacity={0.82} strokeDasharray={dash} />
                        if (ent.type === 'circle' || ent.type === 'arc') return <circle key={`df_${key}`} cx={ent.x} cy={ent.y} r={ent.r} fill="none" stroke={color} strokeWidth={0.26} strokeOpacity={0.82} strokeDasharray={dash} />
                        if (ent.type === 'ellipse') return <ellipse key={`df_${key}`} cx={ent.x} cy={ent.y} rx={ent.rx} ry={ent.ry} fill="none" stroke={color} strokeWidth={0.26} strokeOpacity={0.82} strokeDasharray={dash} />
                        if ((ent.type === 'polyline' || ent.type === 'polygon' || ent.type === 'spline') && ent.points?.length) {
                          const dStr = ent.points.map((p, idx) => `${idx === 0 ? 'M' : 'L'} ${p.x} ${p.y}`).join(' ') + (ent.closed ? ' Z' : '')
                          return <path key={`df_${key}`} d={dStr} fill="none" stroke={color} strokeWidth={0.26} strokeOpacity={0.82} strokeDasharray={dash} />
                        }
                        if (ent.type === 'block') return <circle key={`df_${key}`} cx={ent.x ?? 0} cy={ent.y ?? 0} r={1.2} fill={color} fillOpacity={0.18} stroke={color} strokeWidth={0.22} strokeDasharray={dash} />
                        if (ent.type === 'text') return <circle key={`df_${key}`} cx={ent.x ?? 0} cy={ent.y ?? 0} r={0.6} fill={color} fillOpacity={0.25} stroke={color} strokeWidth={0.18} strokeDasharray={dash} />
                        return null
                      })}
                      {activeDiff.moved.map((m) =>
                        m.fromCenter && m.toCenter && (m.deltaDist ?? 0) > 0.05 ? (
                          <g key={`dfa_${m.key}`}>
                            <line x1={m.fromCenter.x} y1={m.fromCenter.y} x2={m.toCenter.x} y2={m.toCenter.y} stroke="#fbbf24" strokeWidth={0.16} strokeDasharray="0.35 0.2" />
                            <circle cx={m.fromCenter.x} cy={m.fromCenter.y} r={0.28} fill="none" stroke="#ef4444" strokeWidth={0.12} />
                            <circle cx={m.toCenter.x} cy={m.toCenter.y} r={0.32} fill="#fbbf24" />
                          </g>
                        ) : null,
                      )}
                    </g>
                  )}

                  {activeSolve && (doc.constraints?.length ?? 0) > 0 && (
                    <g pointerEvents="none">
                      {doc.entities.map((e) => {
                        const st = activeSolve.entityStatus[e.id]
                        if (!st) return null
                        const hc = st === 'conflict' ? '#ef4444' : st === 'fully' ? '#22c55e' : '#38bdf8'
                        const dash = st === 'conflict' ? '0.4 0.25' : undefined
                        if (e.type === 'line') return <line key={`cs_${e.id}`} x1={e.x} y1={e.y} x2={e.x2} y2={e.y2} stroke={hc} strokeWidth={0.28} strokeOpacity={0.62} strokeDasharray={dash} />
                        if (e.type === 'circle' || e.type === 'arc') return <circle key={`cs_${e.id}`} cx={e.x} cy={e.y} r={e.r} fill="none" stroke={hc} strokeWidth={0.26} strokeOpacity={0.62} strokeDasharray={dash} />
                        if (e.type === 'rect') return <rect key={`cs_${e.id}`} x={e.x} y={e.y} width={e.w} height={e.h} fill="none" stroke={hc} strokeWidth={0.26} strokeOpacity={0.62} strokeDasharray={dash} />
                        return null
                      })}
                      {(doc.constraints ?? []).map((cn) => {
                        const pt = constraintAnchorPoint(cn, doc.entities)
                        if (!pt) return null
                        const isMuc = activeSolve.mucIds.includes(cn.id)
                        const tag = cn.type.slice(0, 4).toUpperCase()
                        return (
                          <g key={`cb_${cn.id}`} transform={`translate(${pt.x}, ${pt.y})`}>
                            <rect x={-1.0} y={-0.38} width={2.0} height={0.76} rx={0.2} fill={isMuc ? '#7f1d1d' : '#0f172a'} stroke={isMuc ? '#ef4444' : '#38bdf8'} strokeWidth={0.07} />
                            <text x={0} y={0.14} transform="scale(1, -1)" textAnchor="middle" fill={isMuc ? '#fecaca' : '#e2e8f0'} fontSize={0.42} fontWeight="700">{tag}</text>
                          </g>
                        )
                      })}
                    </g>
                  )}

                  {selectedEntity && (
                    <g>
                      {selectedEntity.type === 'line' && (
                        <>
                          <rect x={(selectedEntity.x ?? 0) - 0.3} y={(selectedEntity.y ?? 0) - 0.3} width={0.6} height={0.6} fill="#38bdf8" stroke="#fff" strokeWidth={0.06} className="cursor-move" onPointerDown={(ev) => { ev.stopPropagation(); gripStartEntitiesRef.current = doc.entities; gripDragRef.current = { entityId: selectedEntity.id, grip: 'p1' } }} />
                          <rect x={(selectedEntity.x2 ?? 0) - 0.3} y={(selectedEntity.y2 ?? 0) - 0.3} width={0.6} height={0.6} fill="#38bdf8" stroke="#fff" strokeWidth={0.06} className="cursor-move" onPointerDown={(ev) => { ev.stopPropagation(); gripStartEntitiesRef.current = doc.entities; gripDragRef.current = { entityId: selectedEntity.id, grip: 'p2' } }} />
                        </>
                      )}
                      {selectedEntity.type === 'rect' && (
                        <rect x={(selectedEntity.x ?? 0) + (selectedEntity.w ?? 0) - 0.3} y={(selectedEntity.y ?? 0) + (selectedEntity.h ?? 0) - 0.3} width={0.6} height={0.6} fill="#38bdf8" stroke="#fff" strokeWidth={0.06} className="cursor-nwse-resize" onPointerDown={(ev) => { ev.stopPropagation(); gripStartEntitiesRef.current = doc.entities; gripDragRef.current = { entityId: selectedEntity.id, grip: 'br' } }} />
                      )}
                      {selectedEntity.type === 'circle' && (
                        <rect x={(selectedEntity.x ?? 0) + (selectedEntity.r ?? 1) - 0.3} y={(selectedEntity.y ?? 0) - 0.3} width={0.6} height={0.6} fill="#38bdf8" stroke="#fff" strokeWidth={0.06} className="cursor-ew-resize" onPointerDown={(ev) => { ev.stopPropagation(); gripStartEntitiesRef.current = doc.entities; gripDragRef.current = { entityId: selectedEntity.id, grip: 'r' } }} />
                      )}
                    </g>
                  )}

                  {draftPoints.length > 0 && (() => {
                    const pLast = draftPoints[draftPoints.length - 1]
                    return (
                      <g opacity={0.9}>
                        {['line', 'leader', 'dimension', 'dim_aligned', 'measure_dist', 'move', 'copy', 'stretch', 'rotate', 'mirror', 'scale'].includes(tool) && (
                          <line x1={pLast.x} y1={pLast.y} x2={cursorWorld.x} y2={cursorWorld.y} stroke="#38bdf8" strokeWidth={0.11} strokeDasharray="0.45 0.3" />
                        )}
                        {['polyline', 'spline', 'measure_area'].includes(tool) && (
                          <path d={[...draftPoints, cursorWorld].map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x} ${p.y}`).join(' ')} fill={tool === 'measure_area' ? 'rgba(56,189,248,0.12)' : 'none'} stroke="#38bdf8" strokeWidth={0.11} strokeDasharray="0.45 0.3" />
                        )}
                        {tool === 'dim_angular' && (
                          <>
                            <line x1={draftPoints[0].x} y1={draftPoints[0].y} x2={(draftPoints[1] ?? cursorWorld).x} y2={(draftPoints[1] ?? cursorWorld).y} stroke="#4ade80" strokeWidth={0.1} strokeDasharray="0.4 0.25" />
                            {draftPoints[1] && <line x1={draftPoints[0].x} y1={draftPoints[0].y} x2={cursorWorld.x} y2={cursorWorld.y} stroke="#4ade80" strokeWidth={0.1} strokeDasharray="0.4 0.25" />}
                          </>
                        )}
                        {(tool === 'rect' || tool === 'revcloud') && (
                          <rect x={Math.min(draftPoints[0].x, cursorWorld.x)} y={Math.min(draftPoints[0].y, cursorWorld.y)} width={Math.abs(cursorWorld.x - draftPoints[0].x)} height={Math.abs(cursorWorld.y - draftPoints[0].y)} fill="rgba(56,189,248,0.08)" stroke={tool === 'revcloud' ? '#4ade80' : '#38bdf8'} strokeWidth={0.1} />
                        )}
                        {tool === 'ellipse' && (
                          <ellipse cx={draftPoints[0].x} cy={draftPoints[0].y} rx={Math.max(0.2, Math.abs(cursorWorld.x - draftPoints[0].x))} ry={Math.max(0.2, Math.abs(cursorWorld.y - draftPoints[0].y))} fill="none" stroke="#38bdf8" strokeWidth={0.1} strokeDasharray="0.4 0.25" />
                        )}
                        {(tool === 'circle' || tool === 'polygon' || tool === 'arc') && <circle cx={draftPoints[0].x} cy={draftPoints[0].y} r={Math.max(0.2, dist(draftPoints[0], cursorWorld))} fill="none" stroke="#38bdf8" strokeWidth={0.1} />}
                      </g>
                    )
                  })()}

                  {marquee && (
                    <rect
                      x={Math.min(marquee.a.x, marquee.b.x)}
                      y={Math.min(marquee.a.y, marquee.b.y)}
                      width={Math.abs(marquee.b.x - marquee.a.x)}
                      height={Math.abs(marquee.b.y - marquee.a.y)}
                      fill={marquee.b.x >= marquee.a.x ? 'rgba(59,130,246,0.18)' : 'rgba(74,222,128,0.16)'}
                      stroke={marquee.b.x >= marquee.a.x ? '#3b82f6' : '#4ade80'}
                      strokeWidth={0.09}
                      strokeDasharray={marquee.b.x >= marquee.a.x ? undefined : '0.45 0.25'}
                    />
                  )}

                  {guidedPreview?.guide && (
                    <line
                      x1={guidedPreview.guide.a.x}
                      y1={guidedPreview.guide.a.y}
                      x2={guidedPreview.guide.b.x}
                      y2={guidedPreview.guide.b.y}
                      stroke="#f59e0b"
                      strokeWidth={0.18}
                      strokeDasharray="0.55 0.3"
                      opacity={0.9}
                    />
                  )}
                  {guidedPreview && guidedPreview.copies.map((cp) => {
                    if (cp.type === 'rect') return <rect key={cp.id} x={cp.x} y={cp.y} width={cp.w} height={cp.h} fill="rgba(245,158,11,0.18)" stroke="#f59e0b" strokeWidth={0.12} strokeDasharray="0.3 0.2" />
                    if (cp.type === 'line') return <line key={cp.id} x1={cp.x} y1={cp.y} x2={cp.x2} y2={cp.y2} stroke="#f59e0b" strokeWidth={0.14} strokeDasharray="0.3 0.2" />
                    if (cp.type === 'circle') return <circle key={cp.id} cx={cp.x} cy={cp.y} r={cp.r} fill="rgba(245,158,11,0.14)" stroke="#f59e0b" strokeWidth={0.12} />
                    if (cp.type === 'block') return <circle key={cp.id} cx={cp.x} cy={cp.y} r={0.8} fill="rgba(245,158,11,0.22)" stroke="#f59e0b" strokeWidth={0.12} />
                    return null
                  })}

                  {trimTrail.length >= 2 && (
                    <polyline
                      points={trimTrail.map((p) => `${p.x},${p.y}`).join(' ')}
                      fill="none"
                      stroke={shiftHeld ? '#4ade80' : '#ef4444'}
                      strokeWidth={0.14}
                      strokeDasharray="0.45 0.25"
                      opacity={0.9}
                    />
                  )}

                  {snap?.guideLine && (
                    <line
                      x1={snap.guideLine.a.x}
                      y1={snap.guideLine.a.y}
                      x2={snap.guideLine.b.x}
                      y2={snap.guideLine.b.y}
                      stroke={snap.kind === 'perpendicular' ? '#38bdf8' : snap.kind === 'tangent' ? '#e879f9' : '#86efac'}
                      strokeWidth={0.08}
                      strokeDasharray="0.35 0.22"
                      opacity={0.85}
                    />
                  )}

                  {snap && snap.kind !== 'grid' && (() => {
                    const x = snap.point.x
                    const y = snap.point.y
                    const s = Math.max(0.24, 6 / cam.scale)
                    const sw = Math.max(0.06, 1.8 / cam.scale)
                    if (snap.kind === 'midpoint') return <polygon points={`${x},${y + s * 1.1} ${x - s},${y - s * 0.8} ${x + s},${y - s * 0.8}`} fill="none" stroke="#22d3ee" strokeWidth={sw} />
                    if (snap.kind === 'center') return <circle cx={x} cy={y} r={s} fill="none" stroke="#34d399" strokeWidth={sw} />
                    if (snap.kind === 'quadrant') return <polygon points={`${x},${y + s} ${x + s},${y} ${x},${y - s} ${x - s},${y}`} fill="none" stroke="#4ade80" strokeWidth={sw} />
                    if (snap.kind === 'intersection') return <g stroke="#fbbf24" strokeWidth={sw * 1.15}><line x1={x - s} y1={y - s} x2={x + s} y2={y + s} /><line x1={x - s} y1={y + s} x2={x + s} y2={y - s} /></g>
                    if (snap.kind === 'perpendicular') return <g fill="none" stroke="#38bdf8" strokeWidth={sw * 1.1}><line x1={x - s} y1={y - s} x2={x + s} y2={y - s} /><line x1={x - s} y1={y - s} x2={x - s} y2={y + s} /><polyline points={`${x - s},${y - s * 0.2} ${x - s * 0.2},${y - s * 0.2} ${x - s * 0.2},${y - s}`} /></g>
                    if (snap.kind === 'tangent') return <g fill="none" stroke="#e879f9" strokeWidth={sw}><circle cx={x} cy={y} r={s * 0.78} /><line x1={x - s} y1={y + s * 0.85} x2={x + s} y2={y + s * 0.85} /></g>
                    if (snap.kind === 'nearest') return <polygon points={`${x - s},${y + s} ${x + s},${y + s} ${x - s},${y - s} ${x + s},${y - s}`} fill="none" stroke="#a3e635" strokeWidth={sw} />
                    if (snap.kind === 'extension') return <g stroke="#86efac" strokeWidth={sw}><line x1={x - s} y1={y} x2={x + s} y2={y} /><line x1={x} y1={y - s} x2={x} y2={y + s} /></g>
                    return <rect x={x - s} y={y - s} width={s * 2} height={s * 2} fill="none" stroke="#4ade80" strokeWidth={sw} />
                  })()}
                </g>
              </svg>
            )}
            {vpMode !== 'single' && doc.layout === 'Model' && (
              <div className="relative h-full w-full min-h-0 min-w-0 overflow-hidden bg-[#0d1016]">
                <span className="pointer-events-none absolute top-2 left-2 z-10 rounded bg-[#0b0e14]/80 px-1.5 py-0.5 text-[9px] text-[#93c5fd]">Live 3D Iso</span>
                <CadViewport3D doc={doc} defaultSplitStyle="Realistic" selectedIds={selectedIds} onSelect={(id) => setSelectedIds(id ? new Set([id]) : new Set())} />
              </div>
            )}
            </div>

            {inlineEdit && (() => {
              const target = doc.entities.find((ent) => ent.id === inlineEdit.id)
              const aiOn = isAiReady(aiCfg)
              const quick = target?.type === 'rect'
                ? ['wider 4', 'brick hatch', 'color #ef4444', 'double', 'delete']
                : target?.type === 'circle'
                  ? ['radius 5', 'color #38bdf8', 'double', 'delete']
                  : target?.type === 'text'
                    ? ['rename Living Room', 'color #fde047', 'delete']
                    : ['move right 2', 'color #38bdf8', 'delete']
              return (
                <div
                  role="dialog"
                  aria-modal="false"
                  aria-label="Inline Element Edit"
                  className="fixed z-40 max-h-[calc(100vh-80px)] w-80 max-w-[calc(100vw-24px)] overflow-y-auto rounded-xl border border-[#3b82f6]/80 bg-[#121722]/96 p-3 text-xs shadow-2xl backdrop-blur-md"
                  style={{ left: Math.max(12, Math.min(inlineEdit.x, window.innerWidth - 336)), top: Math.max(44, Math.min(inlineEdit.y, window.innerHeight - 210)) }}
                >
                  <div className="mb-1.5 flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="truncate font-semibold text-white">
                        Edit {target?.label || target?.type.toUpperCase() || 'Element'}
                      </div>
                      <div className="truncate text-[10px] text-[#94a3b8]">
                        {target ? `${target.type.toUpperCase()} · layer=${target.layerId}${target.type === 'rect' ? ` · ${(target.w ?? 0).toFixed(1)}×${(target.h ?? 0).toFixed(1)} ${doc.units}` : target.type === 'circle' ? ` · r=${(target.r ?? 0).toFixed(1)} ${doc.units}` : ''}` : ''}
                      </div>
                    </div>
                    <button type="button" onClick={() => setInlineEdit(null)} className="rounded px-1 text-[#8892a6] hover:bg-[#1e2636] hover:text-white">×</button>
                  </div>

                  <div className="mb-2 flex items-center justify-between text-[9.5px]">
                    <span className={aiOn ? 'text-[#86efac]' : 'text-[#fde047]'}>
                      {aiOn ? `● ${getPreset(aiCfg.provider).name} · ${aiCfg.model}` : '○ No API key — local rule mode'}
                    </span>
                    <button type="button" onClick={() => setShowAiModal(true)} className="text-[#93c5fd] hover:underline">
                      {aiOn ? 'Change' : 'Connect AI'}
                    </button>
                  </div>

                  <form
                    onSubmit={(ev) => {
                      ev.preventDefault()
                      void handleInlineAiSubmit(inlineEdit.id, inlineEdit.text)
                    }}
                    className="flex gap-1.5"
                  >
                    <input
                      autoFocus
                      disabled={inlineBusy}
                      value={inlineEdit.text}
                      onChange={(ev) => setInlineEdit({ ...inlineEdit, text: ev.target.value })}
                      placeholder={target?.type === 'text' ? 'rename Kitchen, color #fde047…' : 'make width 12, brick hatch, red…'}
                      className="min-w-0 flex-1 rounded-lg border border-[#323c52] bg-[#090d14] px-2.5 py-1.5 text-[11px] text-white outline-none focus:border-[#3b82f6] disabled:opacity-60"
                    />
                    <button
                      type="submit"
                      disabled={inlineBusy || !inlineEdit.text.trim()}
                      className="rounded-lg bg-[#2563eb] px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-[#1d4ed8] disabled:opacity-50"
                    >
                      {inlineBusy ? '…' : 'Apply'}
                    </button>
                  </form>

                  {inlineErr && (
                    <div className="mt-1.5 rounded border border-[#7f1d1d] bg-[#2a1215] px-2 py-1 text-[10px] text-[#fca5a5]">
                      {inlineErr}
                    </div>
                  )}

                  <div className="mt-2 flex flex-wrap gap-1">
                    {quick.map((q) => (
                      <button
                        key={q}
                        type="button"
                        disabled={inlineBusy}
                        onClick={() => void handleInlineAiSubmit(inlineEdit.id, q)}
                        className="rounded-full border border-[#2d374c] bg-[#1a2232] px-2 py-0.5 text-[9.5px] text-[#cbd5e1] hover:border-[#3b82f6] hover:text-white"
                      >
                        {q}
                      </button>
                    ))}
                  </div>
                </div>
              )
            })()}

            {showAiModal && <AiSettingsModal onClose={() => setShowAiModal(false)} onSaved={(c) => { setAiCfg(c); pushLog(`AI configured: ${getPreset(c.provider).name} (${c.model}) — stored locally.`) }} />}

            {promptModal && (
              <InputPromptDialog
                title={promptModal.title}
                label={promptModal.label}
                defaultValue={promptModal.defaultValue}
                confirmText={promptModal.confirmText}
                onConfirm={promptModal.onConfirm}
                onClose={() => setPromptModal(null)}
              />
            )}

            {showPlotModal && (
              <div className="fixed inset-0 z-50 grid place-items-center bg-black/75 p-6" onClick={() => setShowPlotModal(false)}>
                <div role="dialog" aria-modal="true" aria-label={`Plot - Model (${doc.name})`} className="flex h-[84vh] w-[min(94vw,820px)] flex-col rounded-lg border border-[#3b475f] bg-[#141923] p-4 text-xs shadow-2xl" onClick={(e) => e.stopPropagation()}>
                  <div className="mb-3 flex items-center justify-between font-semibold text-white">
                    <span>Plot - Model ({doc.name}) · {activePlotTable.name}</span>
                    <button type="button" onClick={() => setShowPlotModal(false)}>×</button>
                  </div>
                  <div className="mb-2 flex flex-wrap items-center gap-2">
                    <select value={plot.printer} onChange={(e) => setPlot({ ...plot, printer: e.target.value as PlotSettings['printer'] })} className="rounded border border-[#323c52] bg-[#0c1017] px-2 py-1 text-white">
                      <option value="pdf">Microsoft Print to PDF</option>
                      <option value="svg">Vector SVG</option>
                      <option value="dxf">AutoCAD DXF R2000</option>
                    </select>
                    <select value={plot.paperSize} onChange={(e) => setPlot({ ...plot, paperSize: e.target.value as PlotSettings['paperSize'] })} className="rounded border border-[#323c52] bg-[#0c1017] px-2 py-1 text-white">
                      {Object.keys(PAPER_SIZES_MM).map((k) => <option key={k}>{k}</option>)}
                    </select>
                    <select value={plot.plotStyle} onChange={(e) => setPlot({ ...plot, plotStyle: e.target.value })} className="rounded border border-[#323c52] bg-[#0c1017] px-2 py-1 text-white">
                      {listPlotTables(doc.customPlotTables).map((t) => (
                        <option key={t.id} value={t.id}>{t.name}</option>
                      ))}
                    </select>
                    <button type="button" onClick={() => setShowCtbEditor((v) => !v)} className={`rounded border px-2 py-1 text-[10.5px] ${showCtbEditor ? 'border-[#3b82f6] bg-[#1e3a5f] text-white' : 'border-[#323c52] bg-[#0c1017] text-[#93c5fd]'}`}>
                      Edit Pens
                    </button>
                    <button type="button" onClick={handleBatchPublish} className="rounded bg-[#1e293b] px-2.5 py-1 text-[10.5px] text-[#cbd5e1] hover:bg-[#334155]">Publish All</button>
                    <button type="button" onClick={() => { setShowPlotModal(false); void handleExecutePlot() }} className="ml-auto rounded bg-[#2563eb] px-4 py-1 font-semibold text-white">Plot / Export</button>
                  </div>
                  {showCtbEditor && (
                    <div className="mb-2">
                      <PlotStyleEditor
                        table={activePlotTable}
                        onChange={(nextTable) =>
                          updateDoc((d) => ({
                            ...d,
                            dirty: true,
                            customPlotTables: { ...(d.customPlotTables ?? {}), [nextTable.id]: nextTable },
                          }))
                        }
                      />
                    </div>
                  )}
                  <div className="min-h-0 flex-1 overflow-hidden rounded border border-[#323c52] bg-white p-2">
                    <img
                      alt={`Plot preview for ${doc.name}`}
                      className="h-full w-full object-contain"
                      src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(exportDocToSvg(doc, plot.plotStyle === 'monochrome.ctb', { plotTable: activePlotTable }))}`}
                    />
                  </div>
                </div>
              </div>
            )}

            {showHatchDlg && (
              <HatchGradientDialog
                selectedCount={selectedIds.size}
                initialPattern={activeHatch}
                onApply={({ pattern, angle, scale, color, color2 }) => {
                  const selRects = doc.entities.filter((e) => selectedIds.has(e.id) && e.type === 'rect')
                  if (selRects.length > 0) {
                    commitEntities(
                      doc.entities.map((e) => (selectedIds.has(e.id) && e.type === 'rect' ? { ...e, hatchPattern: pattern, hatchAngle: angle, hatchScale: scale, hatchColor: color, hatchColor2: color2 } : e)),
                      `HATCH (${pattern.toUpperCase()}, ${angle}°, ×${scale.toFixed(1)}) applied.`,
                    )
                  } else {
                    if (['concrete', 'brick', 'steel'].includes(pattern)) setActiveHatch(pattern as HatchSwatch)
                    setTool('hatch')
                    pushLog(`Command: HATCH (${pattern.toUpperCase()}) — click a rectangle.`)
                  }
                }}
                onClose={() => setShowHatchDlg(false)}
              />
            )}

            {showDimStyleDlg && (
              <DimensionStyleDialog
                styles={doc.dimStyles}
                activeId={doc.activeDimStyleId}
                onSetCurrent={(id) => { updateDoc((d) => ({ ...d, activeDimStyleId: id })); pushLog(`DimStyle → ${doc.dimStyles.find((s) => s.id === id)?.name}`) }}
                onAddStyle={(ns) => { updateDoc((d) => commitDimStyleTransaction(d, [...d.dimStyles, ns], `DimStyle +${ns.name}`, ns.id).doc); pushLog(`Created DimStyle "${ns.name}".`) }}
                onUpdateStyle={(id, patch) => updateDoc((d) => commitDimStyleTransaction(d, d.dimStyles.map((s) => (s.id === id ? { ...s, ...patch } : s)), 'DimStyle edit').doc)}
                onClose={() => setShowDimStyleDlg(false)}
              />
            )}

            {showHistPop && (
              <ActivityHistoryPopover
                past={doc.txPast ?? []}
                futureCount={doc.txFuture?.length ?? 0}
                indexStats={spatialIndexRef.current.stats()}
                onUndo={handleUndo}
                onRedo={handleRedo}
                onClose={() => setShowHistPop(false)}
              />
            )}

            {showOsnapPop && (
              <OsnapSettingsPopover
                settings={settings}
                onChange={(patch) => setSettings((s) => ({ ...s, ...patch }))}
                onClose={() => setShowOsnapPop(false)}
              />
            )}

            {quadEnabled && quadTarget && tool === 'select' && (() => {
              const target = entityMapRef.current.get(quadTarget.entityId)
              if (!target) return null
              return (
                <QuadCursor
                  entity={target}
                  screenX={quadTarget.x}
                  screenY={quadTarget.y}
                  units={doc.units}
                  onAction={handleQuadAction}
                  onDismiss={() => setQuadTarget(null)}
                />
              )
            })()}

            {gestureWheel && (
              <MouseGestures
                originX={gestureWheel.ox}
                originY={gestureWheel.oy}
                cursorX={gestureWheel.cx}
                cursorY={gestureWheel.cy}
              />
            )}

            {showInsertDlg && (
              <InsertBlockDialog
                onInsertExact={({ blockName, x, y, scale, rotationDeg }) => {
                  const def = getBlockDef(blockName)
                  commitEntities(
                    [...doc.entities, { id: nextId('b'), type: 'block', layerId: def?.defaultLayer ?? doc.activeLayerId, color: 'ByLayer', linetype: 'ByLayer', lineweight: 0, transparency: 0, material: 'ByLayer', thickness: blockName === 'Door' ? 7 : 2.2, blockName, x, y, scale, rotation: (rotationDeg * Math.PI) / 180, label: blockName }],
                    `INSERT ${blockName} at (${x}, ${y}), scale ${scale}.`,
                  )
                }}
                onPickOnScreen={(blockName) => { setActiveBlock(blockName); setTool('block_place'); pushLog(`INSERT ${blockName} — click canvas to place.`) }}
                onClose={() => setShowInsertDlg(false)}
              />
            )}

            {showDesignCenter && (
              <DesignCenterDialog
                docs={docs}
                onLoadTemplate={handleLoadTemplate}
                onSelectDoc={(id) => setActiveDocId(id)}
                onPickBlock={(name) => { setActiveBlock(name); setTool('block_place'); pushLog(`INSERT ${name} — click canvas to place.`) }}
                onClose={() => setShowDesignCenter(false)}
              />
            )}

            {showConstraintsDlg && (
              <ConstraintsDrawer
                constraints={doc.constraints ?? []}
                selectedIds={Array.from(selectedIds)}
                lastSolve={activeSolve}
                units={doc.units}
                onAddConstraint={handleAddConstraint}
                onDeleteConstraint={handleDeleteConstraint}
                onClearConstraints={() => {
                  updateDoc((d) => ({ ...d, dirty: true, constraints: [] }))
                  setLastSolveState(null)
                  pushLog('Cleared all parametric constraints.')
                }}
                onSolve={() => handleSolveConstraints()}
                onClose={() => setShowConstraintsDlg(false)}
              />
            )}

            {showMacroDlg && (
              <MacroConsoleDialog
                onRun={handleRunMacro}
                onClose={() => setShowMacroDlg(false)}
              />
            )}

            {showToolkitsDlg && (
              <ToolkitsDialog
                doc={doc}
                initialTab={toolkitsTab}
                onApplyHomePlan={handleApplyHomePlan}
                onPickBlock={(name) => {
                  setActiveBlock(name)
                  setTool('block_place')
                  setDraftPoints([])
                  pushLog(`INSERT ${name} — click canvas to place.`)
                }}
                onPickHatch={(pattern) => {
                  const selRects = doc.entities.filter((e) => selectedIds.has(e.id) && e.type === 'rect')
                  if (selRects.length > 0) {
                    commitEntities(
                      doc.entities.map((e) => (selectedIds.has(e.id) && e.type === 'rect' ? { ...e, hatchPattern: pattern } : e)),
                      `HATCH applied (${pattern}) to ${selRects.length} region(s).`,
                    )
                  } else if (pattern === 'concrete' || pattern === 'brick' || pattern === 'steel') {
                    handlePickHatch(pattern)
                  } else {
                    setShowHatchDlg(true)
                    pushLog(`HATCH "${pattern}" selected — pick a rectangle or use Hatch dialog.`)
                  }
                }}
                onInsertScheduleTable={handleInsertScheduleTable}
                onClose={() => setShowToolkitsDlg(false)}
              />
            )}

            {showXrefDlg && (
              <XrefManagerDialog
                xrefs={doc.xrefs}
                onAttachFile={handleAttachXref}
                onToggleVisible={(id) => updateDoc((d) => ({ ...d, dirty: true, xrefs: toggleXrefVisibility(d.xrefs, id) }))}
                onSetOpacity={(id, op) => updateDoc((d) => ({ ...d, dirty: true, xrefs: setXrefOpacity(d.xrefs, id, op) }))}
                onDetach={(id) => {
                  updateDoc((d) => ({ ...d, dirty: true, xrefs: detachXref(d.xrefs, id) }))
                  pushLog('Detached XREF underlay.')
                }}
                onClose={() => setShowXrefDlg(false)}
              />
            )}

            {showBomDlg && (
              <BomScheduleDialog
                docName={doc.name}
                rows={bomRows}
                onInsertTable={handleInsertBomTable}
                onClose={() => setShowBomDlg(false)}
              />
            )}

            {showTracerDlg && (
              <ImageTracerDialog
                units={doc.units}
                onInsertVectors={handleInsertTraced}
                onInsertUnderlayOnly={(u) => {
                  updateDoc((d) => ({ ...d, dirty: true, rasters: [...(d.rasters ?? []), u] }))
                  setShowTracerDlg(false)
                  pushLog(`RASTER underlay attached "${u.name}" (${u.w.toFixed(1)}×${u.h.toFixed(1)} ${doc.units}).`)
                  setTimeout(handleZoomExtents, 50)
                }}
                onClose={() => setShowTracerDlg(false)}
              />
            )}

            {showDiffDlg && (
              <ActivityDiffDialog
                doc={doc}
                docs={docs}
                snapshots={docSnapshots}
                diffReport={activeDiff}
                onSaveSnapshot={handleSaveSnapshot}
                onCompareSnapshot={(s) => handleCompareEntities(s.entities, s.label)}
                onCompareDoc={(od) => handleCompareEntities(od.entities, od.name)}
                onCompareFile={handleCompareFile}
                onRestoreSnapshot={handleRestoreSnapshot}
                onClearDiff={() => setDiffOverlay(null)}
                onClose={() => setShowDiffDlg(false)}
              />
            )}
          </div>

          {/* Model / Layout Tabs */}
          <div className="flex h-6 shrink-0 items-center justify-between border-t border-[#242c3c] bg-[#0e1219] px-2 text-[10px]">
            <div className="flex items-center gap-1">
              {(['Model', 'Layout1', 'Layout2'] as const).map((lt) => (
                <button key={lt} type="button" onClick={() => updateDoc((d) => ({ ...d, layout: lt }))} className={`rounded px-2 py-0.5 ${doc.layout === lt ? 'bg-[#1e3a5f] font-semibold text-white' : 'text-[#8892a6] hover:text-white'}`}>
                  {lt}
                </button>
              ))}
              <button type="button" onClick={handleNewDoc} className="px-1.5 text-[#8892a6] hover:text-white">+</button>
            </div>
            <div className="flex items-center gap-1 text-[9.5px]">
              <button type="button" onClick={() => setShowDimStyleDlg(true)} className="rounded bg-[#151c28] px-1.5 py-0.5 text-[#cbd5e1] hover:bg-[#1e3a5f] hover:text-white">DimStyle</button>
              <button type="button" onClick={() => setShowHatchDlg(true)} className="rounded bg-[#151c28] px-1.5 py-0.5 text-[#cbd5e1] hover:bg-[#1e3a5f] hover:text-white">Hatch</button>
              <button type="button" onClick={() => setShowDesignCenter(true)} className="rounded bg-[#151c28] px-1.5 py-0.5 text-[#cbd5e1] hover:bg-[#1e3a5f] hover:text-white">Templates</button>
              {(['check', 'list', 'id', 'area', 'measure', 'ai'] as const).map((u) => (
                <button key={u} type="button" onClick={() => handleUtility(u)} className="rounded bg-[#151c28] px-1.5 py-0.5 uppercase text-[#93c5fd] hover:bg-[#1e3a5f] hover:text-white">
                  {u === 'measure' ? 'Dist' : u}
                </button>
              ))}
            </div>
          </div>

          {/* Full-width Command Line Docked Directly Beneath Canvas */}
          <div className="flex h-[108px] shrink-0 flex-col border-t border-[#252c3b] bg-[#0d1118] px-2.5 py-1.5 font-mono text-[10.5px]">
            <div className="mb-1 flex items-center justify-between text-[9.5px] text-[#8892a6]">
              <span className="font-sans font-semibold text-[#cbd5e1]">Command Line</span>
              <span>Type HELP · Coords: 10,5 | @5,0 | @5&lt;45</span>
            </div>
            <div className="flex-1 overflow-y-auto leading-snug text-[#cbd5e1]">
              {cmdLog.map((line, i) => (
                <div key={i} className="whitespace-pre-wrap">{line}</div>
              ))}
              <div ref={logEndRef} />
            </div>
            <form onSubmit={(e) => { e.preventDefault(); handleCommandSubmit() }} className="mt-1 flex items-center gap-1.5 rounded border border-[#2d374c] bg-[#080b10] px-2 py-0.5">
              <span className="text-[#38bdf8]">&gt;</span>
              <input
                value={cmdInput}
                onChange={(e) => setCmdInput(e.target.value)}
                placeholder="Type a command..."
                className="flex-1 bg-transparent text-[10.5px] text-white outline-none placeholder:text-[#4b5563]"
              />
            </form>
          </div>
        </div>

        {/* RIGHT: Properties + Layers (top) + Calculator (bottom) */}
        <RightDockPanels
          doc={doc}
          selectedEntity={selectedEntity}
          selectedCount={selectedIds.size}
          centerWorld={propBounds}
          onUpdateSelected={(patch) => {
            if (!selectedEntity) return
            commitEntities(doc.entities.map((e) => (e.id === selectedEntity.id ? { ...e, ...patch } : e)))
          }}
          onUpdateLayer={(layerId, patch) => updateDoc((d) => commitLayerTransaction(d, d.layers.map((l) => (l.id === layerId ? { ...l, ...patch } : l)), `Layer ${layerId}`).doc)}
          onAddLayer={(name) => {
            const nl: CadLayer = { id: name.toLowerCase().replace(/[^a-z0-9]+/g, '_'), name, color: '#93c5fd', visible: true, frozen: false, locked: false, linetype: 'Continuous', lineweight: 0.25 }
            updateDoc((d) => commitLayerTransaction(d, [...d.layers, nl], `Layer +${name}`, nl.id).doc)
            pushLog(`Layer "${name}" added.`)
          }}
          onDeleteLayer={(layerId) => {
            if (layerId === '0') return pushLog('Layer "0" cannot be deleted.')
            updateDoc((d) => commitLayerTransaction(d, d.layers.filter((l) => l.id !== layerId), `Layer -${layerId}`, '0').doc)
            pushLog(`Deleted layer "${layerId}".`)
          }}
          onSetActiveLayer={(layerId) => updateDoc((d) => ({ ...d, activeLayerId: layerId }))}
          onSetVisualStyle={handleSetVisualStyle}
          onSendCalcToCmd={(v) => { setCmdInput((prev) => `${prev}${prev ? ' ' : ''}${v}`); pushLog(`QuickCalc → Cmd: ${v}`) }}
        />
      </div>

      {/* Bottom Status Bar matching screenshot */}
      <footer className="flex h-6 shrink-0 items-center justify-between border-t border-[#252c3b] bg-[#0b0e14] px-2.5 text-[10px]">
        <div className="flex items-center gap-3">
          <span className="num text-[#cbd5e1]">{cursorWorld.x.toFixed(4)}, {cursorWorld.y.toFixed(4)}, 0.0000</span>
          <span className="hidden items-center gap-1 text-[9.5px] text-[#86efac] md:flex" title="Automatically saved locally on this device">
            <span className="h-1.5 w-1.5 rounded-full bg-[#4ade80]" />
            Saved locally{savedAt ? ` · ${formatSavedTime(savedAt)}` : ''}
          </span>
        </div>
        <div className="flex items-center gap-1">
          <span className="rounded bg-[#1b2230] px-1.5 py-0.5 font-medium text-[#93c5fd]">{doc.layout.toUpperCase()}</span>
          {([['grid', 'grid', 'Grid'], ['snap', 'snap', 'Snap'], ['ortho', 'ortho', 'Ortho F8'], ['polar', 'polar', 'Polar'], ['osnap', 'osnap', 'Osnap F3'], ['lwDisplay', 'lw', 'Lineweight']] as [keyof DraftingSettings, CadIconName, string][]).map(([k, ic, label]) => (
            <button key={k} type="button" title={label} aria-label={label} onClick={() => setSettings((s) => ({ ...s, [k]: !s[k] }))} className={`grid h-5 w-5 place-items-center rounded ${settings[k] ? 'bg-[#1e3a5f] text-white' : 'text-[#64748b] hover:bg-[#1a2232] hover:text-white'}`}>
              <CadIcon name={ic} size={13} />
            </button>
          ))}
          <button
            type="button"
            title="Toggle Quad Cursor Hover Menu (QUAD)"
            onClick={() => { setQuadEnabled((v) => !v); setQuadTarget(null) }}
            className={`rounded px-1.5 py-0.5 text-[9px] font-bold ${quadEnabled ? 'bg-[#1d4ed8] text-white' : 'text-[#64748b] hover:bg-[#1a2232] hover:text-white'}`}
          >
            Q
          </button>
          <button
            type="button"
            title="Toggle Right-Drag Mouse Gestures Wheel (GESTURES)"
            onClick={() => { setGesturesEnabled((v) => !v); setGestureWheel(null) }}
            className={`rounded px-1.5 py-0.5 text-[9px] font-bold ${gesturesEnabled ? 'bg-[#0f766e] text-white' : 'text-[#64748b] hover:bg-[#1a2232] hover:text-white'}`}
          >
            MG
          </button>
          <button
            type="button"
            title="OSNAP Mode Settings (OS)"
            onClick={() => setShowOsnapPop((v) => !v)}
            className={`rounded px-1 text-[9px] font-semibold ${showOsnapPop ? 'bg-[#2563eb] text-white' : 'text-[#93c5fd] hover:bg-[#1a2232]'}`}
          >
            OS▾
          </button>
          <select
            value={doc.units}
            onChange={(e) => { updateDoc((d) => ({ ...d, units: e.target.value as CadDocument['units'] })); pushLog(`Units → ${e.target.value}`) }}
            className="rounded border border-[#2a3346] bg-[#131823] px-1 text-[9.5px] text-[#93c5fd]"
            title="Drawing Units"
          >
            <option value="ft">ft</option>
            <option value="m">m</option>
            <option value="mm">mm</option>
          </select>
          <select value={annoScale} onChange={(e) => setAnnoScale(e.target.value)} className="rounded border border-[#2a3346] bg-[#131823] px-1 text-[9.5px] text-white">
            {['1:1', '1:25', '1:50', '1:100'].map((sc) => <option key={sc}>{sc}</option>)}
          </select>
          <div className="relative hidden shrink-0 items-center sm:flex">
            <select
              value={workspaceMode}
              onChange={(e) => {
                const mode = e.target.value as 'Drafting & Annotation' | '3D Modeling'
                setWorkspaceMode(mode)
                handleSetVisualStyle(mode === '3D Modeling' ? 'Shaded with Edges' : '2D Wireframe')
              }}
              className="h-5 appearance-none whitespace-nowrap rounded border border-[#2a3346] bg-[#131823] pl-2 pr-5 text-[9.5px] leading-5 text-[#e2e8f0]"
            >
              <option value="Drafting & Annotation">Drafting &amp; Annotation</option>
              <option value="3D Modeling">3D Modeling</option>
            </select>
            <span className="pointer-events-none absolute top-1/2 right-1.5 -translate-y-1/2 text-[8px] leading-none text-[#94a3b8]">▾</span>
          </div>
        </div>
      </footer>
    </div>
  )
}
