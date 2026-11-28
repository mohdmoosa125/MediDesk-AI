import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { installFakeMedia, setSecureContext, uninstallFakeMedia } from './testing/fakeMedia'
import { VoiceInput, type VoiceTarget } from './VoiceInput'

interface Call {
  method: string
  url: string
  headers: Record<string, string>
  body: unknown
}

type Reply = { status: number; body: unknown }

/** Minimal fetch fake: replies are consumed in order for uploads; discards always succeed. */
function mockFetch(uploadReplies: Reply[]) {
  const calls: Call[] = []
  const spy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = String(input)
    calls.push({
      method: init?.method ?? 'GET',
      url,
      headers: (init?.headers ?? {}) as Record<string, string>,
      body: init?.body,
    })
    const reply: Reply = url.includes('/discard')
      ? { status: 200, body: { status: 'discarded' } }
      : (uploadReplies.shift() ?? { status: 500, body: {} })
    return new Response(JSON.stringify(reply.body), {
      status: reply.status,
      headers: { 'Content-Type': 'application/json' },
    })
  })
  return { calls, spy }
}

const ok = (id: string, text: string): Reply => ({
  status: 200,
  body: { transcript_id: id, text, duration_ms: 2500, status: 'completed' },
})
const fail = (status: number, code: string): Reply => ({
  status,
  body: { error: { code, message: 'server message', request_id: 'req-1' } },
})

const intakeTarget: VoiceTarget = {
  kind: 'intake',
  token: 'tok-secret-1',
  questionId: 'q_concern',
  language: 'en',
}

async function recordOnce(user: ReturnType<typeof userEvent.setup>, startLabel = /Tap to speak/) {
  await user.click(screen.getByRole('button', { name: startLabel }))
  await user.click(await screen.findByRole('button', { name: /Tap to stop/ }))
}

beforeEach(() => {
  installFakeMedia()
})

afterEach(() => {
  uninstallFakeMedia()
})

describe('VoiceInput', () => {
  it('records, uploads and hands the transcript over (intake target)', async () => {
    const { calls } = mockFetch([ok('vt-1', 'Pain in my knee')])
    const onTranscript = vi.fn()
    const user = userEvent.setup()
    render(<VoiceInput target={intakeTarget} onTranscript={onTranscript} />)

    await user.click(screen.getByRole('button', { name: /Tap to speak/ }))
    expect(await screen.findByRole('button', { name: /Tap to stop/ })).toBeInTheDocument()
    expect(screen.getByText('0:00 of 0:30')).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('Recording. Speak now.')

    await user.click(screen.getByRole('button', { name: /Tap to stop/ }))
    await waitFor(() =>
      expect(onTranscript).toHaveBeenCalledWith({ transcriptId: 'vt-1', text: 'Pain in my knee' }),
    )

    expect(calls).toHaveLength(1)
    expect(calls[0].method).toBe('POST')
    expect(calls[0].url).toBe('/api/v1/intake/voice/q_concern?language=en')
    expect(calls[0].headers['X-Intake-Token']).toBe('tok-secret-1')
    expect(calls[0].headers['Content-Type']).toBe('audio/webm;codecs=opus')
    expect(calls[0].body).toBeInstanceOf(Blob)
    expect(await screen.findByRole('button', { name: /Say again/ })).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('Your words were added as text')
  })

  it('shows "Turning your voice into text…" while the upload runs', async () => {
    let release!: (response: Response) => void
    vi.spyOn(globalThis, 'fetch').mockImplementation(
      () => new Promise<Response>((resolve) => (release = resolve)),
    )
    const onBusyChange = vi.fn()
    const user = userEvent.setup()
    render(<VoiceInput target={intakeTarget} onTranscript={vi.fn()} onBusyChange={onBusyChange} />)
    await recordOnce(user)
    expect(await screen.findByText('Turning your voice into text…')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Tap to speak/ })).toBeDisabled()
    expect(onBusyChange).toHaveBeenLastCalledWith(true)

    release(
      new Response(JSON.stringify(ok('vt-1', 'Cough').body), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    await waitFor(() => expect(onBusyChange).toHaveBeenLastCalledWith(false))
  })

  it('"Say again" discards the previous transcript once the new one arrives', async () => {
    const { calls } = mockFetch([ok('vt-1', 'First try'), ok('vt-2', 'Second try')])
    const onTranscript = vi.fn()
    const user = userEvent.setup()
    render(<VoiceInput target={intakeTarget} onTranscript={onTranscript} />)

    await recordOnce(user)
    await screen.findByRole('button', { name: /Say again/ })
    await recordOnce(user, /Say again/)
    await waitFor(() => expect(onTranscript).toHaveBeenCalledTimes(2))
    expect(onTranscript).toHaveBeenLastCalledWith({ transcriptId: 'vt-2', text: 'Second try' })
    await waitFor(() =>
      expect(calls.map((c) => c.url)).toContain('/api/v1/intake/voice-transcripts/vt-1/discard'),
    )
    const discard = calls.find((c) => c.url.endsWith('/vt-1/discard'))
    expect(discard?.headers['X-Intake-Token']).toBe('tok-secret-1')
  })

  it.each([
    [fail(409, 'voice_consent_required'), 'Voice answers need agreement first. Please type instead.', true],
    [fail(413, 'audio_too_large'), 'The recording is too long. Please record a shorter answer, or type instead.', false],
    [fail(415, 'unsupported_audio'), 'This device records sound in a format we cannot use. Please type instead.', true],
    [fail(422, 'no_speech'), 'We could not hear any words. Please try again, speaking close to the device, or type instead.', false],
    [fail(422, 'audio_too_short'), 'We could not hear any words. Please try again, speaking close to the device, or type instead.', false],
    [fail(502, 'stt_failed'), 'We could not turn the recording into text. Please try again or type your answer.', false],
    [fail(429, 'rate_limited'), 'Too many recordings. Please type instead.', true],
  ])('explains upload error %#, in plain language', async (reply, message, blocks) => {
    mockFetch([reply])
    const onError = vi.fn()
    const onTranscript = vi.fn()
    const user = userEvent.setup()
    render(<VoiceInput target={intakeTarget} onTranscript={onTranscript} onError={onError} />)
    await recordOnce(user)

    expect(await screen.findByRole('alert')).toHaveTextContent(message)
    expect(onError).toHaveBeenCalledWith(message)
    expect(onTranscript).not.toHaveBeenCalled()
    // The server's own message text is never shown as-is.
    expect(screen.queryByText('server message')).not.toBeInTheDocument()
    if (blocks) {
      expect(screen.queryByRole('button', { name: /Tap to speak/ })).not.toBeInTheDocument()
    } else {
      expect(screen.getByRole('button', { name: /Tap to speak/ })).toBeEnabled()
    }
  })

  it('tells the person to type instead when the page is not secure (plain http)', () => {
    setSecureContext(false)
    render(<VoiceInput target={intakeTarget} onTranscript={vi.fn()} />)
    expect(
      screen.getByText('The microphone cannot be used on this connection. Please type instead.'),
    ).toBeInTheDocument()
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })

  it('explains a blocked microphone permission', async () => {
    uninstallFakeMedia()
    installFakeMedia({ getUserMediaError: 'NotAllowedError' })
    const onError = vi.fn()
    const user = userEvent.setup()
    render(<VoiceInput target={intakeTarget} onTranscript={vi.fn()} onError={onError} />)
    await user.click(screen.getByRole('button', { name: /Tap to speak/ }))
    expect(await screen.findByRole('alert')).toHaveTextContent('The microphone is blocked.')
    expect(onError).toHaveBeenCalled()
    // Trying again stays possible (the person may change the setting).
    expect(screen.getByRole('button', { name: /Tap to speak/ })).toBeEnabled()
  })

  it('does not upload an empty recording', async () => {
    uninstallFakeMedia()
    installFakeMedia({ blobSize: 0 })
    const fetchSpy = vi.spyOn(globalThis, 'fetch')
    const user = userEvent.setup()
    render(<VoiceInput target={intakeTarget} onTranscript={vi.fn()} />)
    await recordOnce(user)
    expect(await screen.findByRole('alert')).toHaveTextContent('The recording did not work.')
    expect(fetchSpy).not.toHaveBeenCalled()
  })

  it('uses the staff endpoint for clinician dictation (no intake token)', async () => {
    const { calls } = mockFetch([ok('vt-9', 'Note one'), ok('vt-10', 'Note two')])
    const onTranscript = vi.fn()
    const user = userEvent.setup()
    render(
      <VoiceInput
        target={{ kind: 'staff', encounterId: 'enc-1', purpose: 'clinician_note', language: 'en' }}
        onTranscript={onTranscript}
      />,
    )
    await recordOnce(user)
    await waitFor(() => expect(onTranscript).toHaveBeenCalledWith({ transcriptId: 'vt-9', text: 'Note one' }))
    expect(calls[0].url).toBe('/api/v1/encounters/enc-1/voice?purpose=clinician_note&language=en')
    expect(calls[0].headers['X-Intake-Token']).toBeUndefined()

    await recordOnce(user, /Say again/)
    await waitFor(() =>
      expect(calls.map((c) => c.url)).toContain('/api/v1/voice-transcripts/vt-9/discard'),
    )
  })

  it('shows its labels in Hindi', async () => {
    mockFetch([fail(422, 'no_speech')])
    const user = userEvent.setup()
    render(
      <VoiceInput
        target={{ ...intakeTarget, language: 'hi' }}
        lang="hi"
        maxSeconds={30}
        onTranscript={vi.fn()}
      />,
    )
    await user.click(screen.getByRole('button', { name: /बोलने के लिए दबाएँ/ }))
    expect(await screen.findByRole('button', { name: /रोकने के लिए दबाएँ/ })).toBeInTheDocument()
    expect(screen.getByText('0:00 / 0:30')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /रोकने के लिए दबाएँ/ }))
    expect(await screen.findByRole('alert')).toHaveTextContent('हमें कोई शब्द सुनाई नहीं दिया')
  })

  it('writes nothing to browser storage', async () => {
    const setItem = vi.spyOn(Storage.prototype, 'setItem')
    mockFetch([ok('vt-1', 'Private words')])
    const user = userEvent.setup()
    const onTranscript = vi.fn()
    render(<VoiceInput target={intakeTarget} onTranscript={onTranscript} />)
    await recordOnce(user)
    await waitFor(() => expect(onTranscript).toHaveBeenCalled())
    expect(setItem).not.toHaveBeenCalled()
    expect(window.localStorage.length).toBe(0)
    expect(window.sessionStorage.length).toBe(0)
  })

  it('stops offering the microphone after 3 recordings without usable text', async () => {
    mockFetch([fail(422, 'no_speech'), fail(502, 'stt_failed'), fail(422, 'audio_too_short')])
    const onError = vi.fn()
    const user = userEvent.setup()
    render(<VoiceInput target={intakeTarget} onTranscript={vi.fn()} onError={onError} />)

    await recordOnce(user)
    expect(await screen.findByRole('alert')).toHaveTextContent('We could not hear any words.')
    await recordOnce(user)
    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent('We could not turn the recording into text.'),
    )
    await recordOnce(user)
    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent(
        'Please type your answer or press “Ask staff for help”.',
      ),
    )
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
    expect(onError).toHaveBeenCalledTimes(3)
  })

  it('is tap-to-talk with a 30-second default: countdown from 25 s, then stops by itself', async () => {
    vi.useFakeTimers()
    try {
      const { calls } = mockFetch([ok('vt-1', 'Words')])
      const onTranscript = vi.fn()
      render(<VoiceInput target={intakeTarget} onTranscript={onTranscript} />)
      fireEvent.click(screen.getByRole('button', { name: /Tap to speak/ }))
      await act(async () => {})
      expect(screen.getByRole('button', { name: /Tap to stop/ })).toBeInTheDocument()
      expect(screen.getByText('Recording stops by itself after 30 seconds.')).toBeInTheDocument()

      act(() => {
        vi.advanceTimersByTime(25_100)
      })
      expect(screen.getByText('Stopping in 5…')).toBeInTheDocument()
      act(() => {
        vi.advanceTimersByTime(2_000)
      })
      expect(screen.getByText('Stopping in 3…')).toBeInTheDocument()

      await act(async () => {
        vi.advanceTimersByTime(3_100)
      })
      expect(screen.queryByRole('button', { name: /Tap to stop/ })).not.toBeInTheDocument()
      expect(calls).toHaveLength(1)
    } finally {
      vi.useRealTimers()
    }
  })
})
