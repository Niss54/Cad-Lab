// Client for CAD Collaboration & Revision Control endpoints (/collab/* in api/collab.py)

import { API_URL, apiUrl } from '../backend'

export const DEFAULT_COLLAB_API_BASE: string = API_URL

export interface CollabProject {
  id: string
  name: string
  description: string
  created_by: string
  created_at: string
}

export interface CollabBranch {
  project_id: string
  name: string
  head_revision_id: string | null
  created_by: string
  created_at: string
}

export interface CollabRevision {
  id: string
  project_id: string
  branch: string
  parent_id: string | null
  merge_parent_id: string | null
  kind: string
  author: string
  message: string
  template_sha256: string | null
  artifacts: Record<string, { sha256: string; size_bytes: number; filename?: string }>
  created_at: string
}

export interface CollabVersion {
  id: string
  project_id: string
  name: string
  revision_id: string
  author: string
  note: string
  created_at: string
}

export interface CollabComment {
  id: string
  project_id: string
  revision_id: string | null
  layer: string
  author: string
  target_ref: string | null
  anchor_xyz: number[] | null
  body: string
  status: 'open' | 'resolved'
  created_at: string
  resolved_at: string | null
  resolved_by: string | null
}

export interface CollabLock {
  project_id: string
  resource_key: string
  holder: string
  reason: string
  acquired_at: string
  expires_at: string
}

export interface SemanticDiffResult {
  rev_a: string
  rev_b: string
  classification: string
  summary: string
  params: { added: string[]; removed: string[]; modified: { name: string; changes: Record<string, unknown> }[] }
  ops: { added: string[]; removed: string[]; modified: { id: string; op: string }[]; reordered: boolean }
  device_pose_changed: boolean
  output_changed: boolean
}

async function parseJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    const detail = body?.detail
    throw new Error(typeof detail === 'string' ? detail : `${res.status} ${res.statusText}`)
  }
  return res.json() as Promise<T>
}

export const listProjects = (base: string) =>
  fetch(apiUrl('/collab/projects', base)).then((r) => parseJson<{ projects: CollabProject[] }>(r))

export const createProject = (base: string, name: string, author = 'niss', description = '') =>
  fetch(apiUrl('/collab/projects', base), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, author, description }),
  }).then((r) => parseJson<CollabProject>(r))

export const listBranches = (base: string, projectId: string) =>
  fetch(apiUrl(`/collab/projects/${encodeURIComponent(projectId)}/branches`, base)).then((r) =>
    parseJson<{ branches: CollabBranch[] }>(r),
  )

export const createBranch = (base: string, projectId: string, name: string, fromBranch = 'main', author = 'niss') =>
  fetch(apiUrl(`/collab/projects/${encodeURIComponent(projectId)}/branches`, base), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, from_branch: fromBranch, author }),
  }).then((r) => parseJson<CollabBranch>(r))

export const listRevisions = (base: string, projectId: string) =>
  fetch(apiUrl(`/collab/projects/${encodeURIComponent(projectId)}/revisions`, base)).then((r) =>
    parseJson<{ revisions: CollabRevision[] }>(r),
  )

export const listVersions = (base: string, projectId: string) =>
  fetch(apiUrl(`/collab/projects/${encodeURIComponent(projectId)}/versions`, base)).then((r) =>
    parseJson<{ versions: CollabVersion[] }>(r),
  )

export const createVersion = (base: string, projectId: string, name: string, revisionId: string, author = 'niss') =>
  fetch(apiUrl(`/collab/projects/${encodeURIComponent(projectId)}/versions`, base), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, revision_id: revisionId, author }),
  }).then((r) => parseJson<CollabVersion>(r))

export const listComments = (base: string, projectId: string) =>
  fetch(apiUrl(`/collab/projects/${encodeURIComponent(projectId)}/comments`, base)).then((r) =>
    parseJson<{ comments: CollabComment[] }>(r),
  )

export const addComment = (
  base: string,
  projectId: string,
  body: string,
  opts: { author?: string; revision_id?: string; layer?: string; target_ref?: string } = {},
) =>
  fetch(apiUrl(`/collab/projects/${encodeURIComponent(projectId)}/comments`, base), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ body, ...opts }),
  }).then((r) => parseJson<CollabComment>(r))

export const resolveComment = (base: string, commentId: string, resolvedBy = 'niss') =>
  fetch(apiUrl(`/collab/comments/${encodeURIComponent(commentId)}`, base), {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ resolved_by: resolvedBy, status: 'resolved' }),
  }).then((r) => parseJson<CollabComment>(r))

export const listLocks = (base: string, projectId: string) =>
  fetch(apiUrl(`/collab/projects/${encodeURIComponent(projectId)}/locks`, base)).then((r) =>
    parseJson<{ locks: CollabLock[] }>(r),
  )

export const diffRevisions = (base: string, revA: string, revB: string) =>
  fetch(apiUrl(`/collab/diff?rev_a=${encodeURIComponent(revA)}&rev_b=${encodeURIComponent(revB)}`, base)).then((r) =>
    parseJson<SemanticDiffResult>(r),
  )
