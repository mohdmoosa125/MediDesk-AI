import { StatusBadge } from '../../components/StatusBadge'
import { formatDateTime } from '../../lib/format'
import { formatValue } from '../intake/answers'
import { localized } from '../intake/strings'
import type { Question } from '../intake/types'
import { ANSWER_STATE_LABELS, CHANNEL_LABELS, FOLLOW_UP_SOURCE, SPOKEN_ANSWER_HINT } from './labels'
import type { ReviewAnswer } from './types'

export interface Highlight {
  key: string
  answerIds: Set<string>
  questionIds: Set<string>
}

function isHighlighted(answer: ReviewAnswer, highlight: Highlight | null): boolean {
  if (!highlight) return false
  if (highlight.answerIds.has(answer.answer_id)) return true
  return highlight.questionIds.has(answer.question_id) && !answer.superseded && !answer.voided
}

/** Left column: the patient's Original Answers, exactly as given, in questionnaire order. */
export function AnswersPanel({
  answers,
  questions,
  highlight,
  timeZone,
}: {
  answers: ReviewAnswer[]
  questions: Question[]
  highlight: Highlight | null
  timeZone: string
}) {
  const order = new Map(questions.map((q, index) => [q.id, index]))
  const byQuestion = new Map<string, ReviewAnswer[]>()
  for (const answer of answers) {
    const list = byQuestion.get(answer.question_id) ?? []
    list.push(answer)
    byQuestion.set(answer.question_id, list)
  }
  const questionIds = [...byQuestion.keys()].sort(
    (a, b) => (order.get(a) ?? 999) - (order.get(b) ?? 999),
  )
  const questionById = new Map(questions.map((q) => [q.id, q]))

  return (
    <section
      aria-labelledby="original-answers-title"
      className="rounded-card border border-border bg-surface-raised p-4 shadow-card"
    >
      <h2 id="original-answers-title" className="text-base font-semibold">
        Original answers <span className="font-normal text-ink-muted">— patient-reported</span>
      </h2>
      <p className="mt-1 text-xs text-ink-muted">
        Exactly as entered. Click a statement in the report to highlight its source here.
      </p>
      {questionIds.length === 0 ? (
        <p className="mt-4 text-sm text-ink-muted">No answers were recorded.</p>
      ) : (
        <ol className="mt-3 space-y-3">
          {questionIds.map((questionId) => {
            const list = [...(byQuestion.get(questionId) ?? [])].sort((a, b) =>
              a.created_at.localeCompare(b.created_at),
            )
            const question = questionById.get(questionId)
            const latest = list[list.length - 1]
            return (
              <li key={questionId} className="border-b border-border pb-3 last:border-0">
                <p className="text-sm font-medium">{localized(latest.question_text, 'en')}</p>
                {latest.language && latest.language !== 'en' && latest.question_text[latest.language] && (
                  <p lang={latest.language} className="text-xs text-ink-muted">
                    {latest.question_text[latest.language]}
                  </p>
                )}
                <ul className="mt-1 space-y-1">
                  {list.map((answer) => {
                    const lit = isHighlighted(answer, highlight)
                    const struck = answer.superseded || answer.voided
                    return (
                      <li
                        key={answer.answer_id}
                        data-answer-id={answer.answer_id}
                        data-highlighted={lit || undefined}
                        className={`rounded-md px-2 py-1.5 text-sm ${lit ? 'bg-brand-50 ring-2 ring-brand-600' : ''}`}
                      >
                        <div className="flex flex-wrap items-center gap-1.5">
                          {lit && <StatusBadge tone="info">Source</StatusBadge>}
                          <StatusBadge tone={answer.answer_state === 'answered' ? 'neutral' : 'warn'}>
                            {answer.answer_state === 'answered'
                              ? 'Patient answered'
                              : (ANSWER_STATE_LABELS[answer.answer_state] ?? answer.answer_state)}
                          </StatusBadge>
                          {answer.follow_up && (
                            <StatusBadge tone="info">{FOLLOW_UP_SOURCE}</StatusBadge>
                          )}
                          {answer.entered_by_staff_name && (
                            <StatusBadge tone="info">
                              Entered by staff: {answer.entered_by_staff_name}
                            </StatusBadge>
                          )}
                          {answer.input_mode === 'voice' && (
                            <span title={SPOKEN_ANSWER_HINT} data-testid="spoken-badge">
                              <StatusBadge tone="info">
                                Spoken
                                <span className="sr-only"> ({SPOKEN_ANSWER_HINT})</span>
                              </StatusBadge>
                            </span>
                          )}
                          {answer.superseded && <StatusBadge tone="neutral">Superseded</StatusBadge>}
                          {answer.voided && <StatusBadge tone="danger">Voided</StatusBadge>}
                        </div>
                        {answer.answer_state === 'answered' && (
                          <p
                            lang={answer.language ?? undefined}
                            className={`mt-1 whitespace-pre-wrap ${struck ? 'text-ink-muted line-through' : ''}`}
                          >
                            {formatValue(question, answer.value, 'en')}
                          </p>
                        )}
                        {answer.voided && answer.void_reason && (
                          <p className="mt-0.5 text-xs text-danger-fg">Void reason: {answer.void_reason}</p>
                        )}
                        {answer.correction_reason && (
                          <p className="mt-0.5 text-xs text-ink-muted">
                            Correction reason: {answer.correction_reason}
                          </p>
                        )}
                        <p className="mt-0.5 text-xs text-ink-muted">
                          {[
                            answer.channel ? (CHANNEL_LABELS[answer.channel] ?? answer.channel) : null,
                            answer.language ? `language ${answer.language}` : null,
                            formatDateTime(answer.created_at, timeZone),
                          ]
                            .filter(Boolean)
                            .join(' · ')}
                        </p>
                      </li>
                    )
                  })}
                </ul>
              </li>
            )
          })}
        </ol>
      )}
    </section>
  )
}
