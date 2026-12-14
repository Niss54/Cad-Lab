import { useState } from 'react'
import type { TryInfo } from '../types'

const SOURCE: Record<TryInfo['source'], string> = { pose: 'Pose', seat: 'Seat', bridge: 'Bridge', sweep: 'Sweep', qwen: 'Qwen', cut: 'Port cut' }
const VERDICT: Record<TryInfo['outcome'], { word: string; mark: string; tone: string }> = {
  kept: { word: 'kept', mark: '✓', tone: 'text-success' },
  no_gain: { word: 'no gain', mark: '–', tone: 'text-secondary' },
  bad_patch: { word: 'bad', mark: '✕', tone: 'text-error' },
}
const SHOWN = 6
// what each patch action does, in everyday words
const ACTION: Record<string, string> = {
  set_pose: 'Move or turn the device',
  set_range: "Change a parameter's range",
  set_param: 'Set a parameter',
  add_param: 'Add a parameter',
  replace_op: 'Rebuild one shape',
  insert_ops: 'Add shapes',
  remove_op: 'Remove a shape',
}

export interface TriedRound {
  iteration: number
  tries: TryInfo[]
}

// every fix the loop tried on the selected designer's design, newest first
export default function Suggestions({ rounds, passed, hasDesigner }: { rounds: TriedRound[]; passed: boolean; hasDesigner: boolean }) {
  const [all, setAll] = useState(false)
  // the same fix tried again in one iteration (Qwen repeats itself) is one row with a count
  const rows: (TryInfo & { iteration: number; key: string; times: number })[] = []
  for (const r of rounds) {
    r.tries.forEach((t, i) => {
      const last = rows[rows.length - 1]
      const same = last && last.iteration === r.iteration && (['source', 'action', 'summary', 'outcome', 'before', 'after'] as const).every((k) => last[k] === t[k])
      if (same) last.times++
      else rows.push({ ...t, iteration: r.iteration, key: `${r.iteration}-${i}`, times: 1 })
    })
  }
  rows.reverse()
  const shown = all ? rows : rows.slice(0, SHOWN)
  return (
    <section aria-label="Suggestions" className="flex flex-col gap-2">
      <h3 className="text-sm font-semibold text-ink">Suggestions</h3>
      {rows.length === 0 ? (
        <p className="text-[0.8125rem] text-secondary">
          {hasDesigner && passed ? 'No suggestions yet: this design passed on its first try' : 'Waiting for the first check'}
        </p>
      ) : (
        <ul className="flex flex-col gap-2">
          {shown.map((t) => (
            <li key={t.key} className="flex flex-col gap-0.5 border-b border-divider pb-2 text-[0.8125rem]">
              <span className="flex items-center gap-2">
                <span className="rounded-[4px] border border-field-border px-1.5 text-[0.75rem] font-medium text-ink">{SOURCE[t.source]}</span>
                <span className={`font-medium ${VERDICT[t.outcome].tone}`}>
                  {VERDICT[t.outcome].mark} {VERDICT[t.outcome].word}
                </span>
                {t.times > 1 && <span className="num text-secondary">× {t.times}</span>}
                <span className="num ml-auto text-secondary">iteration {t.iteration}</span>
              </span>
              <span className="text-ink">
                {ACTION[t.action] ? `${ACTION[t.action]}: ` : ''}
                {t.summary || t.action}
              </span>
              {(t.before || t.after) && (
                <span className="text-secondary">
                  {t.before || 'not checked'} → {t.after || 'not checked'}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
      {rows.length > SHOWN && (
        <button type="button" className="self-start text-[0.8125rem] font-medium text-blue-text hover:underline" onClick={() => setAll(!all)}>
          {all ? 'Show the newest 6' : `Show all ${rows.length}`}
        </button>
      )}
    </section>
  )
}
