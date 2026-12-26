import { useState } from 'react'

export interface LocalUser {
  name: string
  email: string
}

interface Props {
  mode: 'signin' | 'signup'
  onClose: () => void
  onAuth: (user: LocalUser) => void
}

export default function AuthModal({ mode, onClose, onAuth }: Props) {
  const [tab, setTab] = useState<'signin' | 'signup'>(mode)
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [err, setErr] = useState<string | null>(null)

  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!email.includes('@')) {
      setErr('Please enter a valid email address.')
      return
    }
    if (password.length < 4) {
      setErr('Password must be at least 4 characters.')
      return
    }
    const user: LocalUser = {
      name: tab === 'signup' && name.trim() ? name.trim() : email.split('@')[0],
      email: email.trim(),
    }
    try {
      window.localStorage.setItem('cadlab_user', JSON.stringify(user))
    } catch {
      // session still lives in memory
    }
    onAuth(user)
    onClose()
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={tab === 'signin' ? 'Sign In' : 'Sign Up'}
      className="fixed inset-0 z-50 grid place-items-center bg-black/70 p-4 backdrop-blur-sm"
      onClick={(e) => e.target === e.currentTarget && onClose()}
    >
      <div className="w-full max-w-md rounded-3xl border border-[#404040] bg-[#202124] p-6 text-[#f1f3f4] shadow-2xl">
        <div className="mb-5 flex items-center justify-between">
          <div>
            <h2 className="text-lg font-semibold">{tab === 'signin' ? 'Sign in to Cad-Lab' : 'Create your Cad-Lab account'}</h2>
            <p className="text-xs text-[#9ca3af]">Local workspace session (no external data leaves your browser).</p>
          </div>
          <button type="button" onClick={onClose} className="rounded-lg px-2 py-1 text-sm text-[#9ca3af] hover:bg-[#1e1e2b] hover:text-white">
            ✕
          </button>
        </div>

        <div className="mb-4 grid grid-cols-2 rounded-lg border border-[#252534] bg-[#0c0c12] p-1 text-xs font-medium">
          <button
            type="button"
            onClick={() => { setTab('signin'); setErr(null) }}
            className={`rounded-md py-1.5 transition ${tab === 'signin' ? 'bg-[#222233] text-white' : 'text-[#9ca3af]'}`}
          >
            Sign In
          </button>
          <button
            type="button"
            onClick={() => { setTab('signup'); setErr(null) }}
            className={`rounded-md py-1.5 transition ${tab === 'signup' ? 'bg-[#222233] text-white' : 'text-[#9ca3af]'}`}
          >
            Sign Up
          </button>
        </div>

        <form onSubmit={submit} className="flex flex-col gap-3">
          {tab === 'signup' && (
            <label className="flex flex-col gap-1 text-xs text-[#cbd5e1]">
              Full Name
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. niss"
                className="rounded-lg border border-[#2c2c3d] bg-[#0c0c12] px-3 py-2 text-sm text-white outline-none focus:border-[#4f7cff]"
              />
            </label>
          )}
          <label className="flex flex-col gap-1 text-xs text-[#cbd5e1]">
            Email
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@studio.com"
              className="rounded-lg border border-[#2c2c3d] bg-[#0c0c12] px-3 py-2 text-sm text-white outline-none focus:border-[#4f7cff]"
            />
          </label>
          <label className="flex flex-col gap-1 text-xs text-[#cbd5e1]">
            Password
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              className="rounded-lg border border-[#2c2c3d] bg-[#0c0c12] px-3 py-2 text-sm text-white outline-none focus:border-[#4f7cff]"
            />
          </label>
          {err && <p className="text-xs text-[#f87171]">{err}</p>}
          <button
            type="submit"
            className="mt-2 rounded-full bg-[#f1f3f4] py-2.5 text-sm font-semibold text-[#191a1f] transition hover:bg-white"
          >
            {tab === 'signin' ? 'Sign In' : 'Create Account'}
          </button>
        </form>
      </div>
    </div>
  )
}
