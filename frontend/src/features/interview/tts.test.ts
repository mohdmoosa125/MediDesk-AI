import { afterEach, describe, expect, it, vi } from 'vitest'
import { browserTts, ttsLanguage } from './tts'

class FakeUtterance {
  text: string
  lang = ''
  voice: unknown = null
  rate = 1
  constructor(text: string) {
    this.text = text
  }
}

function installSynth(voices: { lang: string; name: string }[]) {
  const listeners = new Set<() => void>()
  const synth = {
    getVoices: vi.fn(() => voices),
    speak: vi.fn(),
    cancel: vi.fn(),
    addEventListener: vi.fn((_: string, listener: () => void) => listeners.add(listener)),
    removeEventListener: vi.fn((_: string, listener: () => void) => listeners.delete(listener)),
  }
  vi.stubGlobal('speechSynthesis', synth)
  vi.stubGlobal('SpeechSynthesisUtterance', FakeUtterance)
  return { synth, listeners }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('ttsLanguage', () => {
  it('speaks Hindi as hi-IN and everything else as en-IN', () => {
    expect(ttsLanguage('hi')).toBe('hi-IN')
    expect(ttsLanguage('hi-IN')).toBe('hi-IN')
    expect(ttsLanguage('en')).toBe('en-IN')
    expect(ttsLanguage(null)).toBe('en-IN')
  })
})

describe('browserTts', () => {
  it('speaks with a voice for the language, cancelling anything still being spoken', () => {
    const { synth } = installSynth([
      { lang: 'en-US', name: 'US' },
      { lang: 'hi-IN', name: 'Hindi' },
    ])
    expect(browserTts.isAvailable('hi-IN')).toBe(true)
    expect(browserTts.speak('आपको दर्द कहाँ है?', 'hi-IN')).toBe(true)
    expect(synth.cancel).toHaveBeenCalled()
    const utterance = synth.speak.mock.calls[0][0] as FakeUtterance
    expect(utterance.text).toBe('आपको दर्द कहाँ है?')
    expect(utterance.lang).toBe('hi-IN')
    expect(utterance.voice).toMatchObject({ name: 'Hindi' })
  })

  it('returns false instead of throwing when the engine fails', () => {
    const { synth } = installSynth([{ lang: 'en-IN', name: 'IN' }])
    synth.speak.mockImplementation(() => {
      throw new Error('engine broken')
    })
    expect(browserTts.speak('x', 'en-IN')).toBe(false)
  })

  it('falls back to the same base language (en-US for en-IN)', () => {
    installSynth([{ lang: 'en-US', name: 'US' }])
    expect(browserTts.isAvailable('en-IN')).toBe(true)
  })

  it('reports no voice for a language without one and does not speak', () => {
    const { synth } = installSynth([{ lang: 'en-US', name: 'US' }])
    expect(browserTts.isAvailable('hi-IN')).toBe(false)
    expect(browserTts.speak('x', 'hi-IN')).toBe(false)
    expect(synth.speak).not.toHaveBeenCalled()
  })

  it('is safe without any speech engine (jsdom, old browsers)', () => {
    expect(browserTts.isAvailable('en-IN')).toBe(false)
    expect(browserTts.speak('x', 'en-IN')).toBe(false)
    expect(() => browserTts.cancel()).not.toThrow()
    const unsubscribe = browserTts.onVoicesChanged?.(() => undefined)
    expect(() => unsubscribe?.()).not.toThrow()
  })

  it('tells listeners when the voices have loaded', () => {
    const { listeners } = installSynth([])
    const listener = vi.fn()
    const unsubscribe = browserTts.onVoicesChanged?.(listener)
    for (const l of listeners) l()
    expect(listener).toHaveBeenCalledTimes(1)
    unsubscribe?.()
    expect(listeners.size).toBe(0)
  })
})
