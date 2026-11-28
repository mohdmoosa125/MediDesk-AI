/**
 * Speech-to-text uploads (docs/design/v2-features.md section 1). The audio is sent as a raw
 * binary body; metadata (question id, purpose, language) travels in the path/query. No patient
 * text is ever put in a URL. Intake calls carry the intake token from React state and are
 * `quietUnauthorized` so a patient's 401 never signs staff out.
 */
import { api } from '../../lib/api'

export interface VoiceTranscriptResponse {
  transcript_id: string
  text: string
  duration_ms: number | null
  status: 'completed'
}

export interface DiscardResponse {
  status: 'discarded'
}

export type StaffVoicePurpose = 'clinician_note'

function intakeOptions(token: string, signal?: AbortSignal) {
  return { quietUnauthorized: true, headers: { 'X-Intake-Token': token }, signal }
}

export const voiceApi = {
  intakeUpload: (
    token: string,
    questionId: string,
    language: string,
    audio: Blob,
    signal?: AbortSignal,
  ) =>
    api.upload<VoiceTranscriptResponse>(
      `/intake/voice/${encodeURIComponent(questionId)}?language=${encodeURIComponent(language)}`,
      audio,
      intakeOptions(token, signal),
    ),
  intakeDiscard: (token: string, transcriptId: string) =>
    api.post<DiscardResponse>(
      `/intake/voice-transcripts/${encodeURIComponent(transcriptId)}/discard`,
      {},
      intakeOptions(token),
    ),
  staffUpload: (
    encounterId: string,
    purpose: StaffVoicePurpose,
    language: string,
    audio: Blob,
    signal?: AbortSignal,
  ) =>
    api.upload<VoiceTranscriptResponse>(
      `/encounters/${encodeURIComponent(encounterId)}/voice?purpose=${encodeURIComponent(
        purpose,
      )}&language=${encodeURIComponent(language)}`,
      audio,
      { signal },
    ),
  staffDiscard: (transcriptId: string) =>
    api.post<DiscardResponse>(`/voice-transcripts/${encodeURIComponent(transcriptId)}/discard`),
}
