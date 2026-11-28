/** Patient-intake types, matching the API contract (BE-B) and the questionnaire definition format. */

export type LocalizedText = Record<string, string>

export type QuestionType =
  | 'long_text'
  | 'short_text'
  | 'single_choice'
  | 'multi_choice'
  | 'yes_no_unknown'
  | 'duration'
  | 'number'
  | 'date'

export type ConditionOp = 'equals' | 'includes' | 'answered' | 'is_yes' | 'mentions_any'

export interface Condition {
  question_id: string
  op: ConditionOp
  value?: unknown
}

export interface QuestionOption {
  value: string
  label: LocalizedText
}

export interface Question {
  id: string
  type: QuestionType
  text: LocalizedText
  help?: LocalizedText | null
  options?: QuestionOption[]
  units?: string[]
  unit?: string | null
  required?: boolean
  critical?: boolean
  field?: string | null
  show_if?: Condition | null
  screening?: boolean
}

export type AnswerState =
  | 'answered'
  | 'dont_know'
  | 'needs_help'
  | 'prefer_not_to_answer'
  | 'not_applicable'
  | 'not_reached'

/** Answered values; non-answered states carry `null`. */
export interface AnswerValue {
  text?: string
  choice?: string
  choices?: string[]
  amount?: number
  unit?: string
  date?: string
}

export interface SavedAnswer {
  answer_id?: string
  answer_state: AnswerState
  value: AnswerValue | null
}

export interface SafetyRuleDef {
  rule_id: string
  condition: Condition
  patient_instruction: LocalizedText
  is_placeholder: boolean
}

export interface SafetyInstructionItem {
  rule_id: string
  text: LocalizedText
  is_placeholder: boolean
}

export type Channel = 'kiosk' | 'patient_phone' | 'staff_assisted'
export type Respondent = 'patient' | 'guardian' | 'companion'

export interface IntakeSessionView {
  session_id: string
  status: string
  channel: Channel
  respondent: Respondent | null
  language: string | null
  expires_at: string
  kiosk_timeout_seconds: number
  phone_idle_minutes: number
  demo_mode: boolean
  facility_name: string
  patient: { display_name: string; token_number: string }
  department_name: string
  languages: string[]
  consent: {
    decision: 'accepted' | 'declined' | null
    notice: { id: string; version_no: number; texts: LocalizedText; is_sample: boolean }
  }
  questionnaire: {
    version_id: string
    is_sample: boolean
    title: LocalizedText
    questions: Question[]
  }
  answers: Record<string, SavedAnswer>
  visible_question_ids: string[]
  next_question_id: string | null
  critical_question_ids: string[]
  confirmed_question_ids: string[]
  safety_rules: SafetyRuleDef[]
  help_requested: boolean
  /** v2: voice answers. Missing on servers without voice support (treated as disabled). */
  voice?: VoiceSessionInfo
  /** Kiosk AI interview (AI follow-ups after the chief complaint). Missing = off. */
  interview?: InterviewSessionInfo
  /**
   * Story 9: second display language shown under the session language on patient screens
   * (null or missing = monolingual; set only when the Facility offers both `en` and `hi`).
   */
  other_language?: 'en' | 'hi' | null
}

/** Story 9: AI translation of a follow-up into the other display language (validated server side). */
export interface TurnTranslation {
  language: string
  question: string
  /** Paired by index with the turn's own choices. */
  choices: string[]
}

export interface InterviewSessionInfo {
  /** Kiosk session of a Facility with the interview switched on. */
  enabled: boolean
  /** Follow-up questions asked so far. */
  asked: number
  /** Facility follow-up cap. */
  cap: number
  /** Follow-ups stopped for this session (cap, AI said done, or repeated AI failures). */
  stopped: boolean
  /** The interviewer said it has asked enough for this session. */
  done?: boolean
  /** Turns asked so far, with the patient's current answer (null when not answered yet). */
  turns?: InterviewSessionTurn[]
}

export interface InterviewSessionTurn {
  turn_id: string
  seq: number
  question: string
  choices: string[] | null
  language: string | null
  /** Story 9: translation into the other display language (null when none or it failed checks). */
  translation?: TurnTranslation | null
  status: string
  answer: {
    answer_id?: string
    answer_state: AnswerState
    value: { text: string } | { choice: string } | null
    input_mode?: string
  } | null
}

/** `GET /intake/interview/next`: the next follow-up, back to the fixed questions, or nothing left. */
export interface InterviewNext {
  kind: 'followup' | 'questionnaire' | 'done'
  turn_id?: string
  seq?: number
  question?: string
  choices?: string[] | null
  language?: string | null
  translation?: TurnTranslation | null
  next_question_id?: string | null
}

/** `POST /intake/interview/turns/{turn_id}/answer` response (`next` as from GET .../next). */
export interface InterviewAnswerResponse {
  next?: InterviewNext | null
  /** Deterministic free-text safety rules that matched this answer (story 8). */
  safety_instructions?: SafetyInstructionItem[]
}

export interface VoiceSessionInfo {
  /** Facility voice_enabled and a speech-to-text provider is configured. */
  enabled: boolean
  /** Voice consent for this session: true accepted, false declined, null not asked yet. */
  consented: boolean | null
  /** The Facility keeps the recordings (otherwise deleted after transcription). */
  retain_audio: boolean
  max_seconds: number
}

export interface StartResponse {
  intake_token: string
  session: IntakeSessionView
}

export interface SaveAnswerResponse {
  answer_id: string
  visible_question_ids: string[]
  next_question_id: string | null
  safety_instructions: SafetyInstructionItem[]
}

/** Outcome reported by IntakeFlow once a session is over (token must then be dropped). */
export type FlowOutcome = 'submitted' | 'declined'
