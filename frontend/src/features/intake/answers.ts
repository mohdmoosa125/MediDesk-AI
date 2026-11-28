/** Converting between what the patient is typing (a draft) and the API answer shape. */
import { localized, type UiStrings } from './strings'
import type { AnswerState, AnswerValue, Question, SavedAnswer } from './types'

/** 'value' = the patient is giving an actual answer; otherwise one of the answer-state buttons. */
export type DraftMode = 'value' | 'dont_know' | 'prefer_not_to_answer' | 'not_applicable' | 'needs_help'

export interface Draft {
  mode: DraftMode
  text: string
  choice: string
  choices: string[]
  amount: string
  unit: string
  date: string
  /** Voice transcript the text started from (sent as voice_transcript_id when saved). */
  voiceTranscriptId: string | null
  /** The speaker pressed "Correct — use this" for the current transcript. */
  voiceConfirmed: boolean
}

/** Question types that accept a voice answer (server rule, v2 design section 1). */
export const VOICE_QUESTION_TYPES: ReadonlySet<string> = new Set(['short_text', 'long_text'])

/** Medicine / allergy questions: speech-to-text often gets drug names wrong. */
export function isMedicineQuestion(question: Question): boolean {
  return (
    question.field === 'medications' ||
    question.field === 'allergies' ||
    /^q_(meds|allergy)/.test(question.id)
  )
}

export const TEXT_LIMITS: Record<string, number> = { long_text: 4000, short_text: 200 }

export function emptyDraft(question: Question): Draft {
  return {
    mode: 'value',
    text: '',
    choice: '',
    choices: [],
    amount: '',
    unit: question.units?.[0] ?? '',
    date: '',
    voiceTranscriptId: null,
    voiceConfirmed: false,
  }
}

export function draftFromAnswer(question: Question, answer: SavedAnswer | undefined): Draft {
  const draft = emptyDraft(question)
  if (!answer) return draft
  if (answer.answer_state !== 'answered') {
    if (answer.answer_state !== 'not_reached') draft.mode = answer.answer_state
    return draft
  }
  const value = answer.value ?? {}
  draft.text = value.text ?? ''
  draft.choice = value.choice ?? ''
  draft.choices = value.choices ?? []
  draft.amount = value.amount !== undefined ? String(value.amount) : ''
  draft.unit = value.unit ?? draft.unit
  draft.date = value.date ?? ''
  return draft
}

export type PayloadResult =
  | { ok: true; answer_state: AnswerState; value: AnswerValue | null }
  | { ok: false; message: string }

/** Validate a draft against the question type, mirroring the server's validate_answer. */
export function draftToPayload(question: Question, draft: Draft, t: UiStrings): PayloadResult {
  if (draft.mode !== 'value') return { ok: true, answer_state: draft.mode, value: null }
  const missing = { ok: false as const, message: t.answerRequired }
  switch (question.type) {
    case 'long_text':
    case 'short_text': {
      const text = draft.text.trim()
      if (!text) return missing
      const max = TEXT_LIMITS[question.type]
      if (text.length > max) return { ok: false, message: t.textTooLong(max) }
      return { ok: true, answer_state: 'answered', value: { text } }
    }
    case 'single_choice':
    case 'yes_no_unknown':
      if (!draft.choice) return missing
      return { ok: true, answer_state: 'answered', value: { choice: draft.choice } }
    case 'multi_choice':
      if (draft.choices.length === 0) return missing
      return { ok: true, answer_state: 'answered', value: { choices: draft.choices } }
    case 'duration': {
      if (draft.amount.trim() === '') return missing
      const amount = Number(draft.amount)
      if (!Number.isInteger(amount) || amount < 0 || amount > 1000 || !draft.unit) {
        return { ok: false, message: t.durationInvalid }
      }
      return { ok: true, answer_state: 'answered', value: { amount, unit: draft.unit } }
    }
    case 'number': {
      if (draft.amount.trim() === '') return missing
      const amount = Number(draft.amount)
      if (!Number.isFinite(amount)) return { ok: false, message: t.numberInvalid }
      return { ok: true, answer_state: 'answered', value: { amount } }
    }
    case 'date':
      if (!draft.date) return missing
      if (!/^\d{4}-\d{2}-\d{2}$/.test(draft.date)) return { ok: false, message: t.dateInvalid }
      return { ok: true, answer_state: 'answered', value: { date: draft.date } }
    default:
      return missing
  }
}

/** Human-readable answer in the patient's language (used on the review screen). */
export function formatAnswer(
  question: Question,
  answer: SavedAnswer | undefined,
  language: string,
  t: UiStrings,
): string {
  if (!answer) return t.notAnsweredYet
  if (answer.answer_state !== 'answered') {
    return t.stateLabels[answer.answer_state] ?? answer.answer_state
  }
  return formatValue(question, answer.value, language, (v) =>
    v === 'yes' ? t.yes : v === 'no' ? t.no : v,
    (u) => t.units[u] ?? u,
  )
}

/** Shared value formatter (also used by the clinician review page with English labels). */
export function formatValue(
  question: Question | undefined,
  value: AnswerValue | null | undefined,
  language: string,
  yesNo: (choice: string) => string = (v) => (v === 'yes' ? 'Yes' : v === 'no' ? 'No' : v),
  unitLabel: (unit: string) => string = (u) => u,
): string {
  if (!value) return '—'
  const optionLabel = (choice: string) => {
    const option = question?.options?.find((o) => o.value === choice)
    return option ? localized(option.label, language) : choice
  }
  if (value.text !== undefined) return value.text
  if (value.choices !== undefined) return value.choices.map(optionLabel).join(', ')
  if (value.choice !== undefined) {
    return question?.type === 'yes_no_unknown' ? yesNo(value.choice) : optionLabel(value.choice)
  }
  if (value.amount !== undefined) {
    const unit = value.unit ?? question?.unit ?? ''
    return unit ? `${value.amount} ${unitLabel(unit)}` : String(value.amount)
  }
  if (value.date !== undefined) return value.date
  return '—'
}

/** Answer states that count as a deliberate non-answer and need no confirmation. */
export const NO_CONFIRMATION_STATES: ReadonlySet<string> = new Set(['dont_know', 'prefer_not_to_answer'])
