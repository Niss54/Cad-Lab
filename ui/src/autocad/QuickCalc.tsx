import { useState } from 'react'
import { convertFeet, safeCalc, squareRoot } from './quickCalcLogic'

interface Props {
  onSendToCommand?: (value: string) => void
}

export default function QuickCalc({ onSendToCommand }: Props) {
  const [expr, setExpr] = useState('250.75')
  const [memory, setMemory] = useState(0)
  const [mode, setMode] = useState<'Standard' | 'Unit'>('Standard')
  const [ftVal, setFtVal] = useState('30')

  const press = (key: string) => {
    if (key === 'C') {
      setExpr('0')
      return
    }
    if (key === '⌫') {
      setExpr((e) => (e.length <= 1 ? '0' : e.slice(0, -1)))
      return
    }
    if (key === '=' || key === '√') {
      const res = key === '=' ? safeCalc(expr) : squareRoot(expr)
      setExpr(Number.isNaN(res) ? 'Error' : String(res))
      return
    }
    if (key === 'MC') return setMemory(0)
    if (key === 'MR') return setExpr(String(memory))
    if (key === 'MS') return setMemory(safeCalc(expr) || 0)
    if (key === 'M+') return setMemory((m) => Number((m + (safeCalc(expr) || 0)).toFixed(4)))
    if (key === 'M-') return setMemory((m) => Number((m - (safeCalc(expr) || 0)).toFixed(4)))
    setExpr((e) => (e === '0' || e === 'Error' ? key : e + key))
  }

  const currentVal = safeCalc(expr)
  const { meters, millimeters, inches } = convertFeet(ftVal)

  return (
    <div className="flex h-full flex-col gap-1 p-1.5 text-[10px]">
      <div className="flex items-center justify-between gap-1">
        <select
          value={mode}
          onChange={(e) => setMode(e.target.value as 'Standard' | 'Unit')}
          className="rounded border border-[#2f394e] bg-[#0c1017] px-1.5 py-0.5 text-[10px] text-white"
        >
          <option value="Standard">Standard</option>
          <option value="Unit">ft ↔ m / mm</option>
        </select>
        {onSendToCommand && (
          <button
            type="button"
            title="Send value to Command Line"
            onClick={() => onSendToCommand(String(Number.isNaN(currentVal) ? 0 : currentVal))}
            className="rounded border border-[#334155] bg-[#162033] px-1.5 py-0.5 text-[9px] text-[#93c5fd] hover:border-[#3b82f6]"
          >
            → Cmd
          </button>
        )}
      </div>

      {mode === 'Unit' ? (
        <div className="flex flex-1 flex-col justify-center gap-1.5 rounded border border-[#273144] bg-[#0c1017] p-2">
          <label className="flex items-center justify-between gap-2 text-[#cbd5e1]">
            Feet (ft)
            <input
              type="number"
              value={ftVal}
              onChange={(e) => setFtVal(e.target.value)}
              className="w-20 rounded border border-[#334155] bg-[#151a24] px-1.5 py-0.5 text-right text-white"
            />
          </label>
          <div className="flex justify-between text-[#93c5fd]">
            <span>Meters</span>
            <span className="num">{meters.toFixed(3)} m</span>
          </div>
          <div className="flex justify-between text-[#86efac]">
            <span>Millimeters</span>
            <span className="num">{millimeters.toFixed(1)} mm</span>
          </div>
          <div className="flex justify-between text-[#fde047]">
            <span>Inches</span>
            <span className="num">{inches.toFixed(1)} in</span>
          </div>
        </div>
      ) : (
        <>
          <div className="num truncate rounded border border-[#2c3548] bg-[#0a0e14] px-2 py-1 text-right font-mono text-sm font-semibold text-white">
            = {expr}
          </div>
          <div className="grid grid-cols-6 gap-0.5 text-[8.5px]">
            {['MC', 'MR', 'M+', 'M-', 'MS', 'C'].map((k) => (
              <button
                key={k}
                type="button"
                onClick={() => press(k)}
                className="rounded bg-[#1a2232] py-0.5 text-[#cbd5e1] hover:bg-[#243047]"
              >
                {k}
              </button>
            ))}
          </div>
          <div className="grid flex-1 grid-cols-4 gap-0.5 text-[10px] font-medium">
            {['7', '8', '9', '÷', '4', '5', '6', '×', '1', '2', '3', '−', '0', '.', '√', '+', '=', '⌫'].map((k) => (
              <button
                key={k}
                type="button"
                onClick={() => press(k)}
                className={`rounded transition ${
                  k === '='
                    ? 'col-span-3 bg-[#2563eb] text-white hover:bg-[#1d4ed8]'
                    : ['÷', '×', '−', '+', '√'].includes(k)
                      ? 'bg-[#1f293d] text-[#93c5fd] hover:bg-[#2a3852]'
                      : 'bg-[#121824] text-white hover:bg-[#1d2638]'
                }`}
              >
                {k}
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  )
}
