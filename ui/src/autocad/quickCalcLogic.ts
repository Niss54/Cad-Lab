// Safe recursive arithmetic evaluator (no eval / new Function)
export function safeCalc(expr: string): number {
  const cleaned = expr.replace(/×/g, '*').replace(/÷/g, '/').replace(/−/g, '-').replace(/[^0-9.+\-*/() ]/g, '')
  if (!cleaned.trim()) return 0
  let i = 0
  const skipWs = () => {
    while (i < cleaned.length && cleaned[i] === ' ') i++
  }
  const parseExpr = (): number => {
    let val = parseTerm()
    skipWs()
    while (i < cleaned.length && (cleaned[i] === '+' || cleaned[i] === '-')) {
      const op = cleaned[i++]
      const rhs = parseTerm()
      val = op === '+' ? val + rhs : val - rhs
      skipWs()
    }
    return val
  }
  const parseTerm = (): number => {
    let val = parseFactor()
    skipWs()
    while (i < cleaned.length && (cleaned[i] === '*' || cleaned[i] === '/')) {
      const op = cleaned[i++]
      const rhs = parseFactor()
      val = op === '*' ? val * rhs : rhs === 0 ? NaN : val / rhs
      skipWs()
    }
    return val
  }
  const parseFactor = (): number => {
    skipWs()
    if (cleaned[i] === '(') {
      i++
      const v = parseExpr()
      skipWs()
      if (cleaned[i] === ')') i++
      return v
    }
    if (cleaned[i] === '-') {
      i++
      return -parseFactor()
    }
    const start = i
    while (i < cleaned.length && /[0-9.]/.test(cleaned[i])) i++
    const n = Number(cleaned.slice(start, i))
    return Number.isFinite(n) ? n : 0
  }
  const result = parseExpr()
  return Number.isFinite(result) ? Number(result.toFixed(6)) : NaN
}

export function squareRoot(expr: string): number {
  return Number(Math.sqrt(safeCalc(expr)).toFixed(6))
}

export function convertFeet(input: string) {
  const feet = Number(input) || 0
  return { meters: feet * 0.3048, millimeters: feet * 304.8, inches: feet * 12 }
}
