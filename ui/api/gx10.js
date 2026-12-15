// GET /api/gx10 (a Vercel Function): the GX10's GET /status, asked from Vercel's side. The page asks this instead
// of the tunnel itself, so a GX10 that is offline is a plain {"online": false}, never a failed cross-origin request.
export async function GET() {
  const headers = { 'Cache-Control': 'no-store' }
  const base = (process.env.VITE_API_URL || '').replace(/\/$/, '')
  if (!base) return Response.json({ online: false, why: 'VITE_API_URL is not set' }, { headers })
  try {
    const res = await fetch(`${base}/status`, { signal: AbortSignal.timeout(3500), cache: 'no-store' })
    if (!res.ok) return Response.json({ online: false, why: `the tunnel answered ${res.status}` }, { headers })
    const status = await res.json()
    if (!status || typeof status !== 'object' || !('live_run' in status)) {
      return Response.json({ online: false, why: 'the tunnel answered something other than /status' }, { headers })
    }
    return Response.json({ online: true, status }, { headers })
  } catch (err) {
    return Response.json({ online: false, why: err?.name === 'TimeoutError' ? 'no answer in 3.5 s' : 'unreachable' }, { headers })
  }
}
