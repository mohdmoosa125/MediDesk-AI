/**
 * Shared patient intake flow used by the kiosk, the patient's phone and staff-assisted intake:
 * language → privacy notice → (voice agreement, when the Facility has voice on) → questions
 * (one per screen, or chat view) → check critical answers → submit.
 *
 * The intake token, every answer, voice transcripts and the chosen view live only in React
 * state here. Nothing is written to localStorage/sessionStorage. The parent drops the token
 * when `onFinished`, `onExpired` or `onInactive` is called, which unmounts this component and
 * discards all state.
 */
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { ApiError } from '../../lib/api'
import {
  FollowUpHistory,
  FollowUpTurn,
  SpeechControls,
  type AnswerMode,
  type InterviewTurn,
  type TurnAnswer,
} from '../interview/FollowUpTurn'
import { turnDisplay } from '../interview/turns'
import { ttsLanguage, useTts, useTtsAvailable } from '../interview/tts'
import { voiceApi } from '../voice/voiceApi'
import { VoiceInput } from '../voice/VoiceInput'
import {
  draftFromAnswer,
  draftToPayload,
  NO_CONFIRMATION_STATES,
  TEXT_LIMITS,
  VOICE_QUESTION_TYPES,
  type Draft,
} from './answers'
import { Bi, SecondaryLanguage, UiText } from './Bilingual'
import { secondaryLanguageFor } from './bilingualText'
import { ChatHistory } from './ChatHistory'
import { ConsentStep } from './ConsentStep'
import { HelpButton } from './HelpButton'
import { intakeApi, isExpired } from './intakeApi'
import { LanguageStep } from './LanguageStep'
import { LanguageSwitch } from './LanguageSwitch'
import { DemoBanner, InfoStrip, PatientAlert, PatientButton } from './PatientUi'
import { QuestionStep } from './QuestionStep'
import { ReviewStep, type CriticalStatus } from './ReviewStep'
import { matchFreeTextRules, matchSafetyRules, nextVisibleId, visibleQuestionIds } from './rules'
import { SafetyInstruction } from './SafetyInstruction'
import { localized, stringsFor } from './strings'
import type {
  FlowOutcome,
  IntakeSessionView,
  InterviewNext,
  Question,
  SafetyInstructionItem,
  SavedAnswer,
} from './types'
import {
  announcedSeconds,
  INACTIVITY_WARNING_SECONDS,
  PHONE_WARNING_SECONDS,
  useInactivity,
} from './useInactivity'
import { VoiceConsentStep } from './VoiceConsentStep'

export type FlowVariant = 'kiosk' | 'phone' | 'staff'

/**
 * How questions are shown. Defaults (lead decision from the v2 research): chat view on the
 * patient's own phone (familiar messaging layout); one question per screen on the kiosk and
 * for staff-assisted intake (lowest reading load, staff read one question at a time). The
 * patient or staff member can switch at any time from the header (React state only).
 */
export type QuestionView = 'single' | 'chat'

function defaultView(variant: FlowVariant, interviewOn: boolean): QuestionView {
  // Kiosk interview: every question is a conversation bubble.
  return variant === 'phone' || interviewOn ? 'chat' : 'single'
}

/** Kiosk AI interview runs only on the kiosk, when the session view says it is on. */
function interviewEnabled(session: IntakeSessionView, variant: FlowVariant): boolean {
  return variant === 'kiosk' && !!session.interview?.enabled
}

/** The chief-complaint question that the AI follow-ups come after. */
function isComplaintQuestion(question: Question): boolean {
  return question.id === 'q_concern' || question.field === 'chief_concern'
}

/** Earlier follow-up turns from the session view (for the history, Review and "Change"). */
function turnsFromSession(session: IntakeSessionView): InterviewTurn[] {
  return (session.interview?.turns ?? []).map((turn) => ({
    turn_id: turn.turn_id,
    seq: turn.seq,
    question: turn.question,
    choices: turn.choices ?? [],
    language: turn.language ?? session.language ?? 'en',
    translation: turn.translation ?? null,
    answer: turn.answer ? { answer_state: turn.answer.answer_state, value: turn.answer.value } : undefined,
  }))
}

/** The interview never waits longer than this for the next question (client side). */
const INTERVIEW_NEXT_TIMEOUT_MS = 10_000

/** After this many failed saves of one follow-up answer, carry on with the fixed questions. */
const MAX_TURN_SAVE_FAILURES = 2

type Phase = 'language' | 'consent' | 'voice_consent' | 'questions' | 'followup' | 'review'

interface Position {
  phase: Phase
  currentId: string | null
}

/** The follow-up turn on screen. */
interface FollowUpState {
  turn: InterviewTurn
  /** First fixed question after the follow-ups (null → review). */
  fallbackNext: string | null
  /** Set when the patient is changing an earlier follow-up answer: where to go back to. */
  resume: { kind: 'position'; position: Position } | { kind: 'followup'; followup: FollowUpState } | null
  failures: number
}

interface PendingSafety {
  items: SafetyInstructionItem[]
  /**
   * After "I understand": stay on this question (save failed), go on (save succeeded), or
   * (kiosk interview, after the complaint) ask the follow-ups first.
   */
  then:
    | { kind: 'stay' }
    | { kind: 'go'; next: string | null }
    | { kind: 'interview'; next: string | null }
    /** Kiosk follow-up answer matched a free-text rule: continue the follow-ups afterwards. */
    | { kind: 'continue'; run: () => void }
}

export interface IntakeFlowProps {
  token: string
  initialSession: IntakeSessionView
  variant: FlowVariant
  /** `sheetToken`: kiosk interview only; the kiosk swaps it for the printed sheet. */
  onFinished: (
    outcome: FlowOutcome,
    language: string,
    sheetToken?: string,
    /** Story 9: second display language (passed only when there is one). */
    otherLanguage?: string,
  ) => void
  /** The server said the session is no longer valid (401 intake_expired). */
  onExpired: () => void
  /** Kiosk only: idle timeout reached; /intake/end has been called. */
  onInactive?: () => void
}

/** Voice is offered only when the Facility has it on and this session has not decided yet. */
function needsVoiceConsent(session: IntakeSessionView): boolean {
  return !!session.voice?.enabled && session.voice.consented === null
}

function startPosition(
  session: IntakeSessionView,
  { skipVoice = false }: { skipVoice?: boolean } = {},
): Position {
  if (session.consent.decision !== 'accepted') return { phase: 'language', currentId: null }
  if (!skipVoice && needsVoiceConsent(session)) return { phase: 'voice_consent', currentId: null }
  const next =
    session.next_question_id ??
    session.visible_question_ids.find((id) => !session.answers[id]) ??
    null
  return next ? { phase: 'questions', currentId: next } : { phase: 'review', currentId: null }
}

export function IntakeFlow({
  token,
  initialSession,
  variant,
  onFinished,
  onExpired,
  onInactive,
}: IntakeFlowProps) {
  const [session, setSession] = useState(initialSession)
  const [language, setLanguage] = useState(initialSession.language ?? 'en')
  const [position, setPosition] = useState(() => startPosition(initialSession))
  const [answers, setAnswers] = useState<Record<string, SavedAnswer>>(initialSession.answers ?? {})
  const [visibleIds, setVisibleIds] = useState<string[]>(initialSession.visible_question_ids ?? [])
  const [drafts, setDrafts] = useState<Record<string, Draft>>({})
  const [confirmed, setConfirmed] = useState<Set<string>>(
    () => new Set(initialSession.confirmed_question_ids ?? []),
  )
  const [busy, setBusy] = useState<
    | null
    | 'language'
    | 'accepted'
    | 'declined'
    | 'voice_accepted'
    | 'voice_declined'
    | 'save'
    | 'submit'
  >(null)
  const [error, setError] = useState<string | null>(null)
  const [safety, setSafety] = useState<PendingSafety | null>(null)
  const [readBack, setReadBack] = useState(false)
  const [view, setView] = useState<QuestionView>(() =>
    defaultView(variant, interviewEnabled(initialSession, variant)),
  )
  /** Microphone starting, recording, or the recording is being turned into text. */
  const [voiceBusy, setVoiceBusy] = useState(false)
  /** Story 9: the last language switch failed (message under the switch). */
  const [switchFailed, setSwitchFailed] = useState(false)
  const currentCardRef = useRef<HTMLDivElement>(null)
  const submitHintId = useId()
  const reviewFollowupsId = useId()

  // Kiosk AI interview: follow-up turns, spoken questions, Speak / Type (React state only).
  const tts = useTts()
  const [followup, setFollowup] = useState<FollowUpState | null>(null)
  const [turns, setTurns] = useState<InterviewTurn[]>(() => turnsFromSession(initialSession))
  const [loadingNext, setLoadingNext] = useState(false)
  /**
   * GET /intake/interview/next requests still open on the server side, including ones the
   * client stopped waiting for after its timeout (the server may still be writing the next
   * follow-up in the old language). The language switch waits for them.
   */
  const [interviewInFlight, setInterviewInFlight] = useState(0)
  const [muted, setMuted] = useState(false)
  const [answerMode, setAnswerMode] = useState<AnswerMode>('speak')
  /** Ignores late interview responses after the patient has moved on. */
  const interviewRequest = useRef(0)
  /** Recording in progress (read by the speak effect without re-running it). */
  const voiceBusyRef = useRef(false)

  const t = stringsFor(language)
  // Owner decision 2026-11-25: the patient sees only the language they chose (no second line in
  // the other language). The other language is offered only as the target of the mid-chat
  // language switch on the kiosk and the phone (staff-assisted stays monolingual).
  const switchTarget =
    variant === 'staff' ? null : secondaryLanguageFor(language, session.other_language)
  const lang2 = null as 'en' | 'hi' | null
  const t2 = null as ReturnType<typeof stringsFor> | null
  const questions = session.questionnaire.questions
  const byId = useMemo(() => new Map(questions.map((q) => [q.id, q])), [questions])
  const staffAssisted = variant === 'staff'
  const interviewOn = interviewEnabled(session, variant)
  const complaintId = questions.find(isComplaintQuestion)?.id ?? null
  const spokenLang = ttsLanguage(language)
  /** The follow-up on screen, read back from `turns` (latest seq and answer). */
  const shownTurn = followup
    ? (turns.find((turn) => turn.turn_id === followup.turn.turn_id) ?? followup.turn)
    : null
  /** What the follow-up shows as primary (session language when stored; story 9). */
  const shownDisplay = shownTurn ? turnDisplay(shownTurn, language, !!lang2) : null
  /** Spoken language of what is on screen: the follow-up's primary text, else the session's. */
  const activeSpokenLang =
    position.phase === 'followup' && shownDisplay ? ttsLanguage(shownDisplay.lang) : spokenLang
  const ttsAvailable = useTtsAvailable(tts, activeSpokenLang)

  // Speech never outlives the screen (unmount = submit, decline, expiry or idle reset).
  useEffect(() => () => tts.cancel(), [tts])

  /**
   * Spoken text of a follow-up: the primary question, then its primary answer choices. Only
   * the primary language is ever spoken (story 9).
   */
  function followupSpokenText(display: ReturnType<typeof turnDisplay>): string {
    const labels = display.choices.map((choice) => choice.label)
    if (labels.length === 0) return display.question
    return `${display.question} ${stringsFor(display.lang).spokenOptions(labels)}`
  }

  function handleVoiceBusy(busy: boolean) {
    voiceBusyRef.current = busy
    setVoiceBusy(busy)
    // Never record the kiosk's own voice.
    if (busy && interviewOn) tts.cancel()
  }

  // Kiosk: the screen resets after its idle timeout. Patient phone: the server closes the form
  // after `phone_idle_minutes` without activity, so the patient is warned first and can say
  // "I am still here" (WCAG 2.2.1 Timing Adjustable). Staff-assisted intake has no client timer.
  const idleSeconds =
    variant === 'kiosk'
      ? Math.max(session.kiosk_timeout_seconds || 90, 30)
      : variant === 'phone'
        ? Math.max((session.phone_idle_minutes || 10) * 60, 2 * PHONE_WARNING_SECONDS)
        : null
  const warnAt = variant === 'phone' ? PHONE_WARNING_SECONDS : INACTIVITY_WARNING_SECONDS
  const {
    secondsLeft,
    reset: resetInactivity,
    lastActivityAt,
  } = useInactivity(idleSeconds, () => {
    tts.cancel()
    interviewRequest.current += 1
    void intakeApi
      .end(token)
      .catch(() => undefined)
      .finally(() => (variant === 'phone' ? onExpired() : onInactive?.()))
  })

  // Speaking involves no touches: keep the idle timer alive while recording.
  useEffect(() => {
    if (!voiceBusy || variant === 'staff') return
    resetInactivity()
    const timer = window.setInterval(resetInactivity, 5000)
    return () => window.clearInterval(timer)
  }, [voiceBusy, variant, resetInactivity])

  // Phone: while the patient is active on the page (reading, typing a long answer) tell the
  // server once a minute, so its idle limit counts from the patient's last touch, not the last
  // saved answer. No activity → no ping → the server's limit still applies.
  useEffect(() => {
    if (variant !== 'phone') return
    let lastPing = Date.now()
    const timer = window.setInterval(() => {
      if (lastActivityAt() <= lastPing) return
      lastPing = Date.now()
      intakeApi.session(token).catch((err: unknown) => {
        if (isExpired(err)) onExpired()
      })
    }, 60_000)
    return () => window.clearInterval(timer)
  }, [variant, token, lastActivityAt, onExpired])

  // Chat view: bring the current question (bottom of the conversation) into view.
  useEffect(() => {
    if (view !== 'chat' || position.phase !== 'questions') return
    const card = currentCardRef.current
    if (!card || typeof card.scrollIntoView !== 'function') return
    const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches
    card.scrollIntoView({ block: 'start', behavior: reduceMotion ? 'auto' : 'smooth' })
  }, [view, position.phase, position.currentId])

  function applySession(next: IntakeSessionView) {
    setSession(next)
    setAnswers(next.answers ?? {})
    setVisibleIds(next.visible_question_ids ?? [])
    setConfirmed(new Set(next.confirmed_question_ids ?? []))
    if (next.interview?.turns) setTurns(turnsFromSession(next))
  }

  /** Returns true when the error ended the session (the parent takes over). */
  function handleExpiry(err: unknown): boolean {
    if (isExpired(err)) {
      onExpired()
      return true
    }
    return false
  }

  function goTo(next: string | null) {
    setError(null)
    setSafety(null)
    setFollowup(null)
    setLoadingNext(false)
    interviewRequest.current += 1
    setPosition(next ? { phase: 'questions', currentId: next } : { phase: 'review', currentId: null })
  }

  /** Show what the interviewer sent next: a follow-up turn, or the fixed questions again. */
  function showNext(next: InterviewNext, fallbackNext: string | null) {
    if (next.kind === 'followup' && next.turn_id && next.question) {
      const turn: InterviewTurn = {
        turn_id: next.turn_id,
        seq: next.seq ?? 0,
        question: next.question,
        choices: next.choices ?? [],
        language: next.language ?? language,
        translation: next.translation ?? null,
      }
      // seq fallback and an earlier answer come from the latest turns (not this closure); the
      // screen reads the turn back from `turns`.
      setTurns((prev) => {
        const known = prev.find((item) => item.turn_id === turn.turn_id)
        const merged: InterviewTurn = {
          ...turn,
          seq: next.seq ?? known?.seq ?? prev.length + 1,
          answer: known?.answer,
        }
        return known
          ? prev.map((item) => (item.turn_id === turn.turn_id ? merged : item))
          : [...prev, merged]
      })
      setError(null)
      setSafety(null)
      setLoadingNext(false)
      setFollowup({ turn, fallbackNext, resume: null, failures: 0 })
      setPosition({ phase: 'followup', currentId: null })
      return
    }
    // Nothing left to ask (server checked every fixed question): the review step.
    if (next.kind === 'done') {
      goTo(null)
      return
    }
    // Never skip a fixed question: carry on right after the complaint.
    goTo(fallbackNext ?? next.next_question_id ?? null)
  }

  /**
   * Ask the server for the next follow-up. Any failure or a slow answer → the next fixed
   * question (the interview never blocks intake).
   */
  async function runFollowups(fallbackNext: string | null) {
    const request = ++interviewRequest.current
    setError(null)
    setSafety(null)
    setFollowup(null)
    setLoadingNext(true)
    setPosition({ phase: 'followup', currentId: null })
    let timer: number | undefined
    try {
      const call = intakeApi.interviewNext(token)
      setInterviewInFlight((count) => count + 1)
      void call
        .catch(() => undefined)
        .finally(() => setInterviewInFlight((count) => Math.max(count - 1, 0)))
      const next = await Promise.race([
        call,
        new Promise<never>((_, reject) => {
          timer = window.setTimeout(
            () => reject(new Error('interview_timeout')),
            INTERVIEW_NEXT_TIMEOUT_MS,
          )
        }),
      ])
      if (request !== interviewRequest.current) return
      showNext(next, fallbackNext)
    } catch (err) {
      if (request !== interviewRequest.current) return
      if (handleExpiry(err)) return
      goTo(fallbackNext)
    } finally {
      window.clearTimeout(timer)
    }
  }

  async function answerFollowup(answer: TurnAnswer, voiceTranscriptId: string | null) {
    if (!followup) return
    const current = followup
    const request = ++interviewRequest.current
    setBusy('save')
    setError(null)
    try {
      const response = await intakeApi.answerTurn(
        token,
        current.turn.turn_id,
        answer.answer_state,
        answer.value,
        voiceTranscriptId,
        answer.choice_index,
      )
      setTurns((prev) =>
        prev.map((item) => (item.turn_id === current.turn.turn_id ? { ...item, answer } : item)),
      )
      // The patient has moved on (Back, idle reset, expiry): the answer is saved, the screen stays.
      if (request !== interviewRequest.current) return
      const carryOn = () => {
        if (current.resume) {
          // A changed earlier answer: back to where the patient was.
          const resume = current.resume
          setSafety(null)
          if (resume.kind === 'followup') {
            setFollowup(resume.followup)
            setPosition({ phase: 'followup', currentId: null })
          } else {
            setFollowup(null)
            setPosition(resume.position)
          }
          return
        }
        if (response?.next) showNext(response.next, current.fallbackNext)
        else void runFollowups(current.fallbackNext)
      }
      // A free-text safety rule matched (deterministic, server side): show the instruction
      // first; "I understand" continues the follow-ups.
      if (response?.safety_instructions && response.safety_instructions.length > 0) {
        setSafety({ items: response.safety_instructions, then: { kind: 'continue', run: carryOn } })
        return
      }
      carryOn()
    } catch (err) {
      if (request !== interviewRequest.current) return
      if (handleExpiry(err)) return
      const failures = current.failures + 1
      if (failures >= MAX_TURN_SAVE_FAILURES) {
        // Never a dead end: continue where the patient would have gone.
        const resume = current.resume
        if (resume?.kind === 'followup') {
          setFollowup(resume.followup)
        } else if (resume?.kind === 'position') {
          setFollowup(null)
          setPosition(resume.position)
        } else {
          goTo(current.fallbackNext)
        }
      } else {
        setFollowup({ ...current, failures })
        setError(t.interviewSaveFailed)
      }
      // The server could not evaluate the free-text safety rules: evaluate them here so the
      // patient still sees the instruction, and flag the session for staff help (best effort).
      const given = answer.answer_state === 'answered' ? answer.value : null
      const text = given ? ('text' in given ? given.text : given.choice) : null
      const local = matchFreeTextRules(session.safety_rules ?? [], text)
      if (local.length > 0) {
        setSafety({ items: local, then: { kind: 'stay' } })
        void intakeApi.help(token).catch(() => undefined)
      }
    } finally {
      setBusy(null)
    }
  }

  /** "Change" on an earlier follow-up answer: show that turn again, then come back here. */
  function editTurn(turnId: string) {
    const turn = turns.find((item) => item.turn_id === turnId)
    if (!turn) return
    const resume: FollowUpState['resume'] =
      position.phase === 'followup' && followup
        ? { kind: 'followup', followup }
        : { kind: 'position', position }
    const fallbackNext =
      followup?.fallbackNext ??
      (complaintId ? nextVisibleId(visibleIds, complaintId) : null)
    setError(null)
    setSafety(null)
    setLoadingNext(false)
    interviewRequest.current += 1
    setFollowup({ turn, fallbackNext, resume, failures: 0 })
    setPosition({ phase: 'followup', currentId: null })
  }

  async function chooseLanguage(code: string) {
    setBusy('language')
    setError(null)
    try {
      const view = await intakeApi.language(token, code)
      setSession(view)
      setLanguage(code)
      setPosition({ phase: 'consent', currentId: null })
    } catch (err) {
      if (handleExpiry(err)) return
      setError(stringsFor(code).submitFailed)
    } finally {
      setBusy(null)
    }
  }

  /**
   * Story 9: switch the display language at any time after the language step. The step, every
   * answer, drafts and the follow-up on screen stay; only the texts swap. Nothing is spoken
   * again by itself — Repeat speaks the new primary language.
   */
  async function switchLanguage(code: string) {
    if (code === language || switchLocked) return
    setBusy('language')
    setSwitchFailed(false)
    try {
      const next = await intakeApi.language(token, code)
      tts.cancel()
      setSession(next)
      if (next.interview?.turns) setTurns(turnsFromSession(next))
      setLanguage(next.language ?? code)
    } catch (err) {
      if (handleExpiry(err)) return
      setSwitchFailed(true)
    } finally {
      setBusy(null)
    }
  }

  /** `onFinished`, with the second display language only when there is one. */
  function finish(outcome: FlowOutcome, sheetToken?: string) {
    if (lang2) onFinished(outcome, language, sheetToken, lang2)
    else if (sheetToken) onFinished(outcome, language, sheetToken)
    else onFinished(outcome, language)
  }

  async function decide(decision: 'accepted' | 'declined') {
    setBusy(decision)
    setError(null)
    try {
      const result = await intakeApi.consent(token, decision, language)
      if (decision === 'declined' || ('status' in result && result.status === 'declined')) {
        finish('declined')
        return
      }
      const next = result as IntakeSessionView
      applySession(next)
      setPosition(startPosition({ ...next, consent: { ...next.consent, decision: 'accepted' } }))
    } catch (err) {
      if (handleExpiry(err)) return
      setError(t.submitFailed)
    } finally {
      setBusy(null)
    }
  }

  async function decideVoice(decision: 'accepted' | 'declined') {
    setBusy(decision === 'accepted' ? 'voice_accepted' : 'voice_declined')
    setError(null)
    try {
      const next = await intakeApi.voiceConsent(token, decision)
      applySession(next)
      setPosition(startPosition(next, { skipVoice: true }))
    } catch (err) {
      if (handleExpiry(err)) return
      if (decision === 'declined') {
        // Voice must never block intake: carry on with typing even if the choice was not saved.
        setSession((prev) =>
          prev.voice ? { ...prev, voice: { ...prev.voice, consented: false } } : prev,
        )
        setPosition(startPosition(session, { skipVoice: true }))
      } else {
        setError(t.voiceConsentFailed)
      }
    } finally {
      setBusy(null)
    }
  }

  const current = position.currentId ? byId.get(position.currentId) : undefined
  const currentDraft = current ? (drafts[current.id] ?? draftFromAnswer(current, answers[current.id])) : null

  async function saveAndNext({ confirmVoice = false }: { confirmVoice?: boolean } = {}) {
    if (!current || !currentDraft) return
    const payload = draftToPayload(current, currentDraft, t)
    if (!payload.ok) {
      setError(payload.message)
      return
    }
    // Only a typed-out text answer can carry the transcript it started from.
    const voiceTranscriptId =
      payload.answer_state === 'answered' && VOICE_QUESTION_TYPES.has(current.type)
        ? currentDraft.voiceTranscriptId
        : null
    if (voiceTranscriptId && !currentDraft.voiceConfirmed && !confirmVoice) {
      // A transcript stays a draft until the speaker confirms it.
      setError(t.voiceConfirmFirst)
      return
    }
    if (voiceTranscriptId && confirmVoice) {
      const questionId = current.id
      const confirmedDraft = { ...currentDraft, voiceConfirmed: true }
      setDrafts((prev) => ({ ...prev, [questionId]: confirmedDraft }))
    }
    setBusy('save')
    setError(null)
    try {
      const response = await intakeApi.saveAnswer(
        token,
        current.id,
        payload.answer_state,
        payload.value,
        voiceTranscriptId,
      )
      if (currentDraft.voiceTranscriptId) {
        // The transcript is now used by this answer; a later re-save is a typed correction.
        const questionId = current.id
        setDrafts((prev) =>
          prev[questionId]
            ? {
                ...prev,
                [questionId]: { ...prev[questionId], voiceTranscriptId: null, voiceConfirmed: false },
              }
            : prev,
        )
      }
      const saved: SavedAnswer = {
        answer_id: response.answer_id,
        answer_state: payload.answer_state,
        value: payload.value,
      }
      const nextAnswers = { ...answers, [current.id]: saved }
      const nextVisible =
        response.visible_question_ids ?? visibleQuestionIds(questions, nextAnswers)
      setAnswers(nextAnswers)
      setVisibleIds(nextVisible)
      if (current.critical) {
        // A changed critical answer must be confirmed again.
        setConfirmed((prev) => {
          const copy = new Set(prev)
          copy.delete(current.id)
          return copy
        })
      }
      const next = nextVisibleId(nextVisible, current.id)
      // Kiosk interview: AI follow-ups come right after the chief complaint.
      // Not once the server has stopped or finished the follow-ups for this session.
      const askFollowups =
        interviewOn &&
        !session.interview?.stopped &&
        !session.interview?.done &&
        isComplaintQuestion(current)
      if (response.safety_instructions && response.safety_instructions.length > 0) {
        setSafety({
          items: response.safety_instructions,
          then: askFollowups ? { kind: 'interview', next } : { kind: 'go', next },
        })
      } else if (askFollowups) {
        void runFollowups(next)
      } else {
        goTo(next)
      }
    } catch (err) {
      if (handleExpiry(err)) return
      setError(t.saveFailed)
      // The server could not evaluate the safety rules: evaluate them here so the patient
      // still sees the instruction.
      const local = matchSafetyRules(
        session.safety_rules ?? [],
        current.id,
        payload.answer_state,
        payload.value,
        current.type,
      )
      if (local.length > 0) {
        setSafety({ items: local, then: { kind: 'stay' } })
        // The server raised no alert for this answer; at least flag the session for staff help
        // (best effort — it may fail for the same reason the save did).
        void intakeApi.help(token).catch(() => undefined)
      }
    } finally {
      setBusy(null)
    }
  }

  /**
   * A transcript becomes an editable, unconfirmed draft in the text box. After "Say again" it
   * replaces the earlier transcript; otherwise it is added after anything already typed.
   */
  function applyTranscript(question: Question, transcript: { transcriptId: string; text: string }) {
    setError(null)
    setDrafts((prev) => {
      const base = prev[question.id] ?? draftFromAnswer(question, answers[question.id])
      const spoken = transcript.text.trim()
      const combined =
        base.voiceTranscriptId || base.mode !== 'value' || !base.text.trim()
          ? spoken
          : `${base.text.trimEnd()} ${spoken}`
      const max = TEXT_LIMITS[question.type] ?? 4000
      return {
        ...prev,
        [question.id]: {
          ...base,
          mode: 'value',
          text: combined.slice(0, max),
          voiceTranscriptId: transcript.transcriptId,
          voiceConfirmed: false,
        },
      }
    })
  }

  /** "Type instead": drop the transcript and its text; the speaker types the answer. */
  function typeInstead(question: Question) {
    const base = drafts[question.id] ?? draftFromAnswer(question, answers[question.id])
    if (base.voiceTranscriptId) {
      void voiceApi.intakeDiscard(token, base.voiceTranscriptId).catch(() => undefined)
    }
    setError(null)
    setDrafts((prev) => ({
      ...prev,
      [question.id]: { ...base, mode: 'value', text: '', voiceTranscriptId: null, voiceConfirmed: false },
    }))
  }

  function acknowledgeSafety() {
    if (!safety) return
    if (safety.then.kind === 'go') goTo(safety.then.next)
    else if (safety.then.kind === 'interview') void runFollowups(safety.then.next)
    else if (safety.then.kind === 'continue') safety.then.run()
    else setSafety(null)
  }

  function goBack() {
    setError(null)
    setSafety(null)
    if (position.phase === 'followup') {
      const resume = followup?.resume
      setLoadingNext(false)
      interviewRequest.current += 1
      if (resume?.kind === 'followup') {
        setFollowup(resume.followup)
        return
      }
      setFollowup(null)
      // Always land on a real screen: where the patient came from, the complaint, or the first
      // visible question (review when there is none).
      const fallback = complaintId ?? visibleIds[0] ?? null
      if (resume?.kind === 'position') setPosition(resume.position)
      else if (fallback) setPosition({ phase: 'questions', currentId: fallback })
      else setPosition({ phase: 'review', currentId: null })
      return
    }
    if (position.phase === 'review') {
      const last = visibleIds[visibleIds.length - 1]
      if (last) setPosition({ phase: 'questions', currentId: last })
      return
    }
    if (!current) return
    const index = visibleIds.indexOf(current.id)
    if (index > 0) setPosition({ phase: 'questions', currentId: visibleIds[index - 1] })
  }

  const critical = visibleIds
    .map((id) => byId.get(id))
    .filter((q): q is Question => !!q && !!q.critical)

  function statusOf(question: Question): CriticalStatus {
    const answer = answers[question.id]
    if (!answer || answer.answer_state === 'not_reached') return 'missing'
    if (NO_CONFIRMATION_STATES.has(answer.answer_state)) return 'no_confirmation'
    return 'confirmable'
  }

  const allCriticalReady = critical.every((q) => {
    const status = statusOf(q)
    return status === 'no_confirmation' || (status === 'confirmable' && confirmed.has(q.id))
  })
  const canSubmit = allCriticalReady && (!staffAssisted || readBack)

  async function submit() {
    if (!canSubmit) {
      setError(t.confirmRequired)
      return
    }
    setBusy('submit')
    setError(null)
    try {
      const toConfirm = critical.filter((q) => statusOf(q) === 'confirmable').map((q) => q.id)
      if (toConfirm.length > 0) await intakeApi.confirm(token, toConfirm)
      const result = await intakeApi.submit(token, staffAssisted && readBack)
      finish('submitted', result.sheet_token || undefined)
    } catch (err) {
      if (handleExpiry(err)) return
      setError(
        err instanceof ApiError && err.code === 'confirmation_required'
          ? t.confirmRequired
          : t.submitFailed,
      )
    } finally {
      setBusy(null)
    }
  }

  // Kiosk interview: speak each new question (never the patient's answer). A new question,
  // Mute, a safety step or leaving the screen cancels whatever is being spoken.
  const spoken: { key: string; text: string; lang: string } | null = !interviewOn || safety
    ? null
    : position.phase === 'followup' && followup && shownDisplay
      ? {
          key: `turn:${followup.turn.turn_id}`,
          text: followupSpokenText(shownDisplay),
          lang: ttsLanguage(shownDisplay.lang),
        }
      : position.phase === 'questions' && current
        ? { key: `q:${current.id}`, text: localized(current.text, language), lang: spokenLang }
        : null
  const spokenKey = spoken?.key ?? null
  /** Key last spoken by itself: a language switch or voices loading late never re-speak it. */
  const lastAutoSpokenKey = useRef<string | null>(null)
  /** Latest text to speak; a language switch updates it without speaking again by itself. */
  const spokenRef = useRef(spoken)
  useEffect(() => {
    spokenRef.current = spoken
  })
  useEffect(() => {
    // Not while the patient is recording (ref: the end of a recording must not re-speak).
    // ttsAvailable is a dependency so the question is spoken once late-loading voices arrive.
    // Only a new question is spoken by itself; Repeat speaks on request (in the current language).
    const item = spokenRef.current
    if (!spokenKey) {
      // Nothing to speak (safety step, review…): the question is new again when it comes back.
      lastAutoSpokenKey.current = null
      return
    }
    if (item && !muted && ttsAvailable && !voiceBusyRef.current) {
      if (lastAutoSpokenKey.current !== spokenKey) {
        lastAutoSpokenKey.current = spokenKey
        tts.speak(item.text, item.lang)
      }
    }
    return () => tts.cancel()
  }, [spokenKey, muted, ttsAvailable, tts])

  const speechControls = spoken ? (
    <SpeechControls
      language={language}
      t={t}
      muted={muted}
      available={ttsAvailable}
      noticeLanguage={position.phase === 'followup' && shownDisplay ? shownDisplay.lang : undefined}
      onRepeat={() => {
        if (!muted && !voiceBusy) tts.speak(spoken.text, spoken.lang)
      }}
      onToggleMute={() => {
        if (!muted) tts.cancel()
        setMuted(!muted)
      }}
    />
  ) : null

  const rootText = variant === 'kiosk' ? 'text-2xl' : 'text-lg'
  const showWarning = secondsLeft !== null && secondsLeft <= warnAt
  const questionIndex = current ? visibleIds.indexOf(current.id) : -1
  /** Same rule as the Back button: no moving away while saving, recording or on a safety step. */
  const navigationLocked = busy !== null || !!safety || voiceBusy
  const voiceOn =
    !!current &&
    !!session.voice?.enabled &&
    session.voice.consented === true &&
    VOICE_QUESTION_TYPES.has(current.type)

  const questionStep =
    current && currentDraft ? (
      <QuestionStep
        key={current.id}
        question={current}
        draft={currentDraft}
        language={language}
        t={t}
        error={error}
        onDraftChange={(draft) => {
          setError(null)
          setDrafts((prev) => ({ ...prev, [current.id]: draft }))
        }}
        voice={
          voiceOn ? (
            <VoiceInput
              target={{ kind: 'intake', token, questionId: current.id, language }}
              maxSeconds={session.voice?.max_seconds || undefined}
              disabled={busy !== null || !!safety}
              lang={language === 'hi' ? 'hi' : 'en'}
              onTranscript={(transcript) => applyTranscript(current, transcript)}
              onBusyChange={handleVoiceBusy}
            />
          ) : undefined
        }
        voiceActions={{
          onUseThis: () => void saveAndNext({ confirmVoice: true }),
          onTypeInstead: () => typeInstead(current),
          disabled: busy !== null || !!safety || voiceBusy,
        }}
      />
    ) : null

  const chatEntries =
    view === 'chat' && questionIndex > 0
      ? visibleIds.slice(0, questionIndex).flatMap((id) => {
          const question = byId.get(id)
          return question ? [{ question, answer: answers[id] }] : []
        })
      : []

  // Kiosk and phone are whole pages: banner + main landmarks. Staff-assisted intake sits inside
  // the staff page's <main>, so it uses plain containers.
  const Banner = staffAssisted ? 'div' : 'header'
  const Main = staffAssisted ? 'div' : 'main'

  /** No switch while saving, recording, or while a follow-up is being asked for (F1). */
  const switchLocked = busy !== null || voiceBusy || loadingNext || interviewInFlight > 0
  const canSwitchLanguage =
    !!switchTarget &&
    (position.phase === 'questions' || position.phase === 'followup' || position.phase === 'review')

  return (
    // The patient's language for every scripted text (WCAG 3.1.1/3.1.2: Hindi read as Hindi).
    <SecondaryLanguage value={lang2}>
    <div className={`min-h-full ${rootText}`} lang={language}>
      <Banner>
        {session.demo_mode && (
          <DemoBanner>
            <UiText t={t} k="demoBanner" center />
          </DemoBanner>
        )}
        {staffAssisted && (
          <div
            lang="en"
            className="bg-info-fg px-4 py-2 text-center text-[0.85em] font-semibold text-white"
          >
            {stringsFor('en').staffAssistedBanner}
          </div>
        )}
        <div className="mx-auto max-w-3xl px-4 pt-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="text-[0.8em] text-ink-muted">
              <p className="font-semibold text-ink">{session.facility_name}</p>
              <p>{session.department_name}</p>
            </div>
            {canSwitchLanguage && switchTarget && (
              <div className="space-y-1">
                <LanguageSwitch
                  language={language}
                  other={switchTarget}
                  disabled={switchLocked}
                  onSwitch={(code) => void switchLanguage(code)}
                />
                {switchFailed && (
                  <p role="alert" className="text-[0.75em] font-semibold text-danger-fg">
                    <UiText t={t} k="languageSwitchFailed" />
                  </p>
                )}
              </div>
            )}
            <HelpButton
              token={token}
              t={t}
              onExpired={onExpired}
              secondary={t2}
              secondaryLang={lang2 ?? undefined}
            />
            {position.phase === 'questions' && (
              <div role="group" aria-label={t.viewChoice} className="flex w-full flex-wrap gap-2">
                <PatientButton
                  tone="quiet"
                  aria-pressed={view === 'single'}
                  disabled={voiceBusy}
                  onClick={() => setView('single')}
                >
                  <UiText t={t} k="singleView" center />
                </PatientButton>
                <PatientButton
                  tone="quiet"
                  aria-pressed={view === 'chat'}
                  disabled={voiceBusy}
                  onClick={() => setView('chat')}
                >
                  <UiText t={t} k="chatView" center />
                </PatientButton>
              </div>
            )}
          </div>
        </div>
      </Banner>
      <Main className="mx-auto max-w-3xl space-y-5 px-4 py-5">

        {showWarning && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border-2 border-warn-fg bg-warn-bg px-4 py-3 text-warn-fg">
            {/* The visible countdown changes every second; screen readers hear it only at a few
                steps (alert below), so the announcement does not talk over the patient. */}
            <p aria-hidden="true" className="font-semibold">
              <Bi other={t2?.timeoutWarning(secondsLeft ?? 0)}>{t.timeoutWarning(secondsLeft ?? 0)}</Bi>
            </p>
            <p role="alert" className="sr-only">
              {t.timeoutWarning(announcedSeconds(secondsLeft ?? 0, warnAt))}
            </p>
            <PatientButton onClick={resetInactivity}>
              <UiText t={t} k="stillHere" center />
            </PatientButton>
          </div>
        )}

        {session.questionnaire.is_sample &&
          (position.phase === 'questions' || position.phase === 'review') && (
            <InfoStrip tone="warn">
              <UiText t={t} k="sampleQuestionnaire" />
            </InfoStrip>
          )}

        {position.phase === 'language' && (
          <LanguageStep
            languages={session.languages}
            displayName={session.patient.display_name}
            tokenNumber={session.patient.token_number}
            busy={busy === 'language'}
            onChoose={(code) => void chooseLanguage(code)}
          />
        )}

        {position.phase === 'consent' && (
          <ConsentStep
            notice={session.consent.notice}
            language={language}
            t={t}
            busy={busy === 'accepted' || busy === 'declined' ? busy : null}
            onDecide={(decision) => void decide(decision)}
          />
        )}

        {position.phase === 'voice_consent' && (
          <VoiceConsentStep
            t={t}
            retainAudio={!!session.voice?.retain_audio}
            staffAssisted={staffAssisted}
            busy={
              busy === 'voice_accepted' ? 'accepted' : busy === 'voice_declined' ? 'declined' : null
            }
            onDecide={(decision) => void decideVoice(decision)}
          />
        )}

        {position.phase === 'questions' && current && currentDraft && (
          <div className="space-y-5">
            <Progress
              current={questionIndex + 1}
              total={visibleIds.length}
              label={t.progress(questionIndex + 1, visibleIds.length)}
              otherLabel={t2?.progress(questionIndex + 1, visibleIds.length)}
            />
            {view === 'chat' && (
              <p className="rounded-lg border border-info-fg/30 bg-info-bg px-4 py-2 text-[0.8em] font-semibold text-info-fg">
                <UiText t={t} k="chatNotADoctor" />
              </p>
            )}
            {view === 'chat' && (
              <ChatHistory
                entries={chatEntries}
                language={language}
                t={t}
                disabled={navigationLocked}
                onEdit={(id) => goTo(id)}
                renderAfter={
                  interviewOn
                    ? (id) =>
                        id === complaintId ? (
                          <FollowUpHistory
                            turns={turns}
                            language={language}
                            t={t}
                            disabled={navigationLocked}
                            onEdit={editTurn}
                            asItems
                          />
                        ) : null
                    : undefined
                }
              />
            )}
            {speechControls}
            {safety && (
              <SafetyInstruction
                items={safety.items}
                language={language}
                t={t}
                onAcknowledge={acknowledgeSafety}
              />
            )}
            {view === 'chat' ? (
              <div
                ref={currentCardRef}
                lang={language}
                className="scroll-mt-4 rounded-2xl border-2 border-brand-600 bg-surface-raised p-4"
              >
                {questionStep}
              </div>
            ) : (
              questionStep
            )}
            <p className="rounded-lg bg-surface px-4 py-2 font-semibold text-danger-fg">
              <UiText t={t} k="unwellLine" />
            </p>
          </div>
        )}

        {position.phase === 'followup' && (
          <div className="space-y-5">
            <p className="text-[0.8em] font-medium text-ink-muted">
              {shownTurn ? (
                <Bi other={t2?.interviewProgress(shownTurn.seq)}>
                  {t.interviewProgress(shownTurn.seq)}
                </Bi>
              ) : (
                <UiText t={t} k="interviewLabel" />
              )}
            </p>
            <FollowUpHistory
              turns={turns.filter((turn) => turn.turn_id !== followup?.turn.turn_id)}
              language={language}
              t={t}
              disabled={navigationLocked || loadingNext}
              onEdit={editTurn}
            />
            {loadingNext || !followup ? (
              <p role="status" className="font-semibold text-ink-muted">
                <UiText t={t} k="interviewLoading" />
              </p>
            ) : (
              <FollowUpTurn
                key={followup.turn.turn_id}
                turn={shownTurn ?? followup.turn}
                language={language}
                t={t}
                token={token}
                speech={speechControls}
                voiceAllowed={!!session.voice?.enabled && session.voice.consented === true}
                mode={answerMode}
                onModeChange={setAnswerMode}
                maxSeconds={session.voice?.max_seconds || undefined}
                disabled={busy !== null || !!safety}
                saving={busy === 'save'}
                error={error}
                onVoiceBusyChange={handleVoiceBusy}
                onAnswer={(answer, transcriptId) => void answerFollowup(answer, transcriptId)}
              />
            )}
            {safety && (
              <SafetyInstruction
                items={safety.items}
                language={language}
                t={t}
                onAcknowledge={acknowledgeSafety}
              />
            )}
            <p className="rounded-lg bg-surface px-4 py-2 font-semibold text-danger-fg">
              <UiText t={t} k="unwellLine" />
            </p>
          </div>
        )}

        {position.phase === 'review' && (
          <ReviewStep
            critical={critical}
            answers={answers}
            confirmed={confirmed}
            language={language}
            t={t}
            statusOf={statusOf}
            onToggleConfirm={(id, checked) => {
              setError(null)
              setConfirmed((prev) => {
                const copy = new Set(prev)
                if (checked) copy.add(id)
                else copy.delete(id)
                return copy
              })
            }}
            onChange={(id) => goTo(id)}
            staffAssisted={staffAssisted}
            readBack={readBack}
            onReadBackChange={setReadBack}
          />
        )}

        {position.phase === 'review' && interviewOn && turns.some((turn) => turn.answer) && (
          <section aria-labelledby={reviewFollowupsId} className="space-y-3">
            <h2 id={reviewFollowupsId} className="text-[1.1em] font-semibold">
              <UiText t={t} k="reviewFollowups" />
            </h2>
            <FollowUpHistory
              turns={turns}
              language={language}
              t={t}
              disabled={navigationLocked}
              onEdit={editTurn}
            />
          </section>
        )}

        {position.phase === 'review' && !canSubmit && !error && (
          <p id={submitHintId} className="text-[0.9em] text-ink-muted">
            {allCriticalReady ? (
              <span lang="en">Tick the read-back box above before submitting.</span>
            ) : (
              <UiText t={t} k="confirmRequired" />
            )}
          </p>
        )}

        {/* On a question the error is shown next to the answer (inside QuestionStep). */}
        {error && position.phase !== 'questions' && position.phase !== 'followup' && (
          <PatientAlert>{error}</PatientAlert>
        )}

        {position.phase === 'followup' && (
          <nav aria-label={t.formNavigation} className="flex flex-wrap items-center gap-3 pt-2">
            <PatientButton tone="secondary" onClick={goBack} disabled={navigationLocked}>
              <span aria-hidden="true">←</span> <UiText t={t} k="back" center />
            </PatientButton>
          </nav>
        )}

        {(position.phase === 'questions' || position.phase === 'review') && (
          <nav
            aria-label={t.formNavigation}
            className="flex flex-wrap items-center justify-between gap-3 pt-2"
          >
            <PatientButton
              tone="secondary"
              onClick={goBack}
              disabled={navigationLocked || (position.phase === 'questions' && questionIndex <= 0)}
            >
              <span aria-hidden="true">←</span> <UiText t={t} k="back" center />
            </PatientButton>
            {position.phase === 'questions' ? (
              <PatientButton
                onClick={() => void saveAndNext()}
                busy={busy === 'save'}
                disabled={!!safety || voiceBusy}
                className="min-w-[min(10rem,100%)]"
              >
                {busy === 'save' ? (
                  <UiText t={t} k="saving" center />
                ) : (
                  <>
                    <UiText t={t} k="next" center /> <span aria-hidden="true">→</span>
                  </>
                )}
              </PatientButton>
            ) : (
              <PatientButton
                onClick={() => void submit()}
                busy={busy === 'submit'}
                disabled={!canSubmit}
                aria-describedby={!canSubmit && !error ? submitHintId : undefined}
                className="min-w-[min(10rem,100%)]"
              >
                <UiText t={t} k="submit" center />
              </PatientButton>
            )}
          </nav>
        )}
      </Main>
    </div>
    </SecondaryLanguage>
  )
}

function Progress({
  current,
  total,
  label,
  otherLabel,
}: {
  current: number
  total: number
  label: string
  otherLabel?: string | null
}) {
  const percent = total > 0 ? Math.round((current / total) * 100) : 0
  return (
    <div className="space-y-1">
      <p className="text-[0.8em] font-medium text-ink-muted">
        <Bi other={otherLabel}>{label}</Bi>
      </p>
      <div
        role="progressbar"
        aria-label={label}
        aria-valuemin={1}
        aria-valuemax={Math.max(total, 1)}
        aria-valuenow={current}
        className="h-3 w-full overflow-hidden rounded-full bg-border"
      >
        <div className="h-full rounded-full bg-brand-600" style={{ width: `${percent}%` }} />
      </div>
    </div>
  )
}
