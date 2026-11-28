import { act, renderHook, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { installFakeMedia, setSecureContext, uninstallFakeMedia } from './testing/fakeMedia'
import { classifyMediaError, microphoneAvailability, pickMimeType, useRecorder } from './useRecorder'

afterEach(() => {
  vi.useRealTimers()
  uninstallFakeMedia()
})

describe('pickMimeType', () => {
  it('prefers webm/opus, then ogg/opus, then mp4', () => {
    installFakeMedia({ supportedTypes: ['audio/mp4', 'audio/ogg;codecs=opus', 'audio/webm;codecs=opus'] })
    expect(pickMimeType()).toBe('audio/webm;codecs=opus')
    installFakeMedia({ supportedTypes: ['audio/mp4', 'audio/ogg;codecs=opus'] })
    expect(pickMimeType()).toBe('audio/ogg;codecs=opus')
    installFakeMedia({ supportedTypes: ['audio/mp4'] })
    expect(pickMimeType()).toBe('audio/mp4')
    installFakeMedia({ supportedTypes: [] })
    expect(pickMimeType()).toBeUndefined()
  })
})

describe('microphoneAvailability and error classification', () => {
  it('reports an insecure page (plain http) before anything else', () => {
    installFakeMedia()
    expect(microphoneAvailability()).toBe('available')
    setSecureContext(false)
    expect(microphoneAvailability()).toBe('insecure_context')
  })

  it('reports unsupported when there is no getUserMedia or MediaRecorder', () => {
    setSecureContext(true)
    expect(microphoneAvailability()).toBe('unsupported')
  })

  it('maps browser errors to plain kinds', () => {
    expect(classifyMediaError(new DOMException('x', 'NotAllowedError'))).toBe('permission_denied')
    expect(classifyMediaError(new DOMException('x', 'NotFoundError'))).toBe('no_device')
    expect(classifyMediaError(new DOMException('x', 'NotReadableError'))).toBe('device_busy')
    expect(classifyMediaError(new Error('boom'))).toBe('failed')
  })
})

describe('useRecorder', () => {
  it('goes idle → requesting → recording → stopping → idle and hands over the audio', async () => {
    const media = installFakeMedia()
    const onComplete = vi.fn()
    const { result } = renderHook(() => useRecorder({ maxSeconds: 60, onComplete }))
    expect(result.current.status).toBe('idle')

    let started!: Promise<void>
    act(() => {
      started = result.current.start()
    })
    expect(result.current.status).toBe('requesting')
    await act(async () => {
      await started
    })
    expect(result.current.status).toBe('recording')
    expect(media.getUserMedia).toHaveBeenCalledWith({
      audio: { echoCancellation: true, noiseSuppression: true },
    })
    expect(media.recorders[0].mimeType).toBe('audio/webm;codecs=opus')

    act(() => result.current.stop())
    expect(result.current.status).toBe('stopping')
    await waitFor(() => expect(result.current.status).toBe('idle'))

    expect(onComplete).toHaveBeenCalledTimes(1)
    const recording = onComplete.mock.calls[0][0]
    expect(recording.blob).toBeInstanceOf(Blob)
    expect(recording.blob.size).toBe(2048)
    expect(recording.mimeType).toBe('audio/webm;codecs=opus')
    // The microphone is released.
    expect(media.tracks[0].stop).toHaveBeenCalled()
  })

  it('counts the seconds and stops by itself at the maximum duration', async () => {
    vi.useFakeTimers()
    const media = installFakeMedia({ asyncStop: false })
    const onComplete = vi.fn()
    const { result } = renderHook(() => useRecorder({ maxSeconds: 5, onComplete }))
    await act(async () => {
      await result.current.start()
    })
    expect(result.current.status).toBe('recording')

    act(() => {
      vi.advanceTimersByTime(2100)
    })
    expect(result.current.elapsed).toBe(2)
    expect(onComplete).not.toHaveBeenCalled()

    act(() => {
      vi.advanceTimersByTime(3000)
    })
    expect(result.current.status).toBe('idle')
    expect(onComplete).toHaveBeenCalledTimes(1)
    expect(onComplete.mock.calls[0][0].durationMs).toBeGreaterThanOrEqual(5000)
    expect(media.tracks[0].stop).toHaveBeenCalled()
  })

  it('reports a denied permission', async () => {
    installFakeMedia({ getUserMediaError: 'NotAllowedError' })
    const onError = vi.fn()
    const { result } = renderHook(() => useRecorder({ maxSeconds: 60, onComplete: vi.fn(), onError }))
    await act(async () => {
      await result.current.start()
    })
    expect(result.current.status).toBe('error')
    expect(result.current.errorKind).toBe('permission_denied')
    expect(onError).toHaveBeenCalledWith('permission_denied')
  })

  it('reports a missing microphone', async () => {
    installFakeMedia({ getUserMediaError: 'NotFoundError' })
    const { result } = renderHook(() => useRecorder({ maxSeconds: 60, onComplete: vi.fn() }))
    await act(async () => {
      await result.current.start()
    })
    expect(result.current.errorKind).toBe('no_device')
  })

  it('never asks for the microphone on an insecure page', async () => {
    const media = installFakeMedia()
    setSecureContext(false)
    const { result } = renderHook(() => useRecorder({ maxSeconds: 60, onComplete: vi.fn() }))
    await act(async () => {
      await result.current.start()
    })
    expect(result.current.errorKind).toBe('insecure_context')
    expect(media.getUserMedia).not.toHaveBeenCalled()
  })

  it('cancel throws the audio away', async () => {
    const media = installFakeMedia({ asyncStop: false })
    const onComplete = vi.fn()
    const { result } = renderHook(() => useRecorder({ maxSeconds: 60, onComplete }))
    await act(async () => {
      await result.current.start()
    })
    act(() => result.current.cancel())
    expect(result.current.status).toBe('idle')
    expect(onComplete).not.toHaveBeenCalled()
    expect(media.tracks[0].stop).toHaveBeenCalled()
  })

  it('stops the microphone and discards the audio on unmount', async () => {
    const media = installFakeMedia({ asyncStop: false })
    const onComplete = vi.fn()
    const { result, unmount } = renderHook(() => useRecorder({ maxSeconds: 60, onComplete }))
    await act(async () => {
      await result.current.start()
    })
    unmount()
    expect(media.tracks[0].stop).toHaveBeenCalled()
    expect(media.recorders[0].state).toBe('inactive')
    expect(onComplete).not.toHaveBeenCalled()
  })
})
