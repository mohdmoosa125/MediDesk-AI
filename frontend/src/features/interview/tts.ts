/**
 * Spoken questions for the kiosk interview (text-to-speech), behind a small interface so a
 * server-side engine can replace the browser one later and tests can use a fake
 * (`testing/fakeTts.ts`).
 *
 * Only question text from the hospital or the interviewer is ever passed to `speak` — never the
 * patient's own answer. Nothing is stored; the browser speaks and forgets.
 */
import { createContext, useContext, useEffect, useState } from 'react'

export interface TextToSpeech {
  /** Speak `text` in `lang` (BCP 47, e.g. 'hi-IN'). Cancels anything still being spoken.
   *  Returns false when it could not speak (no engine or no voice for the language). */
  speak: (text: string, lang: string) => boolean
  /** Stop speaking now. Safe to call at any time. */
  cancel: () => void
  /** A voice for this language is available. */
  isAvailable: (lang: string) => boolean
  /** Voices often load after the page; subscribe to hear about it. Returns an unsubscribe. */
  onVoicesChanged?: (listener: () => void) => () => void
}

/** Spoken language for an intake language code: Hindi → hi-IN, anything else → en-IN. */
export function ttsLanguage(language: string | null | undefined): 'hi-IN' | 'en-IN' {
  return language?.toLowerCase().startsWith('hi') ? 'hi-IN' : 'en-IN'
}

function synth(): SpeechSynthesis | null {
  if (typeof window === 'undefined') return null
  const engine = (window as { speechSynthesis?: SpeechSynthesis }).speechSynthesis
  return engine && typeof engine.speak === 'function' ? engine : null
}

/** Best voice for `lang`: exact match (hi-IN), then the same base language (hi). */
function pickVoice(engine: SpeechSynthesis, lang: string): SpeechSynthesisVoice | null {
  const voices = engine.getVoices?.() ?? []
  const wanted = lang.toLowerCase().replace('_', '-')
  const base = wanted.split('-')[0]
  const norm = (voice: SpeechSynthesisVoice) => (voice.lang || '').toLowerCase().replace('_', '-')
  return (
    voices.find((voice) => norm(voice) === wanted) ??
    voices.find((voice) => norm(voice).split('-')[0] === base) ??
    null
  )
}

/** Browser `speechSynthesis` implementation. */
export const browserTts: TextToSpeech = {
  speak(text, lang) {
    const engine = synth()
    if (!engine || typeof SpeechSynthesisUtterance === 'undefined') return false
    const voice = pickVoice(engine, lang)
    if (!voice) return false
    try {
      engine.cancel()
      const utterance = new SpeechSynthesisUtterance(text)
      utterance.lang = lang
      utterance.voice = voice
      utterance.rate = 0.9
      engine.speak(utterance)
      return true
    } catch {
      // A broken engine must never break the interview: carry on silently.
      return false
    }
  },
  cancel() {
    try {
      synth()?.cancel()
    } catch {
      // Nothing to stop.
    }
  },
  isAvailable(lang) {
    const engine = synth()
    return !!engine && pickVoice(engine, lang) !== null
  },
  onVoicesChanged(listener) {
    const engine = synth()
    if (!engine || typeof engine.addEventListener !== 'function') return () => undefined
    engine.addEventListener('voiceschanged', listener)
    return () => engine.removeEventListener('voiceschanged', listener)
  },
}

export const TtsContext = createContext<TextToSpeech>(browserTts)

export function useTts(): TextToSpeech {
  return useContext(TtsContext)
}

/** Whether a voice is available for `lang`, updated when the browser finishes loading voices. */
export function useTtsAvailable(tts: TextToSpeech, lang: string): boolean {
  const [, setVersion] = useState(0)
  useEffect(() => tts.onVoicesChanged?.(() => setVersion((v) => v + 1)), [tts])
  return tts.isAvailable(lang)
}
