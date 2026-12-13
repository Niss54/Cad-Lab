import type { Val } from './types'

// Same rules as grammar/exprs.py: numbers, + - * / ( ), unary minus, $params,
// @dev.x/@dev.y/@dev.z, @clear and min()/max(). Anything else throws.

type Tok = { kind: 'num'; v: number } | { kind: 'ref'; v: string } | { kind: 'op'; v: string } | { kind: 'fn'; v: string }

const TOKEN = /\s*(?:(\d+\.?\d*(?:e[+-]?\d+)?|\.\d+(?:e[+-]?\d+)?)|(\$[a-z_]+|@dev\.[xyz]|@clear)|(min|max)\s*(?=\()|([-+*/(),]))/iy

function tokenize(src: string): Tok[] {
  const out: Tok[] = []
  TOKEN.lastIndex = 0
  while (TOKEN.lastIndex < src.length) {
    if (/^\s*$/.test(src.slice(TOKEN.lastIndex))) break
    const m = TOKEN.exec(src)
    if (!m) throw new Error(`can't read ${JSON.stringify(src.slice(TOKEN.lastIndex))} in ${JSON.stringify(src)}`)
    if (m[1] !== undefined) out.push({ kind: 'num', v: parseFloat(m[1]) })
    else if (m[2] !== undefined) out.push({ kind: 'ref', v: m[2] })
    else if (m[3] !== undefined) out.push({ kind: 'fn', v: m[3] })
    else out.push({ kind: 'op', v: m[4] })
  }
  return out
}

export interface ExprEnv {
  params: Record<string, number>
  dev: number[]
  clear: number
}

export function evalVal(val: Val, env: ExprEnv): number {
  if (typeof val === 'number') return val
  const toks = tokenize(val)
  let i = 0
  const peek = () => toks[i]
  const take = (op?: string) => {
    const t = toks[i++]
    if (!t || (op && !(t.kind === 'op' && t.v === op))) throw new Error(`expected ${op ?? 'more'} in ${JSON.stringify(val)}`)
    return t
  }

  const ref = (name: string): number => {
    if (name === '@clear') return env.clear
    if (name.startsWith('@dev.')) return env.dev['xyz'.indexOf(name[5])]
    const p = env.params[name.slice(1)]
    if (p === undefined) throw new Error(`unknown param ${name} in ${JSON.stringify(val)}`)
    return p
  }

  const atom = (): number => {
    const t = take()
    if (t.kind === 'num') return t.v
    if (t.kind === 'ref') return ref(t.v)
    if (t.kind === 'op' && t.v === '-') return -atom()
    if (t.kind === 'op' && t.v === '(') {
      const v = sum()
      take(')')
      return v
    }
    if (t.kind === 'fn') {
      take('(')
      const args = [sum()]
      while (peek()?.kind === 'op' && peek().v === ',') {
        take(',')
        args.push(sum())
      }
      take(')')
      return t.v === 'min' ? Math.min(...args) : Math.max(...args)
    }
    throw new Error(`unexpected ${JSON.stringify(t.v)} in ${JSON.stringify(val)}`)
  }

  const product = (): number => {
    let v = atom()
    while (peek()?.kind === 'op' && (peek().v === '*' || peek().v === '/')) {
      const op = take().v
      const r = atom()
      if (op === '/' && r === 0) throw new Error(`division by zero in ${JSON.stringify(val)}`)
      v = op === '*' ? v * r : v / r
    }
    return v
  }

  const sum = (): number => {
    let v = product()
    while (peek()?.kind === 'op' && (peek().v === '+' || peek().v === '-')) {
      v = take().v === '+' ? v + product() : v - product()
    }
    return v
  }

  const result = sum()
  if (i !== toks.length) throw new Error(`unexpected ${JSON.stringify(toks[i].v)} in ${JSON.stringify(val)}`)
  if (!Number.isFinite(result)) throw new Error(`${JSON.stringify(val)} is not a finite number`)
  return result
}
