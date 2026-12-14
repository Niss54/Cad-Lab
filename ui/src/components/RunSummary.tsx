import type { ReactNode } from 'react'
import type { RunInfo } from '../types'
import type { Tally } from '../useTelemetryHistory'

const secs = (t: number) => `${t.toLocaleString('en-US', { maximumFractionDigits: 1 })} s`

interface Props {
  tally: Tally
  source: RunInfo['source'] | undefined
  gx10: boolean
  // what the run's part is for, e.g. "Fits: ZenScreen"; null until the spec is known
  label: string | null
}

// the run's one-line label shows as soon as the spec is known; the counts once run_done has come.
// A line whose value the events don't carry is left out
export default function RunSummary({ tally, source, gx10, label }: Props) {
  const line = label ? (
    <p className="text-[0.8125rem] leading-5 font-medium [overflow-wrap:anywhere]" title={label}>
      {label}
    </p>
  ) : null
  if (tally.doneT === null) return line
  const rows: [string, ReactNode][] = [
    ['First passing design', tally.firstPassT === null ? 'none passed' : <span className="num">{secs(tally.firstPassT)}</span>],
  ]
  if (tally.winners !== null) {
    rows.push([
      'Winners',
      <>
        <span className="num">{tally.winners}</span> of <span className="num">{tally.designers}</span> designers
      </>,
    ])
  }
  rows.push([
    'Designs tried',
    <span className="num" title={`${tally.templates} written by the designers, ${tally.keptPatches} kept patches`}>
      {tally.templates + tally.keptPatches}
    </span>,
  ])
  if (tally.checks !== null) rows.push(['Checks run', <span className="num">{tally.checks.toLocaleString('en-US')}</span>])
  rows.push(['Total time', <span className="num">{secs(tally.doneT)}</span>])
  if (source === 'live') rows.push(['Source', gx10 ? 'Live on GX10' : 'Live'])
  if (source === 'replay') rows.push(['Source', 'Replay of a recorded run'])

  return (
    <section aria-label="Run summary" className="flex flex-col gap-1">
      <h2 className="pane-title">Run summary</h2>
      {line}
      <dl className="flex flex-col">
        {rows.map(([label, value]) => (
          <div key={label} className="flex items-baseline justify-between gap-3 py-0.5 text-[0.8125rem] leading-5">
            <dt className="text-secondary">{label}</dt>
            <dd className="text-right">{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}
