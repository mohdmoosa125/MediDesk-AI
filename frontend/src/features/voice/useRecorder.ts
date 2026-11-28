/**
 * Microphone recording with MediaRecorder. Audio lives only in memory (chunks → one Blob that
 * is handed to `onComplete`); nothing is written to browser storage. All microphone tracks are
 * stopped when recording stops, on error and on unmount, so the browser's "recording"
 * indicator never stays on.
 */
import { useCallback, useEffect, useRef, useState } from 'react'

export type RecorderStatus = 'idle' | 'requesting' | 'recording' | 'stopping' | 'error'

export type RecorderErrorKind =
  | 'insecure_context'
  | 'unsupported'
  | 'permission_denied'
  | 'no_device'
  | 'device_busy'
  | 'failed'

export interface RecordingResult {
  blob: Blob
  mimeType: string
  durationMs: number
}

/** Preferred formats, best first. The server accepts all three. */
export const PREFERRED_MIME_TYPES = [
  'audio/webm;codecs=opus',
  'audio/ogg;codecs=opus',
  'audio/mp4',
] as const

export type MicrophoneAvailability = 'available' | 'insecure_context' | 'unsupported'

/**
 * Can this page use the microphone at all? Browsers only expose getUserMedia on secure pages
 * (https or localhost) — a QR link opened over plain http on hospital Wi-Fi lands here.
 */
export function microphoneAvailability(): MicrophoneAvailability {
  if (typeof window === 'undefined') return 'unsupported'
  if (window.isSecureContext === false) return 'insecure_context'
  const media = typeof navigator !== 'undefined' ? navigator.mediaDevices : undefined
  if (!media || typeof media.getUserMedia !== 'function') return 'unsupported'
  if (typeof MediaRecorder === 'undefined') return 'unsupported'
  return 'available'
}

/** First supported preferred type, or undefined to let the browser choose. */
export function pickMimeType(): string | undefined {
  if (typeof MediaRecorder === 'undefined' || typeof MediaRecorder.isTypeSupported !== 'function') {
    return undefined
  }
  return PREFERRED_MIME_TYPES.find((type) => {
    try {
      return MediaRecorder.isTypeSupported(type)
    } catch {
      return false
    }
  })
}

/** Map a getUserMedia / MediaRecorder failure to something we can explain to the user. */
export function classifyMediaError(error: unknown): RecorderErrorKind {
  const name = error instanceof Error || error instanceof DOMException ? error.name : ''
  switch (name) {
    case 'NotAllowedError':
    case 'PermissionDeniedError':
    case 'SecurityError':
      return 'permission_denied'
    case 'NotFoundError':
    case 'DevicesNotFoundError':
    case 'OverconstrainedError':
      return 'no_device'
    case 'NotReadableError':
    case 'TrackStartError':
    case 'AbortError':
      return 'device_busy'
    default:
      return 'failed'
  }
}

function stopTracks(stream: MediaStream | null) {
  if (!stream) return
  for (const track of stream.getTracks()) {
    try {
      track.stop()
    } catch {
      // already stopped
    }
  }
}

export interface UseRecorderOptions {
  /** Recording stops by itself after this many seconds. */
  maxSeconds: number
  /** Called once per finished recording (not when cancelled or unmounted). */
  onComplete: (result: RecordingResult) => void
  /** Called when recording could not start or broke off. */
  onError?: (kind: RecorderErrorKind) => void
}

export interface Recorder {
  status: RecorderStatus
  /** Whole seconds recorded so far (0 when not recording). */
  elapsed: number
  errorKind: RecorderErrorKind | null
  start: () => Promise<void>
  stop: () => void
  /** Stop and throw the audio away (no `onComplete`). */
  cancel: () => void
}

export function useRecorder({ maxSeconds, onComplete, onError }: UseRecorderOptions): Recorder {
  const [status, setStatus] = useState<RecorderStatus>('idle')
  const [elapsed, setElapsed] = useState(0)
  const [errorKind, setErrorKind] = useState<RecorderErrorKind | null>(null)

  const onCompleteRef = useRef(onComplete)
  const onErrorRef = useRef(onError)
  useEffect(() => {
    onCompleteRef.current = onComplete
    onErrorRef.current = onError
  })

  const mounted = useRef(true)
  const busy = useRef(false)
  const recorderRef = useRef<MediaRecorder | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const discardRef = useRef(false)
  const startedAt = useRef(0)
  const tickTimer = useRef<number | null>(null)
  const limitTimer = useRef<number | null>(null)

  const clearTimers = useCallback(() => {
    if (tickTimer.current !== null) window.clearInterval(tickTimer.current)
    if (limitTimer.current !== null) window.clearTimeout(limitTimer.current)
    tickTimer.current = null
    limitTimer.current = null
  }, [])

  const release = useCallback(() => {
    clearTimers()
    stopTracks(streamRef.current)
    streamRef.current = null
    recorderRef.current = null
    busy.current = false
  }, [clearTimers])

  const fail = useCallback(
    (kind: RecorderErrorKind) => {
      discardRef.current = true
      const recorder = recorderRef.current
      release()
      if (recorder && recorder.state !== 'inactive') {
        try {
          recorder.stop()
        } catch {
          // ignore
        }
      }
      if (!mounted.current) return
      setErrorKind(kind)
      onErrorRef.current?.(kind)
      setStatus('error')
      setElapsed(0)
    },
    [release],
  )

  const stop = useCallback(() => {
    const recorder = recorderRef.current
    if (!recorder || recorder.state === 'inactive') return
    clearTimers()
    setStatus('stopping')
    try {
      recorder.stop()
    } catch {
      fail('failed')
    }
  }, [clearTimers, fail])

  const cancel = useCallback(() => {
    discardRef.current = true
    const recorder = recorderRef.current
    if (recorder && recorder.state !== 'inactive') {
      try {
        recorder.stop()
      } catch {
        // ignore
      }
    }
    release()
    if (mounted.current) {
      setStatus('idle')
      setElapsed(0)
    }
  }, [release])

  const start = useCallback(async () => {
    if (busy.current) return
    const availability = microphoneAvailability()
    if (availability !== 'available') {
      setErrorKind(availability)
      onErrorRef.current?.(availability)
      setStatus('error')
      return
    }
    busy.current = true
    discardRef.current = false
    setErrorKind(null)
    setElapsed(0)
    setStatus('requesting')

    let stream: MediaStream
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
      })
    } catch (error) {
      busy.current = false
      if (!mounted.current) return
      const kind = classifyMediaError(error)
      setErrorKind(kind)
      onErrorRef.current?.(kind)
      setStatus('error')
      return
    }
    if (!mounted.current || discardRef.current) {
      stopTracks(stream)
      busy.current = false
      return
    }
    streamRef.current = stream

    const mimeType = pickMimeType()
    let recorder: MediaRecorder
    try {
      recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream)
    } catch {
      fail('failed')
      return
    }
    recorderRef.current = recorder
    const chunks: Blob[] = []

    recorder.ondataavailable = (event: BlobEvent) => {
      if (event.data && event.data.size > 0) chunks.push(event.data)
    }
    recorder.onerror = () => fail('failed')
    recorder.onstop = () => {
      const durationMs = Math.max(Date.now() - startedAt.current, 0)
      const discarded = discardRef.current
      release()
      if (!mounted.current || discarded) return
      setStatus('idle')
      setElapsed(0)
      const type = recorder.mimeType || mimeType || chunks[0]?.type || 'audio/webm'
      const blob = new Blob(chunks, { type })
      chunks.length = 0
      onCompleteRef.current({ blob, mimeType: type, durationMs })
    }

    try {
      recorder.start()
    } catch {
      fail('failed')
      return
    }
    startedAt.current = Date.now()
    setStatus('recording')
    tickTimer.current = window.setInterval(() => {
      setElapsed(Math.min(Math.floor((Date.now() - startedAt.current) / 1000), maxSeconds))
    }, 250)
    limitTimer.current = window.setTimeout(() => stop(), maxSeconds * 1000)
  }, [fail, maxSeconds, release, stop])

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      discardRef.current = true
      const recorder = recorderRef.current
      if (recorder && recorder.state !== 'inactive') {
        try {
          recorder.stop()
        } catch {
          // ignore
        }
      }
      clearTimers()
      stopTracks(streamRef.current)
      streamRef.current = null
      recorderRef.current = null
      busy.current = false
    }
  }, [clearTimers])

  return { status, elapsed, errorKind, start, stop, cancel }
}
