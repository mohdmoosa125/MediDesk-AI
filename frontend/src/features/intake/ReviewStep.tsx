import { formatAnswer } from './answers'
import { Bi, UiText } from './Bilingual'
import { bothLabels, useBilingual } from './bilingualText'
import { PatientButton, StepHeading } from './PatientUi'
import { localized, type UiStrings } from './strings'
import type { Question, SavedAnswer } from './types'

export type CriticalStatus = 'no_confirmation' | 'missing' | 'confirmable'

export function ReviewStep({
  critical,
  answers,
  confirmed,
  language,
  t,
  statusOf,
  onToggleConfirm,
  onChange,
  staffAssisted,
  readBack,
  onReadBackChange,
}: {
  critical: Question[]
  answers: Record<string, SavedAnswer>
  confirmed: Set<string>
  language: string
  t: UiStrings
  statusOf: (question: Question) => CriticalStatus
  onToggleConfirm: (questionId: string, checked: boolean) => void
  onChange: (questionId: string) => void
  staffAssisted: boolean
  readBack: boolean
  onReadBackChange: (checked: boolean) => void
}) {
  const { other, t2 } = useBilingual()
  return (
    <div className="space-y-5">
      <StepHeading>
        <UiText t={t} k="reviewTitle" />
      </StepHeading>
      <p className="text-[0.9em]">
        <UiText t={t} k={critical.length > 0 ? 'reviewIntro' : 'reviewNothing'} />
      </p>
      {critical.length > 0 && (
        <ul className="space-y-4">
          {critical.map((question) => {
            const status = statusOf(question)
            const answer = answers[question.id]
            return (
              <li
                key={question.id}
                className="space-y-3 rounded-lg border-2 border-border bg-surface-raised p-4"
              >
                <p className="text-[0.85em] text-ink-muted">
                  <Bi other={other(question.text, language)}>{localized(question.text, language)}</Bi>
                </p>
                <p className="font-semibold">
                  {status === 'missing' ? (
                    <UiText t={t} k="notAnsweredYet" />
                  ) : (
                    formatAnswer(question, answer, language, t)
                  )}
                </p>
                <div className="flex flex-wrap items-center gap-3">
                  {status === 'confirmable' && (
                    <label className="flex min-h-12 cursor-pointer items-center gap-3 rounded-lg border-2 border-border px-4 has-[:checked]:border-brand-600 has-[:checked]:bg-brand-50">
                      <input
                        type="checkbox"
                        checked={confirmed.has(question.id)}
                        onChange={(event) => onToggleConfirm(question.id, event.target.checked)}
                        className="h-6 w-6 accent-brand-600"
                      />
                      <span>
                        <UiText t={t} k="confirmCorrect" />
                      </span>
                    </label>
                  )}
                  {status === 'no_confirmation' && (
                    <span className="text-[0.85em] text-ink-muted">
                      <UiText t={t} k="noConfirmNeeded" />
                    </span>
                  )}
                  <PatientButton
                    tone="secondary"
                    onClick={() => onChange(question.id)}
                    aria-label={`${bothLabels(t.change, t2?.change)}: ${localized(question.text, language)}`}
                  >
                    <UiText t={t} k="change" center />
                  </PatientButton>
                </div>
              </li>
            )
          })}
        </ul>
      )}
      {staffAssisted && (
        <label className="flex min-h-12 cursor-pointer items-center gap-3 rounded-lg border-2 border-warn-fg/50 bg-warn-bg px-4 py-2 text-warn-fg">
          <input
            type="checkbox"
            checked={readBack}
            onChange={(event) => onReadBackChange(event.target.checked)}
            className="h-6 w-6 accent-brand-600"
          />
          <span lang="en">I read the critical answers back to the patient</span>
        </label>
      )}
    </div>
  )
}
