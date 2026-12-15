import { useCallback, useEffect, useState } from 'react'
import { apiUrl } from '../backend'
import Markdown from './Markdown'
import { DEFAULT_API_BASE, getResults, type Results } from './resultsApi'

// the Caliper Results tab: only what's in the GX10's eval/results/, read fresh from GET /results

interface Props {
  apiBase?: string
}

const localTime = (iso: string) => new Date(iso).toLocaleString()

export default function ResultsTab({ apiBase = DEFAULT_API_BASE }: Props) {
  const [results, setResults] = useState<Results | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const base = apiBase.replace(/\/$/, '')

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      setResults(await getResults(base))
    } catch (err) {
      setError(`Couldn't read the results from ${base}: ${(err as Error).message}`)
    } finally {
      setLoading(false)
    }
  }, [base])

  useEffect(() => {
    load()
  }, [load])

  const refresh = (
    <button
      type="button"
      onClick={load}
      disabled={loading}
      className="rounded-[4px] border border-field-border bg-surface px-3 py-1.5 text-sm font-medium text-ink hover:bg-panel disabled:opacity-50"
    >
      {loading ? 'Refreshing…' : 'Refresh'}
    </button>
  )

  if (error || !results || results.empty) {
    return (
      <section aria-label="Caliper results" className="flex flex-col items-center gap-3 bg-panel p-8 text-center text-ink">
        <p className={`text-base ${error ? 'text-error' : 'text-secondary'}`}>
          {error ?? (results ? 'No results yet. Experiments are running on the GX10.' : 'Reading the results…')}
        </p>
        {(error || results) && refresh}
      </section>
    )
  }

  // the newest file is when the results last changed
  const updated = results.files.reduce((a, f) => (f.modified > a ? f.modified : a), results.results_md?.modified ?? '')
  return (
    <section aria-label="Caliper results" className="flex flex-col gap-5 bg-panel p-4 text-ink">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-secondary">
          {results.commit ? (
            <>
              at commit <span className="font-mono">{results.commit}</span>,{' '}
            </>
          ) : null}
          updated {updated ? localTime(updated) : 'unknown'}
        </p>
        {refresh}
      </div>

      {results.figures.length > 0 && (
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
          {results.figures.map((f) => (
            <figure key={f.name} className="overflow-hidden rounded-[4px] border border-divider bg-surface">
              <img src={apiUrl(f.url, base)} alt={f.name} className="w-full" />
              <figcaption className="border-t border-divider px-3 py-2 text-sm text-secondary">
                <span className="font-mono">{f.name}</span>, {localTime(f.modified)}
              </figcaption>
            </figure>
          ))}
        </div>
      )}

      {results.results_md ? (
        <article className="rounded-[4px] border border-divider bg-surface p-5">
          <Markdown text={results.results_md.text} />
        </article>
      ) : (
        <p className="text-sm text-secondary">No RESULTS.md in {results.dir} yet.</p>
      )}
    </section>
  )
}
