/** Plain-language messages for recording and upload failures. */
import { ApiError, NetworkError } from '../../lib/api'
import type { RecorderErrorKind } from './useRecorder'
import type { VoiceStrings } from './strings'

export interface VoiceErrorInfo {
  message: string
  /** Trying again cannot help (voice off, consent missing, format, limit): hide the button. */
  block: boolean
  /** The recording reached the server but gave no usable text (counts towards the limit). */
  failedAttempt?: boolean
}

export function recorderErrorMessage(kind: RecorderErrorKind, s: VoiceStrings): VoiceErrorInfo {
  switch (kind) {
    case 'insecure_context':
      return { message: s.insecureContext, block: true }
    case 'unsupported':
      return { message: s.unsupported, block: true }
    case 'permission_denied':
      return { message: s.permissionDenied, block: false }
    case 'no_device':
      return { message: s.noDevice, block: false }
    case 'device_busy':
      return { message: s.deviceBusy, block: false }
    default:
      return { message: s.recordFailed, block: false }
  }
}

/** Server error codes from docs/design/v2-features.md section 1. */
export function uploadErrorMessage(
  error: unknown,
  s: VoiceStrings,
  targetKind: 'intake' | 'staff',
): VoiceErrorInfo {
  if (error instanceof NetworkError) return { message: s.network, block: false }
  if (!(error instanceof ApiError)) return { message: s.generic, block: false }
  switch (error.code) {
    case 'voice_consent_required':
      return { message: s.consentRequired, block: true }
    case 'voice_disabled':
      return { message: s.voiceDisabled, block: true }
    case 'voice_not_allowed':
      return { message: s.notAllowed, block: true }
    case 'audio_too_large':
      return { message: s.tooLarge, block: false }
    case 'unsupported_audio':
      return { message: s.unsupportedAudio, block: true }
    case 'no_speech':
    case 'audio_too_short':
      return { message: s.noSpeech, block: false, failedAttempt: true }
    case 'rate_limited':
      return { message: s.rateLimited, block: true }
    case 'stt_failed':
      return { message: s.sttFailed, block: false, failedAttempt: true }
  }
  if (error.status === 401) {
    return { message: targetKind === 'intake' ? s.intakeExpired : s.staffSignedOut, block: true }
  }
  if (error.status === 413) return { message: s.tooLarge, block: false }
  if (error.status === 415) return { message: s.unsupportedAudio, block: true }
  if (error.status === 429) return { message: s.rateLimited, block: true }
  if (error.status === 502 || error.status === 503 || error.status === 504) {
    return { message: s.sttFailed, block: false, failedAttempt: true }
  }
  return { message: s.generic, block: false }
}
