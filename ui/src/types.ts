// Mirrors api/events.py, checks/report.py, twins/models.py and grammar/schema.py (CALIPER_02 §6-7, §11)

export type Face = '+X' | '-X' | '+Y' | '-Y' | '+Z' | '-Z'

// a number, or an expression like "@dev.x + 2*$wall"
export type Val = number | string

export interface Param {
  name: string
  min: number
  max: number
  default: number
  unit: 'mm' | 'deg'
}

// the grammar's op types; revolve, loft and hole_pattern came with "any prompt"
export type OpType =
  | 'box'
  | 'cylinder'
  | 'polygon_extrude'
  | 'hole'
  | 'union'
  | 'cut'
  | 'intersect'
  | 'fillet'
  | 'chamfer'
  | 'shell'
  | 'translate'
  | 'rotate'
  | 'mirror'
  | 'revolve'
  | 'loft'
  | 'hole_pattern'

// one step of a design. Only the type and id are read here; every other field depends on the type
// (a shell may have no selector), and a type this list doesn't know still shows by its name
export interface Op {
  op: OpType | (string & {})
  id: string
  [field: string]: unknown
}

export interface DesignTemplate {
  strategy: string
  params: Param[]
  device_pose: { at: Val[]; rotate_deg: Val[] }
  ops: Op[]
  output: string
}

// ConstraintSheet.device_id for a part that fits no device (twins/models.py NO_DEVICE)
export const NO_DEVICE = 'none'

// "object" is a freestanding part; the others say how the part holds its device
export type PartType = 'stand' | 'mount' | 'bracket' | 'enclosure' | 'clip' | 'object'

// which feature of the built part a size from the request names (twins/models.py SizeKind)
export type SizeKind = 'overall' | 'hole' | 'opening' | 'wall' | 'depth' | 'spacing' | 'device'

// one size the person wrote, in mm (twins/models.py StatedSize)
export interface StatedSize {
  what: string
  mm: number
  kind: SizeKind
  said: string
}

// one stated size measured on the built part (checks/report.py SizeMatch)
export interface SizeMatch {
  what: string
  kind: string
  asked_mm: number
  // the closest matching feature's size; null when the part has no feature of that kind
  got_mm: number | null
  feature: string
  ok: boolean
}

export interface ConstraintSheet {
  part_type: PartType
  // a library twin's id, a "tmp_" id for a device built from the person's numbers, or "none"
  device_id: string
  orientation: { tilt_deg: number | null; face_up: Face }
  clearance_mm: number
  min_wall_mm: number
  bed_mm: number[]
  open_ports: string[]
  must_be_stable: boolean
  max_overhang_frac: number
  objective: string
  notes: string
  // the outer sizes the person asked the part to have, mm, any order; only for a part that fits no device
  part_size_mm?: number[] | null
  // what is being made, in a few words, and every size the request gives; left out by older runs
  part?: string | null
  sizes?: StatedSize[] | null
}

// null means the check didn't run
export interface CheckReport {
  design_id: string
  sample_id: string
  params: Record<string, number>
  valid_solid: boolean
  bbox_mm: number[] | null
  bed_ok: boolean | null
  // a part with no device whose request names its outer sizes: it has them; left out when nothing was asked
  size_ok?: boolean | null
  // "matches your sizes": every size the request gives, measured on the part; left out when it gives none
  sizes_match?: SizeMatch[] | null
  collision_mm3: number | null
  min_clearance_mm: number | null
  ports_blocked: string[] | null
  supported: boolean | null
  // stands and mounts: every device face pointing down rests on the part
  retained?: boolean | null
  // the device's angle to the desk, 90 = upright (only when the sheet asks for a tilt)
  tilt_deg?: number | null
  stable: boolean | null
  overhang_frac: number | null
  volume_mm3: number | null
  grams_est: number | null
  passed: boolean
  reasons: string[]
  score: number | null
  [extra: string]: unknown
}

export interface Primitive {
  // a mesh is the device's real shape from someone's CAD file; its STL is the twin's stl_url
  shape: 'box' | 'cylinder' | 'mesh'
  size?: number[] | null
  radius?: number | null
  height?: number | null
  at: number[]
  file?: string | null
}

export interface Port {
  id: string
  face: Face
  center_uv: number[]
  size_wh: number[]
  keepout_depth_mm: number
}

// GET /twins adds bbox_mm and accuracy to each twin; GET /runs/{id}/twin sends one in the same shape
export interface DeviceTwin {
  id: string
  name: string
  mass_g: number | null
  body: Primitive[]
  ports: Port[]
  support_face: Face
  bbox_mm: number[]
  // how far the numbers can be trusted (twins/accuracy.py): placeholder, estimated or measured; "from_cad" for a
  // twin made from someone's CAD file (POST /twins/from-import), which also has the three fields below
  accuracy?: string
  shape_note?: string
  stl_url?: string
  source?: string | null
}

// one fix the loop tried (api/events.py TryInfo)
export interface TryInfo {
  source: 'pose' | 'seat' | 'bridge' | 'sweep' | 'qwen' | 'cut'
  action: string
  summary: string
  outcome: 'kept' | 'no_gain' | 'bad_patch'
  before: string
  after: string
}

export interface Telemetry {
  gpu_util: number | null
  tok_per_s: number
  cpu_cores: number[]
  checks_per_s: number
  mem_used_gb: number
}

// grammar/patch.py: one recommended change; `change` is a patch op, discriminated by `action`
export interface PatchOp {
  action: 'set_param' | 'set_range' | 'add_param' | 'replace_op' | 'insert_ops' | 'remove_op' | 'set_pose'
  [field: string]: unknown
}

export interface Recommendation {
  kind: 'fix' | 'improve' | 'add_feature'
  issue: string
  evidence: string
  change: PatchOp
  expected: string
  confidence: number
}

export interface RecommendationSet {
  summary: string
  recommendations: Recommendation[]
}

interface Base {
  run_id: string
  // seconds since the run started
  t: number
}

export type RunEvent =
  | (Base & { type: 'spec_ready'; sheet: ConstraintSheet })
  | (Base & { type: 'designer_started'; designer_id: number; hint: string })
  | (Base & { type: 'template_ready'; designer_id: number; template: DesignTemplate })
  | (Base & { type: 'compile_failed'; designer_id: number; error: string })
  | (Base & { type: 'sweep_progress'; designer_id: number; evaluated: number; passed: number; total: number })
  | (Base & { type: 'candidate_passed'; designer_id: number; design_id: string; report: CheckReport; stl_url: string })
  | (Base & { type: 'repair_started'; designer_id: number; summary: string; attempt: number })
  | (Base & { type: 'designer_dead'; designer_id: number; reason: string })
  | (Base & { type: 'run_done'; winners: string[] })
  | (Base & { type: 'recommendations_ready'; designer_id: number; iteration: number; recs: RecommendationSet })
  | (Base & {
      type: 'iteration_done'
      designer_id: number
      iteration: number
      report: CheckReport
      png_urls: string[]
      kept: boolean
      // every fix tried in this iteration; recordings from before the field don't have it
      tries?: TryInfo[]
    })
  | (Base & { type: 'telemetry' } & Telemetry)

export const EVENT_TYPES = new Set<RunEvent['type']>([
  'spec_ready',
  'designer_started',
  'template_ready',
  'compile_failed',
  'sweep_progress',
  'candidate_passed',
  'repair_started',
  'designer_dead',
  'run_done',
  'recommendations_ready',
  'iteration_done',
  'telemetry',
])

// POST /runs when the request lacks numbers only the person knows: no run started
export interface RunQuestion {
  // one plain sentence to show the person
  question: string
  missing_info: string[]
}

// POST /runs answers with a started run or with a question
export type RunStart = { run_id: string } | RunQuestion

export interface RunInfo {
  id: string
  request: string
  // what the run record holds for its device; the run's sheet is what the UI goes by
  device_id: string | null
  mode: 'grammar' | 'freeform'
  // "replay" means a recorded run is being played back
  source: 'live' | 'replay' | null
  n_designers: number
  started_at: string
  // why a live run stopped early, if it did
  error?: string | null
}
