/**
 * Kiosk AI follow-up questions on the review page. Their answers come in `answers` with question
 * id `turn:<id>` and are not part of the questionnaire, so the page adds a read-only pseudo
 * question for each (placed right after the main complaint) to label statement sources and
 * keep the Original Answers panel in conversation order.
 */
import type { Question } from '../intake/types'
import type { ReviewAnswer } from './types'

export const TURN_PREFIX = 'turn:'

export function isFollowUpId(questionId: string): boolean {
  return questionId.startsWith(TURN_PREFIX)
}

export function withFollowUpQuestions(questions: Question[], answers: ReviewAnswer[]): Question[] {
  const extra: Question[] = []
  const seen = new Set<string>()
  for (const answer of answers) {
    if (!isFollowUpId(answer.question_id) || seen.has(answer.question_id)) continue
    seen.add(answer.question_id)
    extra.push({
      id: answer.question_id,
      type: 'long_text',
      text: answer.question_text,
      required: false,
      field: 'history_of_present_illness',
    })
  }
  if (extra.length === 0) return questions
  const complaint = questions.findIndex((q) => q.id === 'q_concern' || q.field === 'chief_concern')
  if (complaint < 0) return [...questions, ...extra]
  return [...questions.slice(0, complaint + 1), ...extra, ...questions.slice(complaint + 1)]
}
