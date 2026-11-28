/**
 * Tap-to-talk voice input (never continuous listening): tap to record, tap to stop or let it
 * stop by itself at the clip limit (30 s default, countdown in the last 5 s). After 3
 * recordings without usable text the microphone is no longer offered for this target.
 * The recording is turned into text by
 * the server, and the text is handed to `onTranscript` for the speaker to check and edit.
 * Voice is only an input method — the caller saves what the person confirms.
 *
 * Privacy: the audio exists only in memory until it is uploaded; the transcript only in React
 * state. Nothing is written to localStorage/sessionStorage/IndexedDB and no object URLs are
 * created (there is deliberately no playback — a kiosk in a waiting hall must not replay a
 * patient's voice).
 *
 * Used by patient intake (target kind 'intake') and by the clinician review screen
 * (target kind 'staff').
 */
import { useContext, useEffect, useRef, useState } from 'react'
import { Bi } from '../intake/Bilingual'
import { SecondaryLanguageContext } from '../intake/bilingualText'
import { formatSeconds, voiceStringsFor, type VoiceStrings } from './strings'
import { microphoneAvailability, useRecorder, type RecordingResult } from './useRecorder'
import { voiceApi } from './voiceApi'
import { recorderErrorMessage, uploadErrorMessage, type VoiceErrorInfo } from './voiceErrors'

export type VoiceTarget =
  | { kind: 'intake'; token: string; questionId: string; language: string }
  | { kind: 'staff'; encounterId: string; purpose: 'clinician_note'; language: string }

export interface VoiceInputProps {
  target: VoiceTarget
  /** Tap-to-talk clip limit: recording stops by itself after this many seconds (default 30). */
  maxSeconds?: number
  disabled?: boolean
  /** UI language for this component's own labels (default 'en'). */
  lang?: 'en' | 'hi'
  onTranscript: (t: { transcriptId: string; text: string }) => void
  onError?: (message: string) => void
  /**
   * Optional (addition to the agreed contract): true while the microphone is starting,
   * recording, or the recording is being turned into text. Lets the caller block navigation
   * and keep a kiosk idle timer alive while the person is speaking.
   */
  onBusyChange?: (busy: boolean) => void
}

export const DEFAULT_MAX_SECONDS = 30
/** A visible countdown starts this many seconds before the automatic stop (25 s of 30). */
export const COUNTDOWN_SECONDS = 5
/** After this many recordings that gave no usable text, the microphone is no longer offered. */
export const MAX_FAILED_ATTEMPTS = 3

type UploadPhase = 'idle' | 'uploading' | 'done'

function MicIcon() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      className="h-[1.3em] w-[1.3em] shrink-0"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M5 11a7 7 0 0 0 14 0" />
      <path d="M12 18v3" />
    </svg>
  )
}

function StopIcon() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      className="h-[1.1em] w-[1.1em] shrink-0"
      fill="currentColor"
    >
      <rect x="6" y="6" width="12" height="12" rx="2" />
    </svg>
  )
}

export function VoiceInput({
  target,
  maxSeconds = DEFAULT_MAX_SECONDS,
  disabled = false,
  lang = 'en',
  onTranscript,
  onError,
  onBusyChange,
}: VoiceInputProps) {
  const s = voiceStringsFor(lang)
  // Story 9: on bilingual patient screens every label also shows in the second language
  // (context set by the intake flow; none on staff screens).
  const contextLang2 = useContext(SecondaryLanguageContext)
  const lang2 = contextLang2 && contextLang2 !== lang ? contextLang2 : null
  const s2 = lang2 ? voiceStringsFor(lang2) : null
  /** Text in the label language, with the second language underneath when there is one. */
  const both = (pick: (strings: VoiceStrings) => string, center = false) => (
    <Bi other={s2 ? pick(s2) : null} otherLang={lang2} center={center}>
      {pick(s)}
    </Bi>
  )
  const limit = Math.max(1, Math.floor(maxSeconds))
  const [availability] = useState(microphoneAvailability)
  const [phase, setPhase] = useState<UploadPhase>('idle')
  /** Last error, kept as a builder so it can be shown in both languages. */
  const [message, setMessage] = useState<((strings: VoiceStrings) => string) | null>(null)
  const [blocked, setBlocked] = useState(false)
  const [hasTranscript, setHasTranscript] = useState(false)
  const failedAttempts = useRef(0)

  const targetRef = useRef(target)
  const callbacks = useRef({ onTranscript, onError, onBusyChange })
  useEffect(() => {
    targetRef.current = target
    callbacks.current = { onTranscript, onError, onBusyChange }
  })
  const lastTranscriptId = useRef<string | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const mounted = useRef(true)

  /** `build` gives the error in a given language (shown in both on bilingual screens). */
  function report(build: (strings: VoiceStrings) => VoiceErrorInfo) {
    let info = build(s)
    let text = (strings: VoiceStrings) => build(strings).message
    if (info.failedAttempt) {
      failedAttempts.current += 1
      if (failedAttempts.current >= MAX_FAILED_ATTEMPTS) {
        const kind = targetRef.current.kind
        text = (strings) => (kind === 'intake' ? strings.tooManyAttempts : strings.tooManyAttemptsStaff)
        info = { message: text(s), block: true }
      }
    }
    setMessage(() => text)
    if (info.block) setBlocked(true)
    callbacks.current.onError?.(info.message)
  }

  function discard(transcriptId: string) {
    const current = targetRef.current
    const request =
      current.kind === 'intake'
        ? voiceApi.intakeDiscard(current.token, transcriptId)
        : voiceApi.staffDiscard(transcriptId)
    // Best effort: an unused transcript is never attached to an answer anyway.
    void request.catch(() => undefined)
  }

  async function upload(recording: RecordingResult) {
    if (recording.blob.size === 0) {
      report((strings) => ({ message: strings.recordFailed, block: false }))
      return
    }
    const current = targetRef.current
    const controller = new AbortController()
    abortRef.current = controller
    setPhase('uploading')
    setMessage(null)
    try {
      const result =
        current.kind === 'intake'
          ? await voiceApi.intakeUpload(
              current.token,
              current.questionId,
              current.language,
              recording.blob,
              controller.signal,
            )
          : await voiceApi.staffUpload(
              current.encounterId,
              current.purpose,
              current.language,
              recording.blob,
              controller.signal,
            )
      if (controller.signal.aborted || !mounted.current) return
      const previous = lastTranscriptId.current
      lastTranscriptId.current = result.transcript_id
      if (previous && previous !== result.transcript_id) discard(previous)
      setHasTranscript(true)
      setPhase('done')
      callbacks.current.onTranscript({ transcriptId: result.transcript_id, text: result.text })
    } catch (error) {
      if (controller.signal.aborted || !mounted.current) return
      setPhase('idle')
      report((strings) => uploadErrorMessage(error, strings, current.kind))
    } finally {
      if (abortRef.current === controller) abortRef.current = null
    }
  }

  const recorder = useRecorder({
    maxSeconds: limit,
    onComplete: (recording) => void upload(recording),
    onError: (kind) => report((strings) => recorderErrorMessage(kind, strings)),
  })

  const busy =
    recorder.status === 'requesting' ||
    recorder.status === 'recording' ||
    recorder.status === 'stopping' ||
    phase === 'uploading'

  const busyRef = useRef(false)
  useEffect(() => {
    if (busyRef.current === busy) return
    busyRef.current = busy
    callbacks.current.onBusyChange?.(busy)
  }, [busy])

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      abortRef.current?.abort()
      if (busyRef.current) callbacks.current.onBusyChange?.(false)
    }
  }, [])

  function toggle() {
    if (recorder.status === 'recording') {
      recorder.stop()
      return
    }
    if (busy || disabled || blocked) return
    setMessage(null)
    setPhase('idle')
    void recorder.start()
  }

  if (availability !== 'available') {
    return (
      <div lang={lang}>
        <p className="rounded-lg border border-info-fg/30 bg-info-bg px-4 py-2 text-[0.85em] text-info-fg">
          {both((strings) => recorderErrorMessage(availability, strings).message)}
        </p>
      </div>
    )
  }

  const recording = recorder.status === 'recording'
  const statusPick = (strings: VoiceStrings) =>
    recorder.status === 'requesting'
      ? strings.requesting
      : recording
        ? strings.recordingStarted
        : recorder.status === 'stopping'
          ? strings.stopping
          : phase === 'uploading'
            ? strings.uploading
            : phase === 'done'
              ? strings.transcriptReady
              : ''
  const statusText = statusPick(s)

  const buttonPick = (strings: VoiceStrings) =>
    recording ? strings.tapToStop : hasTranscript ? strings.recordAgain : strings.tapToSpeak
  const buttonTone = recording
    ? 'bg-danger-fg text-white hover:bg-danger-fg/90'
    : 'bg-brand-600 text-white hover:bg-brand-700 disabled:bg-brand-600/50'

  return (
    <div lang={lang} className="space-y-2">
      {!blocked && (
        <button
          type="button"
          onClick={toggle}
          disabled={!recording && (busy || disabled)}
          aria-busy={(busy && !recording) || undefined}
          className={`inline-flex min-h-16 w-full items-center justify-center gap-3 rounded-xl px-6 py-3 text-[1.05em] font-semibold disabled:cursor-not-allowed sm:w-auto ${buttonTone}`}
        >
          {recording ? (
            <>
              <span
                aria-hidden="true"
                className="h-3 w-3 shrink-0 animate-pulse rounded-full bg-white motion-reduce:animate-none"
              />
              <StopIcon />
            </>
          ) : (
            <MicIcon />
          )}
          {both(buttonPick, true)}
        </button>
      )}

      {recording && (
        <p className="flex flex-wrap items-center gap-x-3 text-[0.85em] font-semibold text-danger-fg">
          <span aria-hidden="true" className="tabular-nums">
            {s.timer(formatSeconds(recorder.elapsed), formatSeconds(limit))}
          </span>
          {limit - recorder.elapsed <= COUNTDOWN_SECONDS ? (
            <span className="rounded-md bg-danger-bg px-2 py-0.5 tabular-nums">
              {both((strings) => strings.countdown(Math.max(limit - recorder.elapsed, 0)))}
            </span>
          ) : (
            <span className="font-normal text-ink-muted">
              {both((strings) => strings.autoStop(limit))}
            </span>
          )}
        </p>
      )}

      <div role="status" aria-live="polite" className="text-[0.85em] font-medium text-ink">
        {statusText && (
          <p className={phase === 'done' && !recording ? 'sr-only' : undefined}>
            {phase === 'uploading' && (
              <span
                aria-hidden="true"
                className="mr-2 inline-block h-3 w-3 animate-pulse rounded-full bg-brand-600 motion-reduce:animate-none"
              />
            )}
            {both(statusPick)}
          </p>
        )}
      </div>

      {message && (
        <p
          role="alert"
          className="rounded-lg border-2 border-danger-fg/40 bg-danger-bg px-4 py-2 text-[0.85em] font-medium text-danger-fg"
        >
          {both(message)}
        </p>
      )}
    </div>
  )
}
