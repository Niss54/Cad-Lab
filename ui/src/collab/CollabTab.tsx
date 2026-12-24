import { useCallback, useEffect, useState } from 'react'
import { apiUrl } from '../backend'
import {
  DEFAULT_COLLAB_API_BASE,
  addComment,
  createBranch,
  createProject,
  diffRevisions,
  listBranches,
  listComments,
  listLocks,
  listProjects,
  listRevisions,
  listVersions,
  resolveComment,
  type CollabBranch,
  type CollabComment,
  type CollabLock,
  type CollabProject,
  type CollabRevision,
  type CollabVersion,
  type SemanticDiffResult,
} from './collabApi'

interface Props {
  apiBase?: string
}

export default function CollabTab({ apiBase = DEFAULT_COLLAB_API_BASE }: Props) {
  const base = apiBase.replace(/\/$/, '')
  const [projects, setProjects] = useState<CollabProject[]>([])
  const [selectedId, setSelectedId] = useState<string>('')
  const [branches, setBranches] = useState<CollabBranch[]>([])
  const [revisions, setRevisions] = useState<CollabRevision[]>([])
  const [versions, setVersions] = useState<CollabVersion[]>([])
  const [comments, setComments] = useState<CollabComment[]>([])
  const [locks, setLocks] = useState<CollabLock[]>([])
  const [newProjName, setNewProjName] = useState('')
  const [newBranchName, setNewBranchName] = useState('')
  const [commentText, setCommentText] = useState('')
  const [commentLayer, setCommentLayer] = useState('review_default')
  const [revA, setRevA] = useState('')
  const [revB, setRevB] = useState('')
  const [diff, setDiff] = useState<SemanticDiffResult | null>(null)
  const [error, setError] = useState<string | null>(null)

  const refreshProjects = useCallback(async () => {
    setError(null)
    try {
      const res = await listProjects(base)
      setProjects(res.projects)
      setSelectedId((prev) => prev || res.projects[0]?.id || '')
    } catch (err) {
      setError(`Couldn't reach /collab API at ${base}: ${(err as Error).message}`)
    }
  }, [base])

  const refreshProjectData = useCallback(async (pid: string) => {
    if (!pid) return
    try {
      const [b, r, v, c, l] = await Promise.all([
        listBranches(base, pid),
        listRevisions(base, pid),
        listVersions(base, pid),
        listComments(base, pid),
        listLocks(base, pid),
      ])
      setBranches(b.branches)
      setRevisions(r.revisions)
      setVersions(v.versions)
      setComments(c.comments)
      setLocks(l.locks)
      if (r.revisions.length >= 2) {
        setRevA((prev) => prev || r.revisions[1].id)
        setRevB((prev) => prev || r.revisions[0].id)
      }
    } catch (err) {
      setError((err as Error).message)
    }
  }, [base])

  useEffect(() => {
    void refreshProjects()
  }, [refreshProjects])

  useEffect(() => {
    void refreshProjectData(selectedId)
  }, [selectedId, refreshProjectData])

  const onCreateProject = async () => {
    if (!newProjName.trim()) return
    try {
      const p = await createProject(base, newProjName.trim())
      setNewProjName('')
      await refreshProjects()
      setSelectedId(p.id)
    } catch (err) {
      setError((err as Error).message)
    }
  }

  const onCreateBranch = async () => {
    if (!selectedId || !newBranchName.trim()) return
    try {
      await createBranch(base, selectedId, newBranchName.trim())
      setNewBranchName('')
      await refreshProjectData(selectedId)
    } catch (err) {
      setError((err as Error).message)
    }
  }

  const onAddComment = async () => {
    if (!selectedId || !commentText.trim()) return
    try {
      await addComment(base, selectedId, commentText.trim(), { layer: commentLayer, revision_id: revisions[0]?.id })
      setCommentText('')
      await refreshProjectData(selectedId)
    } catch (err) {
      setError((err as Error).message)
    }
  }

  const onDiff = async () => {
    if (!revA || !revB) return
    try {
      setDiff(await diffRevisions(base, revA, revB))
    } catch (err) {
      setError((err as Error).message)
    }
  }

  return (
    <section aria-label="CAD Collaboration" className="mx-auto flex max-w-6xl flex-col gap-5 p-6 text-ink">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-divider pb-4">
        <div>
          <h2 className="text-lg font-semibold">CAD Collaboration &amp; Revision Hub</h2>
          <p className="text-[0.8125rem] text-secondary">
            Content-addressed immutable revisions, lightweight branches, frozen milestones, semantic CAD diffs, layered review comments, TTL checkout locks, and SHA-256-verified share bundles.
          </p>
        </div>
        <div className="flex gap-2">
          <input
            type="text"
            placeholder="New project name…"
            value={newProjName}
            onChange={(e) => setNewProjName(e.target.value)}
            className="rounded-[4px] border border-field-border bg-surface px-2.5 py-1.5 text-[0.8125rem]"
          />
          <button
            type="button"
            onClick={() => void onCreateProject()}
            className="rounded-[4px] bg-blue px-3 py-1.5 text-[0.8125rem] font-medium text-white"
          >
            Create
          </button>
        </div>
      </header>

      {error && (
        <div role="alert" className="rounded-[4px] border border-error/40 bg-error/10 p-3 text-[0.8125rem] text-error">
          {error}
        </div>
      )}

      {projects.length > 0 && (
        <div className="flex flex-wrap items-center gap-3">
          <label htmlFor="collab-project" className="text-[0.8125rem] font-medium">
            Project:
          </label>
          <select
            id="collab-project"
            value={selectedId}
            onChange={(e) => setSelectedId(e.target.value)}
            className="rounded-[4px] border border-field-border bg-surface px-2.5 py-1.5 text-[0.8125rem]"
          >
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} ({p.id})
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => void refreshProjectData(selectedId)}
            className="rounded-[4px] border border-field-border bg-panel px-2.5 py-1.5 text-[0.8125rem]"
          >
            Refresh
          </button>
        </div>
      )}

      {selectedId && (
        <div className="grid gap-4 lg:grid-cols-2">
          {/* Branches & Frozen Versions */}
          <div className="flex flex-col gap-3 rounded-[4px] border border-divider bg-surface p-4">
            <h3 className="text-[0.9375rem] font-semibold">Branches &amp; Frozen Versions</h3>
            <div className="flex gap-2">
              <input
                type="text"
                placeholder="Branch name (e.g. feat/lighter-base)"
                value={newBranchName}
                onChange={(e) => setNewBranchName(e.target.value)}
                className="min-w-0 flex-1 rounded-[4px] border border-field-border bg-panel px-2.5 py-1.5 text-[0.8125rem]"
              />
              <button
                type="button"
                onClick={() => void onCreateBranch()}
                className="rounded-[4px] border border-field-border bg-panel px-3 py-1.5 text-[0.8125rem] font-medium"
              >
                Branch
              </button>
            </div>
            <ul className="flex flex-col gap-1 text-[0.75rem]">
              {branches.map((b) => (
                <li key={b.name} className="flex items-center justify-between rounded-[3px] border border-divider bg-panel px-2.5 py-1.5">
                  <span className="font-mono font-medium">{b.name}</span>
                  <span className="num text-secondary">{b.head_revision_id ?? 'empty'}</span>
                </li>
              ))}
            </ul>
            {versions.length > 0 && (
              <div className="border-t border-divider pt-2 text-[0.75rem]">
                <div className="mb-1 font-medium">Frozen Versions</div>
                <ul className="flex flex-col gap-1">
                  {versions.map((v) => (
                    <li key={v.id} className="flex justify-between text-secondary">
                      <span className="font-medium text-ink">{v.name}</span>
                      <span className="num">{v.revision_id}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          {/* Active Checkout Locks */}
          <div className="flex flex-col gap-3 rounded-[4px] border border-divider bg-surface p-4">
            <h3 className="text-[0.9375rem] font-semibold">Advisory Checkout Locks (TTL)</h3>
            {locks.length === 0 ? (
              <p className="text-[0.8125rem] text-secondary">No active locks. Binary CAD files can be checked out with TTL expiry to avoid silent overwrites.</p>
            ) : (
              <ul className="flex flex-col gap-1.5 text-[0.75rem]">
                {locks.map((l) => (
                  <li key={l.resource_key} className="rounded-[3px] border border-divider bg-panel p-2">
                    <div className="flex justify-between">
                      <span className="font-mono font-medium">{l.resource_key}</span>
                      <span className="text-warning">held by {l.holder}</span>
                    </div>
                    <div className="text-secondary">Expires: {l.expires_at}</div>
                  </li>
                ))}
              </ul>
            )}
          </div>

          {/* Revision History & Share Bundle */}
          <div className="flex flex-col gap-3 rounded-[4px] border border-divider bg-surface p-4 lg:col-span-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-[0.9375rem] font-semibold">Immutable Revision History ({revisions.length})</h3>
              {revisions.length >= 2 && (
                <div className="flex flex-wrap items-center gap-2 text-[0.75rem]">
                  <select value={revA} onChange={(e) => setRevA(e.target.value)} className="rounded-[4px] border border-field-border bg-panel px-2 py-1">
                    {revisions.map((r) => (
                      <option key={r.id} value={r.id}>{r.id}</option>
                    ))}
                  </select>
                  <span>→</span>
                  <select value={revB} onChange={(e) => setRevB(e.target.value)} className="rounded-[4px] border border-field-border bg-panel px-2 py-1">
                    {revisions.map((r) => (
                      <option key={r.id} value={r.id}>{r.id}</option>
                    ))}
                  </select>
                  <button type="button" onClick={() => void onDiff()} className="rounded-[4px] border border-field-border bg-panel px-2.5 py-1 font-medium">
                    Semantic Diff
                  </button>
                </div>
              )}
            </div>

            {diff && (
              <div className="rounded-[4px] border border-divider bg-panel p-3 text-[0.75rem]">
                <strong>{diff.summary}</strong>
                <div className="mt-1 text-secondary">
                  Params +{diff.params.added.length}/-{diff.params.removed.length}/~{diff.params.modified.length} · Ops +{diff.ops.added.length}/-{diff.ops.removed.length}/~{diff.ops.modified.length}
                </div>
              </div>
            )}

            <ul className="flex flex-col gap-1.5 text-[0.75rem]">
              {revisions.map((r) => (
                <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 rounded-[3px] border border-divider bg-panel px-3 py-2">
                  <div>
                    <span className="font-mono font-semibold">{r.id}</span>{' '}
                    <span className="text-secondary">[{r.branch} · {r.kind}]</span> — {r.message}
                    <div className="text-secondary">by {r.author} · {r.created_at}</div>
                  </div>
                  <a
                    href={apiUrl(`/collab/projects/${encodeURIComponent(selectedId)}/revisions/${encodeURIComponent(r.id)}/bundle`, base)}
                    className="rounded-[4px] border border-field-border bg-surface px-2.5 py-1 font-medium hover:bg-panel"
                  >
                    Export Bundle
                  </a>
                </li>
              ))}
            </ul>
          </div>

          {/* Non-destructive Review Comment Layers */}
          <div className="flex flex-col gap-3 rounded-[4px] border border-divider bg-surface p-4 lg:col-span-2">
            <h3 className="text-[0.9375rem] font-semibold">Layered Review Comments (Non-Destructive)</h3>
            <div className="flex flex-wrap gap-2">
              <input
                type="text"
                placeholder="Layer (e.g. manufacturing_review)"
                value={commentLayer}
                onChange={(e) => setCommentLayer(e.target.value)}
                className="w-52 rounded-[4px] border border-field-border bg-panel px-2.5 py-1.5 text-[0.8125rem]"
              />
              <input
                type="text"
                placeholder="Add review note pinned to latest revision…"
                value={commentText}
                onChange={(e) => setCommentText(e.target.value)}
                className="min-w-0 flex-1 rounded-[4px] border border-field-border bg-panel px-2.5 py-1.5 text-[0.8125rem]"
              />
              <button
                type="button"
                onClick={() => void onAddComment()}
                className="rounded-[4px] bg-blue px-3 py-1.5 text-[0.8125rem] font-medium text-white"
              >
                Comment
              </button>
            </div>
            <ul className="flex flex-col gap-1.5 text-[0.75rem]">
              {comments.map((c) => (
                <li key={c.id} className="flex items-start justify-between gap-2 rounded-[3px] border border-divider bg-panel p-2.5">
                  <div>
                    <span className="font-mono text-secondary">[{c.layer}]</span> <strong>{c.author}:</strong> {c.body}
                    <div className="text-secondary">
                      status: {c.status}
                      {c.revision_id ? ` · rev ${c.revision_id}` : ''}
                      {c.anchor_xyz ? ` · xyz [${c.anchor_xyz.join(', ')}]` : ''}
                    </div>
                  </div>
                  {c.status === 'open' && (
                    <button
                      type="button"
                      onClick={() => void resolveComment(base, c.id).then(() => refreshProjectData(selectedId))}
                      className="rounded-[4px] border border-field-border bg-surface px-2 py-1"
                    >
                      Resolve
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </section>
  )
}
