/**
 * Kiosk interview: one AI follow-up question as a conversation bubble, with the spoken-question
 * controls (Repeat, Mute/Unmute), the Speak / Type switch and the answer UI (large choice
 * buttons, a "Something else" text box, or voice with confirm-before-use).
 *
 * The answer draft and any voice transcript live only in this component's state (never browser
 * storage). The caller posts the answer; this component never speaks the answer back.
 */
import { useEffect, useId, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { voiceApi } from '../voice/voiceApi'
import { VoiceInput } from '../voice/VoiceInput'
import { Bi, UiText } from '../intake/Bilingual'
import { bothLabels, useBilingual } from '../intake/bilingualText'
import { PatientAlert, PatientButton, StepHeading } from '../intake/PatientUi'
import { EN, HI, type UiStrings } from '../intake/strings'
import type { AnswerState, TurnTranslation } from '../intake/types'
import { turnDisplay, turnUiLanguage } from './turns'

export type AnswerMode = 'speak' | 'type'

export type TurnValue = { text: string } | { choice: string } | null

export interface TurnAnswer {
  answer_state: AnswerState
  value: TurnValue
  /** Story 9: a tapped option's index in the turn's own `choices` (value = original-language text). */
  choice_index?: number
}

/** A follow-up turn as shown on screen (question text comes from the interviewer, not the patient). */
export interface InterviewTurn {
  turn_id: string
  seq: number
  question: string
  choices: string[]
  /** Language of the question ('hi' or 'en'). */
  language: string
  /** Story 9: the question and choices in the other display language (null = none). */
  translation?: TurnTranslation | null
  /** The latest answer the patient gave (after "Change", the newest one). */
  answer?: TurnAnswer
}

/** Follow-up free-text limit (the server also checks). */
export const TURN_TEXT_LIMIT = 1000

/** Repeat question + Mute/Unmute, and a notice when no voice is available for the language. */
export function SpeechControls({
  t,
  muted,
  available,
  onRepeat,
  onToggleMute,
  noticeLanguage,
}: {
  /** Session language (labels come from `t`; kept for callers). */
  language: string
  t: UiStrings
  /** Language of the question being spoken (the notice is shown in it); default: `language`. */
  noticeLanguage?: string
  muted: boolean
  available: boolean
  onRepeat: () => void
  onToggleMute: () => void
}) {
  return (
    <div className="space-y-2">
      <div role="group" aria-label={t.speechControls} className="flex flex-wrap gap-2">
        <PatientButton tone="secondary" disabled={muted} onClick={onRepeat} className="min-h-14">
          <UiText t={t} k="repeatQuestion" center />
        </PatientButton>
        <PatientButton
          tone="quiet"
          aria-pressed={muted}
          onClick={onToggleMute}
          className="min-h-14"
        >
          <UiText t={t} k={muted ? 'unmute' : 'mute'} center />
        </PatientButton>
      </div>
      {!available && (
        <p
          lang={noticeLanguage ? turnUiLanguage(noticeLanguage) : undefined}
          className="rounded-lg border border-info-fg/30 bg-info-bg px-4 py-2 text-[0.8em] text-info-fg">
          {noticeLanguage ? (turnUiLanguage(noticeLanguage) === 'hi' ? HI : EN).ttsUnavailable : t.ttsUnavailable}
        </p>
      )}
    </div>
  )
}

export interface FollowUpTurnProps {
  turn: InterviewTurn
  /** Patient's session language (screen chrome). */
  language: string
  t: UiStrings
  token: string
  /** Spoken-question controls (rendered under the question). */
  speech: ReactNode
  /** Voice allowed: Facility voice on and the patient agreed to voice. */
  voiceAllowed: boolean
  mode: AnswerMode
  onModeChange: (mode: AnswerMode) => void
  maxSeconds?: number
  /** Saving, or a safety step open. */
  disabled: boolean
  saving: boolean
  /** Save error from the caller. */
  error: string | null
  onVoiceBusyChange: (busy: boolean) => void
  onAnswer: (answer: TurnAnswer, voiceTranscriptId: string | null) => void
}

export function FollowUpTurn({
  turn,
  language,
  t,
  token,
  speech,
  voiceAllowed,
  mode,
  onModeChange,
  maxSeconds,
  disabled,
  saving,
  error,
  onVoiceBusyChange,
  onAnswer,
}: FollowUpTurnProps) {
  const headingId = useId()
  const inputId = useId()
  const noteId = useId()
  const errorId = useId()
  const previous = turn.answer
  const previousText =
    previous?.value && 'text' in previous.value ? previous.value.text : ''
  const previousChoice =
    previous?.value && 'choice' in previous.value ? previous.value.choice : null
  const [text, setText] = useState(previousText)
  const [transcriptId, setTranscriptId] = useState<string | null>(null)
  const [localError, setLocalError] = useState<string | null>(null)
  const [voiceBusy, setVoiceBusy] = useState(false)
  /** Unconfirmed transcript, discarded if the patient leaves this turn without using it. */
  const pendingTranscript = useRef<string | null>(null)
  useEffect(() => {
    pendingTranscript.current = transcriptId
  }, [transcriptId])
  useEffect(
    () => () => {
      const id = pendingTranscript.current
      if (id) void voiceApi.intakeDiscard(token, id).catch(() => undefined)
    },
    [token],
  )

  const { lang2 } = useBilingual()
  const effectiveMode: AnswerMode = voiceAllowed ? mode : 'type'
  // Story 9: the stored text in the session language is primary, the other one underneath.
  const display = turnDisplay(turn, language, !!lang2)
  const turnLang = display.lang
  const choices = display.choices
  const hasChoices = choices.length > 0
  const shownError = localError ?? error
  const locked = disabled || voiceBusy
  const showTextBox = effectiveMode === 'type' || text !== '' || transcriptId !== null
  const describedBy =
    [transcriptId ? noteId : null, shownError ? errorId : null].filter(Boolean).join(' ') ||
    undefined

  function discardTranscript() {
    if (transcriptId) void voiceApi.intakeDiscard(token, transcriptId).catch(() => undefined)
    pendingTranscript.current = null
    setTranscriptId(null)
  }

  function sendText({ confirmVoice = false }: { confirmVoice?: boolean } = {}) {
    const value = text.trim()
    if (!value) {
      setLocalError(t.answerRequired)
      return
    }
    if (value.length > TURN_TEXT_LIMIT) {
      setLocalError(t.textTooLong(TURN_TEXT_LIMIT))
      return
    }
    if (transcriptId && !confirmVoice) {
      // A transcript stays a draft until the speaker confirms it.
      setLocalError(t.voiceConfirmFirst)
      return
    }
    setLocalError(null)
    // A confirmed transcript is handed to the caller (it is used, not discarded on unmount).
    if (confirmVoice) pendingTranscript.current = null
    onAnswer({ answer_state: 'answered', value: { text: value } }, confirmVoice ? transcriptId : null)
  }

  return (
    <div className="space-y-5">
      <section
        lang={turnLang}
        aria-labelledby={headingId}
        className="space-y-4 rounded-2xl rounded-bl-sm border-2 border-brand-600 bg-surface-raised p-4"
      >
        <p lang={language} className="text-[0.75em] font-semibold text-info-fg">
          <UiText t={t} k="chatNotADoctor" />
        </p>
        <StepHeading id={headingId}>
          <Bi other={display.otherQuestion} otherLang={display.otherLang}>
            {display.question}
          </Bi>
        </StepHeading>
        {/* New questions are also announced (focus moves to the heading above). */}
        <p role="status" aria-live="polite" className="sr-only">
          {display.question}
        </p>
      </section>

      {speech}

      {voiceAllowed && (
        <div role="group" aria-label={t.answerMode} className="flex flex-wrap gap-2">
          <PatientButton
            tone="quiet"
            aria-pressed={effectiveMode === 'speak'}
            disabled={voiceBusy}
            onClick={() => onModeChange('speak')}
            className="min-h-14"
          >
            <UiText t={t} k="modeSpeak" center />
          </PatientButton>
          <PatientButton
            tone="quiet"
            aria-pressed={effectiveMode === 'type'}
            disabled={voiceBusy}
            onClick={() => onModeChange('type')}
            className="min-h-14"
          >
            <UiText t={t} k="modeType" center />
          </PatientButton>
        </div>
      )}

      {hasChoices && (
        <ul lang={turnLang} aria-labelledby={headingId} className="grid gap-3 sm:grid-cols-2">
          {choices.map((choice) => (
            <li key={choice.index}>
              <PatientButton
                tone="secondary"
                aria-pressed={previousChoice === choice.value}
                disabled={locked}
                onClick={() => {
                  setLocalError(null)
                  discardTranscript()
                  // The original-language option plus its index: the same meaning in both languages.
                  onAnswer(
                    {
                      answer_state: 'answered',
                      value: { choice: choice.value },
                      choice_index: choice.index,
                    },
                    null,
                  )
                }}
                className="min-h-16 w-full text-left"
              >
                <Bi other={choice.other} otherLang={display.otherLang}>
                  {choice.label}
                </Bi>
              </PatientButton>
            </li>
          ))}
        </ul>
      )}

      {effectiveMode === 'speak' && (
        <VoiceInput
          key={turn.turn_id}
          target={{ kind: 'intake', token, questionId: `turn:${turn.turn_id}`, language: turnLang }}
          maxSeconds={maxSeconds}
          disabled={disabled}
          lang={turnUiLanguage(turnLang)}
          onTranscript={(result) => {
            setLocalError(null)
            // A new recording replaces the earlier draft and its transcript.
            if (transcriptId && transcriptId !== result.transcriptId) {
              void voiceApi.intakeDiscard(token, transcriptId).catch(() => undefined)
            }
            setText(result.text.trim().slice(0, TURN_TEXT_LIMIT))
            setTranscriptId(result.transcriptId)
          }}
          onBusyChange={(busy) => {
            setVoiceBusy(busy)
            onVoiceBusyChange(busy)
          }}
        />
      )}

      {showTextBox && (
        <div className="space-y-2">
          <label htmlFor={inputId} className="block font-semibold">
            <UiText t={t} k={hasChoices ? 'somethingElse' : 'typeAnswer'} />
          </label>
          <textarea
            id={inputId}
            rows={3}
            value={text}
            maxLength={TURN_TEXT_LIMIT}
            aria-describedby={describedBy}
            onChange={(event) => {
              setLocalError(null)
              const next = event.target.value
              setText(next)
              // Clearing the box drops the link to the transcript (it is now a typed answer).
              if (next.trim() === '' && transcriptId) discardTranscript()
            }}
            className="block w-full rounded-lg border-2 border-border-strong bg-surface-raised px-4 py-3 text-ink focus:border-brand-600"
          />
        </div>
      )}

      {transcriptId && (
        <div className="space-y-3 rounded-lg border-2 border-warn-fg bg-warn-bg px-4 py-3 text-warn-fg">
          <p id={noteId} className="font-bold">
            <span aria-hidden="true">⚠ </span>
            <UiText t={t} k="voiceCheckText" />
          </p>
          <div className="flex flex-col gap-2 sm:flex-row">
            <PatientButton
              disabled={locked}
              onClick={() => sendText({ confirmVoice: true })}
              className="sm:flex-1"
            >
              <UiText t={t} k="voiceUseThis" center />
            </PatientButton>
            <PatientButton
              tone="secondary"
              disabled={locked}
              onClick={() => {
                discardTranscript()
                setText('')
                setLocalError(null)
                onModeChange('type')
                // The text box is rendered in type mode; focus it once it is there.
                window.setTimeout(() => document.getElementById(inputId)?.focus(), 0)
              }}
              className="sm:flex-1"
            >
              <UiText t={t} k="voiceTypeInstead" center />
            </PatientButton>
          </div>
        </div>
      )}

      {shownError && (
        <div id={errorId}>
          <PatientAlert>{shownError}</PatientAlert>
        </div>
      )}

      <div className="flex flex-wrap gap-3">
        {showTextBox && (
          <PatientButton
            busy={saving}
            disabled={locked}
            onClick={() => sendText()}
            className="min-w-[min(10rem,100%)]"
          >
            <UiText t={t} k={saving ? 'saving' : 'sendAnswer'} center />
          </PatientButton>
        )}
        <div role="group" aria-label={t.otherOptions} className="flex flex-wrap gap-3">
          {(
            [
              ['dont_know', 'dontKnow'],
              ['prefer_not_to_answer', 'preferNot'],
            ] as const
          ).map(([state, label]) => (
            <PatientButton
              key={state}
              tone="quiet"
              aria-pressed={previous?.answer_state === state}
              disabled={locked}
              onClick={() => {
                setLocalError(null)
                discardTranscript()
                onAnswer({ answer_state: state, value: null }, null)
              }}
            >
              <UiText t={t} k={label} center />
            </PatientButton>
          ))}
        </div>
      </div>
    </div>
  )
}

/** Answered follow-ups as chat bubbles, each with a "Change" button (re-posts the same turn). */
export function FollowUpHistory({
  turns,
  language,
  t,
  disabled,
  onEdit,
  asItems = false,
}: {
  turns: InterviewTurn[]
  /** Session language: earlier turns show the stored text in it (default: each turn's own). */
  language?: string
  t: UiStrings
  disabled: boolean
  onEdit: (turnId: string) => void
  /** Render <li> items only (inside an existing conversation list). */
  asItems?: boolean
}) {
  const { lang2, t2 } = useBilingual()
  const items = turns
    .filter((turn) => turn.answer)
    .map((turn) => {
      const answer = turn.answer as TurnAnswer
      const answered = answer.answer_state === 'answered'
      const display = turnDisplay(turn, language ?? turn.language, !!lang2)
      // A chosen option is shown as its label in the language on screen (paired by index).
      const value = answer.value
      const chosen =
        value && 'choice' in value
          ? display.choices.find((choice) =>
              typeof answer.choice_index === 'number'
                ? choice.index === answer.choice_index
                : choice.value === value.choice,
            )
          : undefined
      const answerText = !value
        ? (t.stateLabels[answer.answer_state] ?? answer.answer_state)
        : 'text' in value
          ? value.text
          : (chosen?.label ?? value.choice)
      const turnLang = display.lang
      return (
        <li key={turn.turn_id} className="space-y-2">
          <div className="flex justify-start">
            <p
              lang={turnLang}
              className="max-w-[85%] rounded-2xl rounded-bl-sm border-2 border-border bg-surface-raised px-4 py-3 break-words"
            >
              <Bi other={display.otherQuestion} otherLang={display.otherLang}>
                {display.question}
              </Bi>
            </p>
          </div>
          <div className="flex flex-col items-end gap-1">
            <div
              onClick={disabled ? undefined : () => onEdit(turn.turn_id)}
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
              onClick={() => onEdit(turn.turn_id)}
              aria-label={`${bothLabels(t.change, t2?.change)}: ${display.question}`}
              className="min-h-12 rounded-lg px-3 font-semibold text-brand-700 underline hover:bg-brand-50 disabled:cursor-not-allowed disabled:text-ink-muted"
            >
              <UiText t={t} k="change" center />
            </button>
          </div>
        </li>
      )
    })
  if (items.length === 0) return null
  if (asItems) return <>{items}</>
  return (
    <ol aria-label={t.interviewHistory} lang={language} className="space-y-4">
      {items}
    </ol>
  )
}
