/**
 * Patient-intake API calls. The intake token is passed in from React state on every call;
 * it is never written to localStorage/sessionStorage. A 401 here must not sign staff out,
 * so every call is `quietUnauthorized`.
 */
import { api, ApiError, API_PREFIX } from '../../lib/api'
import type {
  AnswerState,
  AnswerValue,
  Channel,
  IntakeSessionView,
  InterviewAnswerResponse,
  InterviewNext,
  Respondent,
  SaveAnswerResponse,
  StartResponse,
} from './types'

const quiet = { quietUnauthorized: true }

function withToken(token: string) {
  return { quietUnauthorized: true, headers: { 'X-Intake-Token': token } }
}

export const intakeApi = {
  start: (code: string, birthYear: number, channel: Exclude<Channel, 'staff_assisted'>) =>
    api.post<StartResponse>(
      '/intake/start',
      { code: code.trim().toUpperCase(), birth_year: birthYear, channel },
      quiet,
    ),
  staffStart: (encounterId: string, respondent: Respondent) =>
    api.post<StartResponse>('/intake/staff-start', { encounter_id: encounterId, respondent }),
  session: (token: string) => api.get<IntakeSessionView>('/intake/session', withToken(token)),
  language: (token: string, language: string) =>
    api.post<IntakeSessionView>('/intake/language', { language }, withToken(token)),
  consent: (token: string, decision: 'accepted' | 'declined', language: string) =>
    api.post<IntakeSessionView | { status: 'declined' }>(
      '/intake/consent',
      { decision, language },
      withToken(token),
    ),
  saveAnswer: (
    token: string,
    questionId: string,
    answerState: AnswerState,
    value: AnswerValue | null,
    /** Set when the confirmed text started as a voice transcript (saved as input_mode "voice"). */
    voiceTranscriptId?: string | null,
  ) =>
    api.put<SaveAnswerResponse>(
      `/intake/answers/${encodeURIComponent(questionId)}`,
      voiceTranscriptId
        ? { answer_state: answerState, value, voice_transcript_id: voiceTranscriptId }
        : { answer_state: answerState, value },
      withToken(token),
    ),
  voiceConsent: (token: string, decision: 'accepted' | 'declined') =>
    api.post<IntakeSessionView>('/intake/voice-consent', { decision }, withToken(token)),
  help: (token: string) => api.post<{ status: string }>('/intake/help', {}, withToken(token)),
  confirm: (token: string, questionIds: string[]) =>
    api.post<IntakeSessionView>('/intake/confirm', { question_ids: questionIds }, withToken(token)),
  submit: (token: string, readBackConfirmed = false) =>
    api.post<{ status: string; sheet_token?: string }>(
      '/intake/submit',
      { read_back_confirmed: readBackConfirmed },
      withToken(token),
    ),
  end: (token: string) => api.post<{ status: string }>('/intake/end', {}, withToken(token)),
  /** Kiosk interview: the next AI follow-up (or back to the fixed questions). */
  interviewNext: (token: string) =>
    api.get<InterviewNext>('/intake/interview/next', withToken(token)),
  /** Answer (or re-answer, after "Change") one follow-up turn. */
  answerTurn: (
    token: string,
    turnId: string,
    answerState: AnswerState,
    value: { text: string } | { choice: string } | null,
    /** Set when the confirmed text started as a voice transcript (saved as input_mode "voice"). */
    voiceTranscriptId?: string | null,
    /**
     * Story 9: index of a tapped option in the turn's own `choices`; `value.choice` is then that
     * option in the turn's original language, whichever language the patient saw it in.
     */
    choiceIndex?: number | null,
  ) =>
    api.post<InterviewAnswerResponse>(
      `/intake/interview/turns/${encodeURIComponent(turnId)}/answer`,
      {
        answer_state: answerState,
        value,
        ...(voiceTranscriptId ? { voice_transcript_id: voiceTranscriptId } : {}),
        ...(typeof choiceIndex === 'number' ? { choice_index: choiceIndex } : {}),
      },
      withToken(token),
    ),
}

/**
 * The printed patient sheet (kiosk interview). The single-use sheet token goes in a header,
 * never in the URL. Resolves with the PDF; rejects when the server or the network fails.
 */
export async function fetchSheetPdf(sheetToken: string, signal?: AbortSignal): Promise<Blob> {
  const response = await fetch(`${API_PREFIX}/intake/sheet`, {
    method: 'POST',
    credentials: 'same-origin',
    signal,
    headers: { 'X-Requested-With': 'medidesk', 'X-Sheet-Token': sheetToken },
  })
  if (!response.ok) throw new Error(`sheet_${response.status}`)
  return response.blob()
}

export function isExpired(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401
}
