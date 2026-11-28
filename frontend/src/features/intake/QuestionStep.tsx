/** One question per screen. Each question type has its own small input component. */
import { useId } from 'react'
import type { ReactNode } from 'react'
import {
  isMedicineQuestion,
  TEXT_LIMITS,
  VOICE_QUESTION_TYPES,
  type Draft,
  type DraftMode,
} from './answers'
import { Bi, UiText } from './Bilingual'
import { useBilingual } from './bilingualText'
import { PatientAlert, PatientButton, StepHeading } from './PatientUi'
import { localized, type UiStrings } from './strings'
import type { Question } from './types'

interface InputProps {
  question: Question
  draft: Draft
  language: string
  t: UiStrings
  headingId: string
  describedBy?: string
  /** id of the text box (lets "Type instead" move focus into it). */
  inputId?: string
  /** Update the draft with an actual answer (switches the mode back to 'value'). */
  setValue: (patch: Partial<Draft>) => void
}

const fieldClass =
  'block w-full rounded-lg border-2 border-border-strong bg-surface-raised px-4 py-3 text-ink focus:border-brand-600'

const optionClass =
  'flex min-h-14 cursor-pointer items-center gap-4 rounded-lg border-2 border-border-strong bg-surface-raised px-4 py-3 has-[:checked]:border-brand-600 has-[:checked]:bg-brand-50 has-[:checked]:font-semibold'

function ChoiceFieldset({
  heading,
  describedBy,
  children,
}: {
  heading: ReactNode
  describedBy?: string
  /** id of the text box (lets "Type instead" move focus into it). */
  inputId?: string
  children: ReactNode
}) {
  return (
    // min-w-0: a fieldset is min-content wide by default and would overflow small screens at
    // large text sizes (WCAG 1.4.10 Reflow).
    <fieldset aria-describedby={describedBy} className="min-w-0 space-y-3">
      <legend className="mb-3">{heading}</legend>
      {children}
    </fieldset>
  )
}

export function TextQuestion({
  question,
  draft,
  t,
  headingId,
  describedBy,
  inputId,
  setValue,
}: InputProps) {
  const max = TEXT_LIMITS[question.type] ?? 4000
  const common = {
    id: inputId,
    'aria-labelledby': headingId,
    'aria-describedby': describedBy,
    value: draft.text,
    maxLength: max,
    placeholder: t.typeAnswer,
    className: fieldClass,
  }
  // Clearing the box completely drops the link to a voice transcript (it is now a typed answer).
  const change = (text: string) =>
    setValue(
      text.trim() === '' ? { text, voiceTranscriptId: null, voiceConfirmed: false } : { text },
    )
  return question.type === 'short_text' ? (
    <input type="text" {...common} onChange={(event) => change(event.target.value)} />
  ) : (
    <textarea rows={4} {...common} onChange={(event) => change(event.target.value)} />
  )
}

export function SingleChoiceQuestion({ question, draft, language, setValue }: InputProps) {
  const { other } = useBilingual()
  return (
    <>
      {(question.options ?? []).map((option) => (
        <label key={option.value} className={optionClass}>
          <input
            type="radio"
            name={question.id}
            value={option.value}
            checked={draft.choice === option.value}
            onChange={() => setValue({ choice: option.value })}
            className="h-6 w-6 shrink-0 accent-brand-600"
          />
          <span>
            <Bi other={other(option.label, language)}>{localized(option.label, language)}</Bi>
          </span>
        </label>
      ))}
    </>
  )
}

export function YesNoQuestion({ question, draft, t, setValue }: InputProps) {
  const { t2 } = useBilingual()
  const options = [
    { value: 'yes', label: t.yes, other: t2?.yes },
    { value: 'no', label: t.no, other: t2?.no },
  ]
  return (
    <>
      {options.map((option) => (
        <label key={option.value} className={optionClass}>
          <input
            type="radio"
            name={question.id}
            value={option.value}
            checked={draft.choice === option.value}
            onChange={() => setValue({ choice: option.value })}
            className="h-6 w-6 shrink-0 accent-brand-600"
          />
          <span>
            <Bi other={option.other}>{option.label}</Bi>
          </span>
        </label>
      ))}
    </>
  )
}

export function MultiChoiceQuestion({ question, draft, language, setValue }: InputProps) {
  const { other } = useBilingual()
  function toggle(value: string, checked: boolean) {
    let next = checked ? [...draft.choices, value] : draft.choices.filter((c) => c !== value)
    // "None of these" cannot be combined with anything else.
    if (checked && value === 'none') next = ['none']
    else if (checked) next = next.filter((c) => c !== 'none')
    setValue({ choices: next })
  }
  return (
    <>
      {(question.options ?? []).map((option) => (
        <label key={option.value} className={optionClass}>
          <input
            type="checkbox"
            name={question.id}
            value={option.value}
            checked={draft.choices.includes(option.value)}
            onChange={(event) => toggle(option.value, event.target.checked)}
            className="h-6 w-6 shrink-0 accent-brand-600"
          />
          <span>
            <Bi other={other(option.label, language)}>{localized(option.label, language)}</Bi>
          </span>
        </label>
      ))}
    </>
  )
}

export function DurationQuestion({ question, draft, t, setValue }: InputProps) {
  const { t2 } = useBilingual()
  const amountId = useId()
  const unitId = useId()
  return (
    <div className="flex flex-wrap gap-4">
      <div className="min-w-32 flex-1">
        <label htmlFor={amountId} className="mb-1 block font-medium">
          <UiText t={t} k="amount" />
        </label>
        <input
          id={amountId}
          type="number"
          inputMode="numeric"
          min={0}
          max={1000}
          step={1}
          value={draft.amount}
          onChange={(event) => setValue({ amount: event.target.value })}
          className={fieldClass}
        />
      </div>
      <div className="min-w-40 flex-1">
        <label htmlFor={unitId} className="mb-1 block font-medium">
          <UiText t={t} k="unit" />
        </label>
        <select
          id={unitId}
          value={draft.unit}
          onChange={(event) => setValue({ unit: event.target.value })}
          className={`${fieldClass} min-h-14`}
        >
          {(question.units ?? []).map((unit) => (
            <option key={unit} value={unit}>
              {/* A select option is one line of plain text: the other language in brackets. */}
              {t.units[unit] ?? unit}
              {t2?.units[unit] && t2.units[unit] !== t.units[unit] ? ` (${t2.units[unit]})` : ''}
            </option>
          ))}
        </select>
      </div>
    </div>
  )
}

export function NumberQuestion({ question, draft, headingId, describedBy, setValue }: InputProps) {
  return (
    <div className="flex items-center gap-3">
      <input
        type="number"
        inputMode="decimal"
        aria-labelledby={headingId}
        aria-describedby={describedBy}
        value={draft.amount}
        onChange={(event) => setValue({ amount: event.target.value })}
        className={`${fieldClass} max-w-xs`}
      />
      {question.unit && <span className="font-medium">{question.unit}</span>}
    </div>
  )
}

export function DateQuestion({ draft, headingId, describedBy, setValue }: InputProps) {
  return (
    <input
      type="date"
      aria-labelledby={headingId}
      aria-describedby={describedBy}
      value={draft.date}
      onChange={(event) => setValue({ date: event.target.value })}
      className={`${fieldClass} max-w-xs`}
    />
  )
}

const STATE_BUTTONS: {
  mode: DraftMode
  label: 'dontKnow' | 'preferNot' | 'notApplicable' | 'needHelp'
}[] = [
  { mode: 'dont_know', label: 'dontKnow' },
  { mode: 'prefer_not_to_answer', label: 'preferNot' },
  { mode: 'not_applicable', label: 'notApplicable' },
  { mode: 'needs_help', label: 'needHelp' },
]

export function QuestionStep({
  question,
  draft,
  language,
  t,
  onDraftChange,
  voice,
  voiceActions,
  error = null,
}: {
  question: Question
  draft: Draft
  language: string
  t: UiStrings
  onDraftChange: (draft: Draft) => void
  /**
   * Validation or save error for this question. Shown right below the answer (above the other
   * options) and linked to the answer fields, so screen readers read it with the field.
   */
  error?: string | null
  /** Voice input shown beside the text box (text questions only, after voice consent). */
  voice?: ReactNode
  /** "Correct — use this" / "Type instead" for a transcript that is not yet confirmed. */
  voiceActions?: { onUseThis: () => void; onTypeInstead: () => void; disabled: boolean }
}) {
  const { other } = useBilingual()
  const headingId = useId()
  const helpId = useId()
  const noteId = useId()
  const inputId = useId()
  const errorId = useId()
  const helpText = localized(question.help ?? null, language)
  const isText = VOICE_QUESTION_TYPES.has(question.type)
  const showVoiceNote =
    isText && draft.mode === 'value' && !!draft.voiceTranscriptId && !draft.voiceConfirmed
  const describedBy =
    [helpText ? helpId : null, showVoiceNote ? noteId : null, error ? errorId : null]
      .filter(Boolean)
      .join(' ') || undefined
  const heading = (
    <StepHeading id={headingId}>
      <Bi other={other(question.text, language)}>{localized(question.text, language)}</Bi>
    </StepHeading>
  )
  const props: InputProps = {
    question,
    draft,
    language,
    t,
    headingId,
    describedBy,
    inputId,
    setValue: (patch) => onDraftChange({ ...draft, ...patch, mode: 'value' }),
  }
  const help = helpText ? (
    <p id={helpId} className="text-ink-muted">
      <Bi other={other(question.help, language)}>{helpText}</Bi>
    </p>
  ) : question.type === 'multi_choice' ? (
    <p className="text-ink-muted">
      <UiText t={t} k="chooseAll" />
    </p>
  ) : null

  let body: ReactNode
  switch (question.type) {
    case 'single_choice':
      body = (
        <ChoiceFieldset heading={heading} describedBy={describedBy}>
          {help}
          <SingleChoiceQuestion {...props} />
        </ChoiceFieldset>
      )
      break
    case 'yes_no_unknown':
      body = (
        <ChoiceFieldset heading={heading} describedBy={describedBy}>
          {help}
          <YesNoQuestion {...props} />
        </ChoiceFieldset>
      )
      break
    case 'multi_choice':
      body = (
        <ChoiceFieldset heading={heading} describedBy={describedBy}>
          {help}
          <MultiChoiceQuestion {...props} />
        </ChoiceFieldset>
      )
      break
    case 'duration':
      body = (
        <ChoiceFieldset heading={heading} describedBy={describedBy}>
          {help}
          <DurationQuestion {...props} />
        </ChoiceFieldset>
      )
      break
    default: {
      const Input =
        question.type === 'number'
          ? NumberQuestion
          : question.type === 'date'
            ? DateQuestion
            : TextQuestion
      // A transcript is only a draft: the speaker must check it (speech-to-text makes mistakes,
      // especially with Hindi and with medicine names) and then confirm, re-record or type.
      const note = showVoiceNote ? (
        <div className="space-y-3 rounded-lg border-2 border-warn-fg bg-warn-bg px-4 py-3 text-warn-fg">
          <div id={noteId} className="space-y-1">
            <p className="font-bold">
              <span aria-hidden="true">⚠ </span>
              <UiText t={t} k="voiceCheckText" />
            </p>
            {isMedicineQuestion(question) && (
              <p className="font-semibold">
                <UiText t={t} k="voiceCheckMedicines" />
              </p>
            )}
          </div>
          {voiceActions && (
            <div className="flex flex-col gap-2 sm:flex-row">
              <PatientButton
                disabled={voiceActions.disabled}
                onClick={voiceActions.onUseThis}
                className="sm:flex-1"
              >
                <UiText t={t} k="voiceUseThis" center />
              </PatientButton>
              <PatientButton
                tone="secondary"
                disabled={voiceActions.disabled}
                onClick={() => {
                  voiceActions.onTypeInstead()
                  document.getElementById(inputId)?.focus()
                }}
                className="sm:flex-1"
              >
                <UiText t={t} k="voiceTypeInstead" center />
              </PatientButton>
            </div>
          )}
        </div>
      ) : null
      body = (
        <div className="space-y-3">
          {heading}
          {help}
          {isText && voice ? (
            <div className="flex flex-col gap-4 md:flex-row md:items-start">
              <div className="min-w-0 space-y-3 md:flex-1">
                <Input {...props} />
                {note}
              </div>
              <div className="space-y-2 md:w-64 md:shrink-0">
                <p className="text-[0.85em] font-medium text-ink-muted">
                  <UiText t={t} k="voiceOrSpeak" />
                </p>
                {voice}
              </div>
            </div>
          ) : (
            <>
              <Input {...props} />
              {note}
            </>
          )}
        </div>
      )
    }
  }

  const stateButtons = STATE_BUTTONS.filter(
    (button) => button.mode !== 'not_applicable' || !question.required,
  )

  return (
    <div className="space-y-6">
      {body}
      {error && (
        <div id={errorId}>
          <PatientAlert>{error}</PatientAlert>
        </div>
      )}
      <div role="group" aria-label={t.otherOptions} className="flex flex-wrap gap-3">
        {stateButtons.map((button) => {
          const pressed = draft.mode === button.mode
          return (
            <PatientButton
              key={button.mode}
              tone="quiet"
              aria-pressed={pressed}
              onClick={() => onDraftChange({ ...draft, mode: pressed ? 'value' : button.mode })}
            >
              <UiText t={t} k={button.label} center />
            </PatientButton>
          )
        })}
      </div>
    </div>
  )
}
