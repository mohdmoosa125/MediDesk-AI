/** Clinician review types, matching the API contract (BE-C). */
import type { AnswerState, AnswerValue, LocalizedText, Question } from '../intake/types'

export type Origin = 'patient' | 'ai' | 'clinician'

export interface Statement {
  id: string
  text: string
  quote: string | null
  source_answer_ids: string[]
  source_question_ids: string[]
  origin: Origin
  marked_incorrect: boolean
}

export const SINGLE_FIELDS = ['chief_concern', 'onset_and_duration', 'change_over_time'] as const
export const LIST_FIELDS = ['medications', 'allergies', 'history', 'associated', 'other'] as const

export type SingleField = (typeof SINGLE_FIELDS)[number]
export type ListField = (typeof LIST_FIELDS)[number]

/**
 * History of present illness: the kiosk AI follow-up conversation (one statement per answered
 * follow-up, citing its answer). Optional because reports made before the kiosk interview have
 * no such key.
 */
export const HPI_FIELD = 'history_of_present_illness' as const
export type HpiField = typeof HPI_FIELD

/** Display order of all statement fields on the review page. */
export const DISPLAY_FIELDS = [
  'chief_concern',
  HPI_FIELD,
  'onset_and_duration',
  'change_over_time',
  ...LIST_FIELDS,
] as const

export type DraftFields = { [K in SingleField]: Statement | null } & { [K in ListField]: Statement[] } & {
  [HPI_FIELD]?: Statement[]
}

/**
 * A test the AI offers for the doctor's consideration, chosen only from the Facility's approved
 * test catalogue (validated on the server). Read-only: never an order, never shown to patients.
 */
export interface SuggestedTest {
  code: string
  name: string
  reason: string
  source_answer_ids: string[]
}

export interface DraftContent {
  draft_kind: 'ai' | 'basic'
  label: string
  fields: DraftFields
  missing: { question_id: string; question_text: string; answer_state: string }[]
  contradictions: { description: string; question_ids: string[] }[]
  uncertain: { description: string; question_ids: string[] }[]
  summary: { text: string; origin: 'ai' | 'clinician' } | null
  /** AI suggestions from the approved catalogue (absent in older reports; Basic Draft: []). */
  suggested_tests?: SuggestedTest[]
  /** How many AI suggestions the server dropped as invalid (a count only). */
  suggestions_dropped?: number
  clinician_note: string
  clinician_assessment: string
}

export type ReportStatus = 'draft' | 'approved' | 'rejected' | 'needs_rereview' | 'archived'

export interface ReviewAnswer {
  answer_id: string
  question_id: string
  question_text: LocalizedText
  answer_state: AnswerState
  value: AnswerValue | null
  language: string | null
  channel: string | null
  entered_by_staff_name: string | null
  created_at: string
  superseded: boolean
  voided: boolean
  void_reason: string | null
  correction_reason: string | null
  /** 'voice' when the patient spoke the answer and confirmed the transcript (v2). */
  input_mode?: 'typed' | 'voice'
  /** True for an answer to a kiosk AI follow-up question (question id "turn:<id>"). */
  follow_up?: boolean
}

/** One clinician decision on the report (v2 `approval_history`). */
export interface ApprovalHistoryEntry {
  decision: string
  clinician_name: string
  at: string
  reason: string | null
  version_no: number | null
  /** SHA-256 of the approved content (approvals only); its first 16 hex are the fingerprint. */
  content_sha256: string | null
  mfa_verified: boolean
  alerts_acknowledged: boolean
}

export type AiJobStatus = 'queued' | 'running' | 'done' | 'failed'

/** Background AI drafting job for this visit (v2 section 6). Only `status` is relied on. */
export interface AiJob {
  status: AiJobStatus
  attempts?: number
  last_error_code?: string | null
  created_at?: string
  finished_at?: string | null
}

export interface ReviewPayload {
  encounter: { id: string; status: string; token_number: string; visit_date: string; row_version: number }
  patient: {
    id: string
    full_name: string
    birth_year: number
    sex: string
    patient_number: string
    uhid: string | null
    preferred_language: string
  }
  department: { id: string; name: string }
  intake: {
    channel: string | null
    respondent: string | null
    language: string | null
    submitted_at: string | null
  } | null
  questionnaire: { version_id: string; version_no: number; is_sample: boolean; questions: Question[] }
  answers: ReviewAnswer[]
  report: {
    id: string
    status: ReportStatus
    current_version: {
      id: string
      version_no: number
      content: DraftContent
      created_by_name: string | null
      created_at: string
      source_draft_kind: string | null
    }
    approved_version_id: string | null
    versions: { id: string; version_no: number; created_by_name: string | null; created_at: string }[]
    reviews: {
      decision: string
      clinician_name: string
      reason: string | null
      identity_confirmed: boolean
      created_at: string
    }[]
  } | null
  newer_ai_draft: { id: string; created_at: string } | null
  alerts: { id: string; kind: string; status: string; rule_name: string | null; created_at: string }[]
  consent: { decision: string; created_at: string } | null
  /** v2 fields; optional so a v1 server still renders. */
  approval_history?: ApprovalHistoryEntry[]
  unresolved_alerts_count?: number
  ai_job?: AiJob | null
}

export interface ReviewQueueItem {
  encounter_id: string
  token_number: string
  visit_date: string
  patient: { id: string; full_name: string; birth_year: number; patient_number: string }
  department: { id: string; name: string }
  assigned_clinician: { id: string; full_name: string } | null
  report: { id: string; status: ReportStatus; draft_kind: string | null; version_no: number }
  open_alert_count: number
  submitted_at: string | null
}
