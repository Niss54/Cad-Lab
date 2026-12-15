import type { ReactNode } from 'react'

// A small Markdown renderer for RESULTS.md: headings, paragraphs, tables, lists, `code`, **bold**, *italic*.
// It builds React elements (no innerHTML), so nothing in the file can inject markup.

type Block =
  | { kind: 'heading'; level: number; text: string }
  | { kind: 'paragraph'; text: string }
  | { kind: 'list'; ordered: boolean; items: string[] }
  | { kind: 'table'; head: string[]; rows: string[][] }

const cells = (line: string) =>
  line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map((c) => c.trim())

const isTableRule = (line: string | undefined) => line !== undefined && /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$/.test(line)
const LIST = /^\s*([-*]|\d+\.)\s+/

function parse(text: string): Block[] {
  const lines = text.replace(/\r\n?/g, '\n').split('\n')
  const blocks: Block[] = []
  let i = 0
  while (i < lines.length) {
    const line = lines[i]
    const heading = line.match(/^(#{1,6})\s+(.*)$/)
    if (!line.trim()) {
      i++
    } else if (heading) {
      blocks.push({ kind: 'heading', level: heading[1].length, text: heading[2] })
      i++
    } else if (line.trim().startsWith('|') && isTableRule(lines[i + 1])) {
      const head = cells(line)
      const rows: string[][] = []
      i += 2
      while (i < lines.length && lines[i].trim().startsWith('|')) rows.push(cells(lines[i++]))
      blocks.push({ kind: 'table', head, rows })
    } else if (LIST.test(line)) {
      const ordered = /^\s*\d+\./.test(line)
      const items: string[] = []
      while (i < lines.length && LIST.test(lines[i])) items.push(lines[i++].replace(LIST, ''))
      blocks.push({ kind: 'list', ordered, items })
    } else {
      // a paragraph runs until a blank line or another kind of block
      const text: string[] = []
      while (i < lines.length && lines[i].trim() && !/^#{1,6}\s/.test(lines[i]) && !LIST.test(lines[i]) && !lines[i].trim().startsWith('|')) {
        text.push(lines[i++].trim())
      }
      blocks.push({ kind: 'paragraph', text: text.join(' ') })
    }
  }
  return blocks
}

function inline(text: string): ReactNode[] {
  return text.split(/(`[^`]+`|\*\*[^*]+\*\*|\*[^*\s][^*]*\*)/g).map((part, i) => {
    if (part.startsWith('`') && part.endsWith('`') && part.length > 1)
      return (
        <code key={i} className="rounded bg-panel px-1 font-mono text-[0.9em]">
          {part.slice(1, -1)}
        </code>
      )
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) return <strong key={i}>{part.slice(2, -2)}</strong>
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2) return <em key={i}>{part.slice(1, -1)}</em>
    return part
  })
}

const HEADING = ['text-2xl', 'text-xl', 'text-lg', 'text-base', 'text-base', 'text-base']

export default function Markdown({ text }: { text: string }) {
  return (
    <div className="flex flex-col gap-3 text-base leading-relaxed text-ink">
      {parse(text).map((b, i) => {
        if (b.kind === 'heading') {
          const Tag = `h${b.level}` as 'h1'
          return (
            <Tag key={i} className={`${HEADING[b.level - 1]} mt-2 font-semibold text-ink`}>
              {inline(b.text)}
            </Tag>
          )
        }
        if (b.kind === 'paragraph') return <p key={i}>{inline(b.text)}</p>
        if (b.kind === 'list') {
          const Tag = b.ordered ? 'ol' : 'ul'
          return (
            <Tag key={i} className={`${b.ordered ? 'list-decimal' : 'list-disc'} flex flex-col gap-1 pl-6`}>
              {b.items.map((item, j) => (
                <li key={j}>{inline(item)}</li>
              ))}
            </Tag>
          )
        }
        return (
          <div key={i} className="overflow-x-auto rounded-[4px] border border-divider">
            <table className="w-full border-collapse text-sm">
              <thead className="bg-panel">
                <tr>
                  {b.head.map((h, j) => (
                    <th key={j} className="border-b border-divider px-3 py-2 text-left font-semibold text-secondary">
                      {inline(h)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {b.rows.map((row, j) => (
                  <tr key={j} className="border-b border-divider last:border-b-0">
                    {row.map((c, k) => (
                      <td key={k} className="px-3 py-1.5 tabular-nums text-ink">
                        {inline(c)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      })}
    </div>
  )
}
