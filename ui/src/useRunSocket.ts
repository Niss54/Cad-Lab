import { useEffect, useReducer, useState } from 'react'
import { openRunSocket } from './api'
import { applyEvent, emptyRun, type RunState } from './run'
import { EVENT_TYPES, type RunEvent } from './types'

type Action = { kind: 'reset' } | { kind: 'event'; event: RunEvent }

function reducer(state: RunState, action: Action): RunState {
  return action.kind === 'reset' ? emptyRun : applyEvent(state, action.event)
}

export type Link = 'idle' | 'connecting' | 'open' | 'retrying' | 'closed'

// Streams /ws/runs/{id}. On every (re)connect the server first resends the run's
// earlier events, so state is rebuilt from scratch each time.
export function useRunSocket(runId: string | null): { run: RunState; link: Link } {
  const [run, dispatch] = useReducer(reducer, emptyRun)
  const [link, setLink] = useState<Link>('idle')
  // the run the state was built for; for one render after runId changes that is still the run before
  const [owner, setOwner] = useState(runId)

  useEffect(() => {
    dispatch({ kind: 'reset' })
    setOwner(runId)
    if (!runId) {
      setLink('idle')
      return
    }
    let sock: WebSocket | null = null
    let timer: number | undefined
    let stopped = false
    let done = false
    let delay = 500

    const connect = () => {
      setLink(delay === 500 ? 'connecting' : 'retrying')
      sock = openRunSocket(runId)
      sock.onopen = () => {
        delay = 500
        dispatch({ kind: 'reset' })
        setLink('open')
      }
      sock.onmessage = (msg) => {
        let event: RunEvent
        try {
          event = JSON.parse(msg.data)
        } catch {
          console.warn('ignoring a non-JSON message on the run socket')
          return
        }
        if (!EVENT_TYPES.has(event?.type) || event.run_id !== runId) return
        if (event.type === 'run_done') done = true
        dispatch({ kind: 'event', event })
      }
      sock.onclose = () => {
        if (stopped) return
        if (done) {
          setLink('closed')
          return
        }
        // back off with jitter so a restarting server isn't hammered
        setLink('retrying')
        timer = window.setTimeout(connect, delay * (0.5 + Math.random() / 2))
        delay = Math.min(delay * 2, 8000)
      }
    }

    // deferred so React's dev double-mount cancels it before a socket is ever opened
    timer = window.setTimeout(connect, 0)
    return () => {
      stopped = true
      window.clearTimeout(timer)
      if (!sock) return
      sock.onmessage = null
      // closing a socket that is still connecting makes the browser log an error, so wait for open
      if (sock.readyState === WebSocket.CONNECTING) sock.onopen = () => sock?.close()
      else sock.close()
    }
  }, [runId])

  // never hand out one run's state under another run's id
  return { run: owner === runId ? run : emptyRun, link }
}
