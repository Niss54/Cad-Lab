// One voice for the whole page: narration and read-aloud take turns through it, and Mute silences both.
import { speak } from './voiceApi'

type Listener = () => void

class Speaker {
  muted = false
  // the sentence playing now, for the status bar
  current: string | null = null
  error: string | null = null
  listeners = new Set<Listener>()
  audio: HTMLAudioElement | null = null
  // bumped by stop(), so a sentence still being fetched doesn't start playing afterwards
  generation = 0
  // a sentence is being fetched or played: narration waits its turn
  busy = false

  subscribe(fn: Listener): () => void {
    this.listeners.add(fn)
    return () => this.listeners.delete(fn)
  }

  emit() {
    for (const fn of this.listeners) fn()
  }

  setMuted(muted: boolean) {
    this.muted = muted
    if (muted) this.stop()
    this.emit()
  }

  stop() {
    this.generation++
    this.audio?.pause()
    this.audio = null
    this.current = null
    this.emit()
  }

  // says one sentence and resolves when it has finished (or was stopped, muted or failed)
  async say(text: string): Promise<void> {
    if (this.muted) return
    const gen = this.generation
    let url: string | null = null
    this.busy = true
    try {
      const blob = await speak(text)
      if (gen !== this.generation || this.muted) return
      url = URL.createObjectURL(blob)
      const audio = new Audio(url)
      this.audio = audio
      this.current = text
      this.error = null
      this.emit()
      // the log the live check reads back: every sentence Caliper actually said
      console.info(`[caliper voice] said: ${text}`)
      await new Promise<void>((resolve, reject) => {
        audio.onended = () => resolve()
        audio.onpause = () => resolve()
        audio.onerror = () => reject(new Error('the browser could not play the audio'))
        audio.play().catch(reject)
      })
    } catch (err) {
      const e = err as Error
      // browsers block sound until the page has been clicked once
      this.error = e.name === 'NotAllowedError' ? 'Click anywhere on the page once to allow sound.' : e.message
      console.warn(`[caliper voice] ${this.error}`)
    } finally {
      if (url) URL.revokeObjectURL(url)
      if (gen === this.generation) {
        this.audio = null
        this.current = null
      }
      this.busy = false
      this.emit()
    }
  }

  // several sentences in order (a review read aloud); stop() or Mute cuts it short
  async sayAll(texts: string[]): Promise<void> {
    const gen = this.generation
    for (const text of texts) {
      if (gen !== this.generation || this.muted) return
      await this.say(text)
    }
  }
}

export const speaker = new Speaker()
