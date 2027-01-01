import { CanvasTexture, RepeatWrapping, SRGBColorSpace } from 'three'

export type TextureKind = 'brick' | 'tile' | 'tile_bath' | 'wood' | 'marble' | 'concrete' | 'gravel' | 'grass' | 'plaster'

const textureCache = new Map<TextureKind, CanvasTexture>()

function createCanvas(size = 256): [HTMLCanvasElement, CanvasRenderingContext2D] | null {
  if (typeof document === 'undefined') return null
  const canvas = document.createElement('canvas')
  canvas.width = size
  canvas.height = size
  const ctx = canvas.getContext('2d')
  if (!ctx) return null
  return [canvas, ctx]
}

function finalizeTexture(canvas: HTMLCanvasElement, rx: number, ry: number): CanvasTexture {
  const tex = new CanvasTexture(canvas)
  tex.wrapS = RepeatWrapping
  tex.wrapT = RepeatWrapping
  tex.repeat.set(rx, ry)
  tex.colorSpace = SRGBColorSpace
  tex.anisotropy = 4
  tex.needsUpdate = true
  return tex
}

// Deterministic pseudo-random so textures look identical across renders without flickering
function seeded(n: number): number {
  const s = Math.sin(n * 12.9898 + 78.233) * 43758.5453
  return s - Math.floor(s)
}

export function getProceduralTexture(kind: TextureKind): CanvasTexture | null {
  const hit = textureCache.get(kind)
  if (hit) return hit

  const pair = createCanvas(256)
  if (!pair) return null
  const [canvas, ctx] = pair
  const S = 256

  if (kind === 'brick') {
    ctx.fillStyle = '#c8bfb5' // mortar
    ctx.fillRect(0, 0, S, S)
    const rows = 8
    const cols = 4
    const rh = S / rows
    const cw = S / cols
    const mortar = 4
    for (let r = 0; r < rows; r++) {
      const offset = r % 2 === 0 ? 0 : cw / 2
      for (let c = -1; c <= cols; c++) {
        const shade = seeded(r * 31 + c * 17)
        const red = Math.round(162 + shade * 32)
        const grn = Math.round(74 + shade * 20)
        const blu = Math.round(60 + shade * 16)
        ctx.fillStyle = `rgb(${red},${grn},${blu})`
        ctx.fillRect(c * cw + offset + mortar / 2, r * rh + mortar / 2, cw - mortar, rh - mortar)
        ctx.fillStyle = 'rgba(0,0,0,0.08)'
        ctx.fillRect(c * cw + offset + mortar / 2, r * rh + rh - mortar * 1.5, cw - mortar, mortar)
      }
    }
    const t = finalizeTexture(canvas, 4, 1.6)
    textureCache.set(kind, t)
    return t
  }

  if (kind === 'plaster') {
    ctx.fillStyle = '#e2e0da'
    ctx.fillRect(0, 0, S, S)
    for (let i = 0; i < 900; i++) {
      const x = seeded(i * 3) * S
      const y = seeded(i * 5 + 1) * S
      const v = Math.round(205 + seeded(i * 7 + 2) * 35)
      ctx.fillStyle = `rgba(${v},${v - 2},${v - 5},0.16)`
      ctx.fillRect(x, y, 4, 4)
    }
    const t = finalizeTexture(canvas, 2, 2)
    textureCache.set(kind, t)
    return t
  }

  if (kind === 'tile' || kind === 'tile_bath') {
    ctx.fillStyle = kind === 'tile_bath' ? '#95adc0' : '#aeb7c4'
    ctx.fillRect(0, 0, S, S)
    const n = 4
    const step = S / n
    for (let r = 0; r < n; r++) {
      for (let c = 0; c < n; c++) {
        const v = seeded(r * 13 + c * 29)
        ctx.fillStyle =
          kind === 'tile_bath'
            ? `rgb(${Math.round(182 + v * 16)},${Math.round(206 + v * 14)},${Math.round(222 + v * 12)})`
            : `rgb(${Math.round(218 + v * 14)},${Math.round(222 + v * 12)},${Math.round(226 + v * 10)})`
        ctx.fillRect(c * step + 2, r * step + 2, step - 4, step - 4)
      }
    }
    const t = finalizeTexture(canvas, 3, 3)
    textureCache.set(kind, t)
    return t
  }

  if (kind === 'wood') {
    ctx.fillStyle = '#6c472c'
    ctx.fillRect(0, 0, S, S)
    const planks = 6
    const ph = S / planks
    for (let p = 0; p < planks; p++) {
      const s = seeded(p * 19)
      const r = Math.round(156 + s * 32)
      const g = Math.round(108 + s * 22)
      const b = Math.round(68 + s * 16)
      ctx.fillStyle = `rgb(${r},${g},${b})`
      ctx.fillRect(0, p * ph + 1, S, ph - 2)
      for (let l = 0; l < 6; l++) {
        ctx.strokeStyle = `rgba(74,42,20,${0.08 + seeded(p * 11 + l) * 0.14})`
        ctx.lineWidth = 1
        ctx.beginPath()
        const ly = p * ph + 4 + l * (ph / 6.5)
        ctx.moveTo(0, ly)
        ctx.bezierCurveTo(S * 0.3, ly + 2 * seeded(l + p), S * 0.7, ly - 2 * seeded(l * 2 + p), S, ly)
        ctx.stroke()
      }
    }
    const t = finalizeTexture(canvas, 2, 2)
    textureCache.set(kind, t)
    return t
  }

  if (kind === 'marble') {
    ctx.fillStyle = '#ebe7df'
    ctx.fillRect(0, 0, S, S)
    for (let i = 0; i < 14; i++) {
      ctx.strokeStyle = `rgba(148,145,138,${0.12 + seeded(i * 7) * 0.16})`
      ctx.lineWidth = 0.8 + seeded(i * 5) * 1.8
      ctx.beginPath()
      const sx = seeded(i * 11) * S
      const sy = seeded(i * 13) * S
      ctx.moveTo(sx, sy)
      ctx.bezierCurveTo(
        sx + 60,
        sy + (seeded(i * 17) - 0.5) * 80,
        sx + 130,
        sy + (seeded(i * 19) - 0.5) * 120,
        sx + 200,
        sy + (seeded(i * 23) - 0.5) * 90,
      )
      ctx.stroke()
    }
    ctx.strokeStyle = 'rgba(130,126,118,0.2)'
    ctx.lineWidth = 2
    ctx.strokeRect(1, 1, S - 2, S - 2)
    const t = finalizeTexture(canvas, 2, 2)
    textureCache.set(kind, t)
    return t
  }

  if (kind === 'gravel' || kind === 'concrete') {
    ctx.fillStyle = kind === 'gravel' ? '#707882' : '#9aa3af'
    ctx.fillRect(0, 0, S, S)
    const count = kind === 'gravel' ? 900 : 450
    for (let i = 0; i < count; i++) {
      const x = seeded(i * 3.1) * S
      const y = seeded(i * 5.7) * S
      const sz = kind === 'gravel' ? 2 + seeded(i * 9.3) * 4 : 2 + seeded(i * 4.1) * 3
      const v = Math.round((kind === 'gravel' ? 88 : 138) + seeded(i * 7.9) * 58)
      ctx.fillStyle = `rgba(${v},${v + 2},${v + 5},0.55)`
      ctx.fillRect(x, y, sz, sz)
    }
    const t = finalizeTexture(canvas, 2.5, 2.5)
    textureCache.set(kind, t)
    return t
  }

  // grass
  ctx.fillStyle = '#3b733e'
  ctx.fillRect(0, 0, S, S)
  for (let i = 0; i < 1200; i++) {
    const x = seeded(i * 2.3) * S
    const y = seeded(i * 4.7) * S
    const v = seeded(i * 8.1)
    ctx.fillStyle = v > 0.5 ? 'rgba(92,158,76,0.45)' : 'rgba(34,78,38,0.4)'
    ctx.fillRect(x, y, 2, 5)
  }
  const t = finalizeTexture(canvas, 4, 4)
  textureCache.set(kind, t)
  return t
}
