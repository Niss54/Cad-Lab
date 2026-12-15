// GET /results: whatever is in the GX10's eval/results/ folder (api/results.py), nothing made up

import { API_URL, apiUrl } from '../backend'

// the same rule as src/api.ts: VITE_API_URL wins; a built UI served by the API itself talks to its own origin
export const DEFAULT_API_BASE: string = API_URL

export interface ResultFile {
  name: string
  url: string
  // ISO time, UTC
  modified: string
}

export interface ResultTable {
  rows: Record<string, string>[]
  url: string
  modified: string
}

export type Results =
  | { empty: true }
  | {
      empty: false
      dir: string
      // the commit eval/summarize.py stamped into RESULTS.md
      commit: string | null
      results_md: { text: string; url: string; modified: string } | null
      figures: ResultFile[]
      summary: Record<string, string>[] | null
      tables: Record<string, ResultTable>
      files: { name: string; size: number; modified: string }[]
    }

export async function getResults(base: string): Promise<Results> {
  const res = await fetch(apiUrl('/results', base))
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
  return res.json() as Promise<Results>
}
