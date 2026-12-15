import { useEffect, useRef } from 'react'
import { wsUrl } from '../api'
import { EVENT_TYPES, type RunEvent } from '../types'
import { Narrator, SpeechQueue } from './narrate'
import { speaker } from './speaker'

// Reads the run's own event stream while Narrate is on and says the queue's sentences, one every 6 s at most.
export function useNarration(runId: string | null, on: boolean, deviceName: (id: string) => string) {
  const name = useRef(deviceName)
  name.current = deviceName

  useEffect(() => {
    if (!runId || !on) return
    let narrator = new Narrator((id) => name.current(id))
    // kept across reconnects, so a sentence already said isn't said again
    const queue = new SpeechQueue(6000)
    let sock: WebSocket | null = null
    let timer: number | undefined
    let stopped = false
    let done = false
    let delay = 500

    const tick = window.setInterval(() => {
      if (speaker.busy || speaker.muted) return
      const s = queue.next(Date.now())
      if (s) void speaker.say(s.text)
    }, 250)

    const connect = () => {
      sock = new WebSocket(wsUrl(`/ws/runs/${encodeURIComponent(runId)}`))
      sock.onopen = () => {
        delay = 500
        // the server resends the run's earlier events: count designers and passes from scratch
        narrator = new Narrator((id) => name.current(id))
      }
      sock.onmessage = (msg) => {
        let event: RunEvent
        try {
          event = JSON.parse(msg.data)
        } catch {
          return
        }
        if (!EVENT_TYPES.has(event?.type) || event.run_id !== runId) return
        if (event.type === 'run_done') done = true
        queue.add(narrator.push(event))
      }
      sock.onclose = () => {
        if (stopped || done) return
        timer = window.setTimeout(connect, delay * (0.5 + Math.random() / 2))
        delay = Math.min(delay * 2, 8000)
      }
    }

    timer = window.setTimeout(connect, 0)
    return () => {
      stopped = true
      window.clearTimeout(timer)
      window.clearInterval(tick)
      if (!sock) return
      sock.onmessage = null
      if (sock.readyState === WebSocket.CONNECTING) sock.onopen = () => sock?.close()
      else sock.close()
    }
  }, [runId, on])
}
