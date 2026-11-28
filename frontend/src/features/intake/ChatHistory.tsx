/**
 * Chat-style presentation of the same scripted questionnaire (v2 design section 2): earlier
 * questions and answers as bubbles; the current question (with its normal controls) is rendered
 * by IntakeFlow below this list. There is no free-text chat and no AI here.
 *
 * Each earlier answer has a visible "Change" button (the accessible control). Tapping the
 * answer bubble itself does the same as a touch shortcut.
 */
import { Fragment } from 'react'
import type { ReactNode } from 'react'
import { formatAnswer } from './answers'
import { Bi, UiText } from './Bilingual'
import { bothLabels, useBilingual } from './bilingualText'
import { localized, type UiStrings } from './strings'
import type { Question, SavedAnswer } from './types'

export interface ChatEntry {
  question: Question
  answer: SavedAnswer | undefined
}

export function ChatHistory({
  entries,
  language,
  t,
  disabled,
  onEdit,
  renderAfter,
}: {
  entries: ChatEntry[]
  language: string
  t: UiStrings
  /** Editing is blocked while saving, recording or a safety instruction is open. */
  disabled: boolean
  onEdit: (questionId: string) => void
  /** Extra conversation items (<li>) after a question, e.g. kiosk interview follow-ups. */
  renderAfter?: (questionId: string) => ReactNode
}) {
  const { other, t2 } = useBilingual()
  if (entries.length === 0) return null
  return (
    <ol aria-label={t.conversation} lang={language} className="space-y-4">
      {entries.map(({ question, answer }) => {
        const questionText = localized(question.text, language)
        const answered = answer?.answer_state === 'answered'
        const answerText = formatAnswer(question, answer, language, t)
        return (
          <Fragment key={question.id}>
            <li className="space-y-2">
              <div className="flex justify-start">
                <p className="max-w-[85%] rounded-2xl rounded-bl-sm border-2 border-border bg-surface-raised px-4 py-3 break-words">
                  <Bi other={other(question.text, language)}>{questionText}</Bi>
                </p>
              </div>
              <div className="flex flex-col items-end gap-1">
                <div
                  onClick={disabled ? undefined : () => onEdit(question.id)}
                  className={`max-w-[85%] rounded-2xl rounded-br-sm px-4 py-3 break-words whitespace-pre-line ${
                    disabled ? '' : 'cursor-pointer'
                  } ${
                    answered
                      ? 'bg-brand-700 font-semibold text-white'
                      : 'border-2 border-dashed border-brand-700 bg-brand-50 text-ink italic'
                  }`}
                >
                  {answerText}
                </div>
                <button
                  type="button"
                  disabled={disabled}
                  onClick={() => onEdit(question.id)}
                  aria-label={`${bothLabels(t.change, t2?.change)}: ${questionText}`}
                  className="min-h-12 rounded-lg px-3 font-semibold text-brand-700 underline hover:bg-brand-50 disabled:cursor-not-allowed disabled:text-ink-muted"
                >
                  <UiText t={t} k="change" center />
                </button>
              </div>
            </li>
            {renderAfter?.(question.id)}
          </Fragment>
        )
      })}
    </ol>
  )
}
