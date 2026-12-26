import { useMemo, useState } from 'react'
import { IconLogo } from '../components/icons'
import { parseDesignPrompt } from './floorplanEngine'
import type { LocalUser } from './AuthModal'

interface Props {
  user: LocalUser | null
  onOpenAuth: (mode: 'signin' | 'signup') => void
  onSignOut: () => void
  onSubmitPrompt: (prompt: string) => void
  onEnterStudio: () => void
}

const STARTER_CHIPS = [
  'Design a 3BHK house 15m x 11m with modern kitchen and balcony',
  'Create a 2BHK apartment floor plan 12m x 9m',
  'Build a 1BHK compact studio 9m x 7m',
  'Design a 4BHK villa floor plan 18m x 12m with balcony',
  'Design a desk stand for the ZenScreen MB169CK',
]

export default function StitchLanding({ user, onOpenAuth, onSignOut, onSubmitPrompt, onEnterStudio }: Props) {
  const [prompt, setPrompt] = useState('')
  const preview = useMemo(() => (prompt.trim() ? parseDesignPrompt(prompt) : null), [prompt])

  const submit = (text: string) => {
    const clean = text.trim()
    if (!clean) {
      onEnterStudio()
      return
    }
    onSubmitPrompt(clean)
  }

  return (
    <div
      className="relative flex h-full w-full flex-col overflow-hidden bg-[#191a1f] text-[#f1f3f4]"
      style={{
        backgroundImage:
          'radial-gradient(55% 40% at 50% 0%, rgba(138,180,248,0.09), transparent 70%)',
      }}
    >
      {/* Top Bar */}
      <header className="flex h-16 shrink-0 items-center justify-between px-6 sm:px-10">
        <div className="flex items-center gap-2.5">
          <IconLogo size={24} className="text-[#4f7cff]" />
          <span className="text-base font-semibold tracking-tight">Cad-Lab</span>
          <span className="rounded-full border border-[#2a2a3a] bg-[#14141c] px-2.5 py-0.5 text-[11px] font-medium text-[#8eb0ff]">
            AI CAD Studio
          </span>
        </div>

        <nav className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={onEnterStudio}
            className="rounded-full border border-[#2c2c3d] bg-[#14141e] px-4 py-1.5 text-xs font-medium text-[#e2e8f0] transition hover:border-[#4f7cff] hover:text-white"
          >
            Open Studio →
          </button>
          {user ? (
            <div className="flex items-center gap-2">
              <span className="rounded-full border border-[#2a2a3a] bg-[#161622] px-3 py-1 text-xs text-[#cbd5e1]">{user.name}</span>
              <button
                type="button"
                onClick={onSignOut}
                className="rounded-full px-3 py-1.5 text-xs text-[#9ca3af] hover:text-white"
              >
                Sign Out
              </button>
            </div>
          ) : (
            <>
              <button
                type="button"
                onClick={() => onOpenAuth('signin')}
                className="rounded-full px-3.5 py-1.5 text-xs font-medium text-[#cbd5e1] transition hover:bg-[#161622] hover:text-white"
              >
                Sign In
              </button>
              <button
                type="button"
                onClick={() => onOpenAuth('signup')}
                className="rounded-full bg-[#f1f3f4] px-4 py-1.5 text-xs font-semibold text-[#191a1f] transition hover:bg-white"
              >
                Sign Up
              </button>
            </>
          )}
        </nav>
      </header>

      {/* Center Stitch Hero */}
      <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col items-center justify-center px-6 pb-12 text-center">
        <div className="mb-4 inline-flex items-center gap-2 rounded-full border border-[#293255] bg-[#121626] px-3.5 py-1 text-xs text-[#93b4ff]">
          <span className="h-1.5 w-1.5 rounded-full bg-[#34d399]" />
          Prompt → Calculated Floor Plan / 3D CAD · DXF R2000 · Live Inline Edit
        </div>

        <h1 className="text-4xl font-semibold tracking-tight text-white sm:text-5xl">
          Design CAD by prompt.
          <br />
          <span className="bg-gradient-to-r from-[#60a5fa] via-[#818cf8] to-[#34d399] bg-clip-text text-transparent">
            Edit every element inline.
          </span>
        </h1>
        <p className="mt-4 max-w-xl text-sm text-[#9ca3af] sm:text-base">
          Describe a 1BHK, 2BHK, 3BHK house, or mechanical part. Cad-Lab calculates areas, walls, columns, layers &amp; validation checks — then double-click any element on the canvas to edit it like VS Code.
        </p>

        {/* Prompt Composer */}
        <form
          onSubmit={(e) => {
            e.preventDefault()
            submit(prompt)
          }}
          className="mt-8 w-full rounded-2xl border border-[#2b2b3d] bg-[#12121a]/95 p-3 shadow-2xl transition focus-within:border-[#4f7cff]"
        >
          <textarea
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                submit(prompt)
              }
            }}
            rows={3}
            placeholder="Describe what you want to build… e.g. Design a 3BHK house 15m x 11m with modern kitchen and balcony"
            className="w-full resize-none bg-transparent px-2 py-1 text-left text-sm text-white placeholder-[#6b7280] outline-none sm:text-base"
          />
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-[#222230] pt-2.5">
            <div className="text-left text-xs text-[#9ca3af]">
              {preview ? (
                preview.isMechanical ? (
                  <span>Route → <strong className="text-[#34d399]">3D Mechanical Design Studio</strong></span>
                ) : (
                  <span>
                    Plan → <strong className="text-[#8eb0ff]">{preview.bhk}BHK</strong> · {(preview.widthMm / 1000).toFixed(1)}m × {(preview.depthMm / 1000).toFixed(1)}m ({((preview.widthMm * preview.depthMm) / 1e6).toFixed(1)} m²){preview.hasBalcony ? ' + Balcony' : ''}
                  </span>
                )
              ) : (
                <span>Press Enter to generate, or skip straight into the Studio</span>
              )}
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onEnterStudio}
                className="rounded-full border border-[#404040] bg-[#26272c] px-4 py-2 text-xs font-medium text-[#f1f3f4] transition hover:bg-[#303136]"
              >
                Skip to Studio
              </button>
              <button
                type="submit"
                className="rounded-full bg-[#f1f3f4] px-5 py-2 text-xs font-semibold text-[#191a1f] transition hover:bg-white"
              >
                Generate ↵
              </button>
            </div>
          </div>
        </form>

        {/* Starter Chips */}
        <div className="mt-5 flex flex-wrap justify-center gap-2">
          {STARTER_CHIPS.map((chip) => (
            <button
              key={chip}
              type="button"
              onClick={() => submit(chip)}
              className="rounded-full border border-[#404040] bg-[#202124] px-3.5 py-1.5 text-xs text-[#e8eaed] transition hover:border-[#8ab4f8] hover:text-white"
            >
              {chip}
            </button>
          ))}
        </div>

        {/* Floating Stitch-style Agent Banner */}
        <div className="mt-8 flex items-center gap-3 rounded-2xl border border-[#3a4a5e] bg-[#202124]/90 px-4 py-2.5 text-xs shadow-lg">
          <span className="font-semibold text-[#f1f3f4]">Cad-Lab Agent</span>
          <span className="text-[#9aa0a6]">Generate layered 3BHK floor plans, DXF R2000 &amp; edit any element inline</span>
          <button
            type="button"
            onClick={() => submit('Design a 3BHK house 15m x 11m with modern kitchen and balcony')}
            className="rounded-full bg-[#2c2e33] px-3 py-1 font-medium text-[#f1f3f4] transition hover:bg-[#3a3d45]"
          >
            Try it →
          </button>
        </div>
      </main>
    </div>
  )
}
