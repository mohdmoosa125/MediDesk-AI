/** Test-only fake text-to-speech: records what would have been spoken. */
import type { TextToSpeech } from '../tts'

export interface FakeTts extends TextToSpeech {
  spoken: { text: string; lang: string }[]
  cancels: number
  available: boolean
  /** Simulate voices loading late: change availability and fire `voiceschanged`. */
  setAvailable: (available: boolean) => void
}

export function createFakeTts({ available = true }: { available?: boolean } = {}): FakeTts {
  const listeners = new Set<() => void>()
  const fake: FakeTts = {
    spoken: [],
    cancels: 0,
    available,
    speak(text, lang) {
      if (!fake.available) return false
      fake.spoken.push({ text, lang })
      return true
    },
    cancel() {
      fake.cancels += 1
    },
    isAvailable() {
      return fake.available
    },
    onVoicesChanged(listener) {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    setAvailable(value) {
      fake.available = value
      for (const listener of [...listeners]) listener()
    },
  }
  return fake
}
