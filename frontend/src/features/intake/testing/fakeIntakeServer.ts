/**
 * Test-only fake of the patient-intake API (contract BE-B), driven through a mocked fetch.
 * The questionnaire mirrors backend/app/services/sample_content.py (sample, English + Hindi),
 * plus three extra questions so every question type is covered.
 */
import { vi } from 'vitest'
import { matchFreeTextRules, matchSafetyRules, visibleQuestionIds } from '../rules'
import type { IntakeSessionView, Question, SafetyRuleDef, SavedAnswer } from '../types'

export const QUESTIONS: Question[] = [
  {
    id: 'q_urgent',
    type: 'multi_choice',
    screening: true,
    text: {
      en: 'Do you have any of these right now?',
      hi: 'क्या आपको अभी इनमें से कोई परेशानी है?',
    },
    options: [
      { value: 'chest_pain', label: { en: 'Chest pain', hi: 'सीने में दर्द' } },
      { value: 'breathing', label: { en: 'Difficulty breathing', hi: 'साँस लेने में तकलीफ़' } },
      { value: 'none', label: { en: 'None of these', hi: 'इनमें से कोई नहीं' } },
    ],
    required: true,
    critical: false,
    field: null,
    show_if: null,
  },
  {
    id: 'q_concern',
    type: 'long_text',
    text: {
      en: 'What is the main problem that brought you here today? Please use your own words.',
      hi: 'आज आप किस मुख्य परेशानी के लिए आए हैं? कृपया अपने शब्दों में बताएँ।',
    },
    required: true,
    critical: false,
    field: 'chief_concern',
    show_if: null,
  },
  {
    id: 'q_onset',
    type: 'duration',
    text: { en: 'How long have you had this problem?', hi: 'यह परेशानी आपको कब से है?' },
    units: ['hours', 'days', 'weeks', 'months', 'years'],
    required: true,
    critical: false,
    field: 'onset_and_duration',
    show_if: null,
  },
  {
    id: 'q_change',
    type: 'single_choice',
    text: {
      en: 'Since it started, is it getting better, worse, or staying the same?',
      hi: 'शुरू होने के बाद से यह बेहतर हो रहा है, बदतर हो रहा है, या वैसा ही है?',
    },
    options: [
      { value: 'better', label: { en: 'Getting better', hi: 'बेहतर हो रहा है' } },
      { value: 'worse', label: { en: 'Getting worse', hi: 'बदतर हो रहा है' } },
      { value: 'same', label: { en: 'About the same', hi: 'लगभग वैसा ही है' } },
    ],
    required: false,
    critical: false,
    field: 'change_over_time',
    show_if: null,
  },
  {
    id: 'q_meds_any',
    type: 'yes_no_unknown',
    text: {
      en: 'Do you take any medicines regularly, or have you taken any recently?',
      hi: 'क्या आप कोई दवा नियमित रूप से लेते हैं, या हाल में कोई दवा ली है?',
    },
    required: true,
    critical: true,
    field: null,
    show_if: null,
  },
  {
    id: 'q_meds',
    type: 'long_text',
    text: {
      en: 'Which medicines? Write the names as they appear on the strip or bottle, if you can.',
      hi: 'कौन सी दवाएँ? हो सके तो पत्ते या शीशी पर लिखे नाम लिखें।',
    },
    required: true,
    critical: true,
    field: 'medications',
    show_if: { question_id: 'q_meds_any', op: 'is_yes', value: null },
  },
  {
    id: 'q_allergy_any',
    type: 'yes_no_unknown',
    text: {
      en: 'Are you allergic to any medicine, food or anything else?',
      hi: 'क्या आपको किसी दवा, खाने या किसी और चीज़ से एलर्जी है?',
    },
    required: true,
    critical: true,
    field: null,
    show_if: null,
  },
  {
    id: 'q_weight',
    type: 'number',
    text: { en: 'What is your weight?', hi: 'आपका वज़न कितना है?' },
    unit: 'kg',
    required: false,
    critical: false,
    field: 'other',
    show_if: null,
  },
  {
    id: 'q_last_visit',
    type: 'date',
    text: { en: 'When did you last see a doctor?', hi: 'आपने पिछली बार डॉक्टर को कब दिखाया था?' },
    required: false,
    critical: false,
    field: 'other',
    show_if: null,
  },
  {
    id: 'q_other',
    type: 'short_text',
    text: {
      en: 'Is there anything else you want the doctor to know?',
      hi: 'क्या आप डॉक्टर को कुछ और बताना चाहते हैं?',
    },
    required: false,
    critical: false,
    field: 'other',
    show_if: null,
  },
]

export const SAFETY_RULES: SafetyRuleDef[] = [
  {
    rule_id: 'rule-chest',
    condition: { question_id: 'q_urgent', op: 'includes', value: 'chest_pain' },
    patient_instruction: {
      en: 'Please go to the nursing station now, or tell any staff member near you.',
      hi: 'कृपया अभी नर्सिंग स्टेशन पर जाएँ, या पास के किसी भी स्टाफ़ सदस्य को बताएँ।',
    },
    is_placeholder: true,
  },
]

export const NOTICE_EN =
  'SAMPLE NOTICE — must be replaced by the hospital’s reviewed text.\n\nThis hospital uses MediDesk AI to collect information about your visit.'

/** Answers that complete every question up to (not including) q_other, with no meds/allergy. */
export const ANSWERED_UP_TO_OTHER: Record<string, SavedAnswer> = {
  q_urgent: { answer_id: 'a1', answer_state: 'answered', value: { choices: ['none'] } },
  q_concern: { answer_id: 'a2', answer_state: 'answered', value: { text: 'Pain in knee' } },
  q_onset: { answer_id: 'a3', answer_state: 'answered', value: { amount: 3, unit: 'days' } },
  q_change: { answer_id: 'a4', answer_state: 'answered', value: { choice: 'same' } },
  q_meds_any: { answer_id: 'a5', answer_state: 'answered', value: { choice: 'no' } },
  q_allergy_any: { answer_id: 'a6', answer_state: 'dont_know', value: null },
  q_weight: { answer_id: 'a7', answer_state: 'not_applicable', value: null },
  q_last_visit: { answer_id: 'a8', answer_state: 'not_applicable', value: null },
}

export interface RecordedCall {
  method: string
  path: string
  /** Query string including the leading "?" ('' when none). */
  query: string
  /** Parsed JSON, or the raw Blob for binary (audio) uploads. */
  body: unknown
  token: string | null
  contentType: string | null
}

export const MOCK_TRANSCRIPT_EN = 'This is a mock transcript of the recorded answer.'
export const MOCK_TRANSCRIPT_HI = 'यह रिकॉर्ड किए गए उत्तर का नमूना पाठ है।'

export interface FakeServerOptions {
  consent?: 'accepted' | null
  answers?: Record<string, SavedAnswer>
  startError?: { status: number; code: string; message: string }
  kioskTimeoutSeconds?: number
  demoMode?: boolean
  /** Server returns safety instructions on matching answers (default true). */
  serverSafety?: boolean
  /** v2 voice block of the session view (omitted = server without voice). */
  voice?: { enabled: boolean; consented: boolean | null; retain_audio?: boolean; max_seconds?: number }
  /** Kiosk AI interview block of the session view (omitted = server without the interview). */
  interview?: { enabled: boolean; cap?: number }
  /** Follow-up questions the fake interviewer asks, in order (default: three English ones). */
  followups?: FakeFollowup[]
  /** Safety rules of the session view and answer saves (default SAFETY_RULES). */
  safetyRules?: SafetyRuleDef[]
  /** Interview block flags as the server would send them. */
  interviewStopped?: boolean
  interviewDone?: boolean
  /** Kiosk interview: submit returns this sheet token and POST /intake/sheet serves a PDF. */
  sheetToken?: string
  /** POST /intake/sheet answers 410 (sheet_unavailable). */
  sheetFails?: boolean
  /** POST /intake/sheet answers only after this many (fake-timer) milliseconds. */
  sheetDelayMs?: number
  /**
   * Story 9: the Facility offers both `en` and `hi`, so the session view carries
   * `other_language` (the language not chosen). Default false: monolingual (null).
   */
  bilingual?: boolean
}

export interface FakeFollowup {
  question: string
  choices?: string[]
  language?: string
  /** Story 9: the interviewer's translation into the other display language (null = none). */
  translation?: { language: string; question: string; choices: string[] } | null
}

export const FOLLOWUPS_EN: FakeFollowup[] = [
  { question: 'Where exactly is the pain?', choices: ['Upper belly', 'Lower belly', 'All over'] },
  { question: 'What does the pain feel like?' },
  { question: 'Does anything make it better or worse?', choices: ['Eating', 'Lying down'] },
]

export interface FakeTurn {
  turn_id: string
  seq: number
  question: string
  choices: string[]
  language: string
  translation: { language: string; question: string; choices: string[] } | null
  /** Every answer posted for this turn (a "Change" appends). */
  answers: {
    answer_state: string
    value: unknown
    voice_transcript_id?: string
    choice_index?: number
  }[]
}

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function apiError(status: number, code: string, message: string, details?: unknown[]) {
  return json(status, { error: { code, message, request_id: 'req-test', details } })
}

export function createFakeIntakeServer(options: FakeServerOptions = {}) {
  const state = {
    token: 'tok-secret-1',
    language: null as string | null,
    consent: options.consent ?? null,
    answers: { ...(options.answers ?? {}) } as Record<string, SavedAnswer>,
    confirmed: new Set<string>(),
    failSaveFor: new Set<string>(),
    expired: false,
    calls: [] as RecordedCall[],
    /** X-Sheet-Token header of every POST /intake/sheet. */
    sheetHeaders: [] as (string | undefined)[],
    nextAnswerId: 100,
    voice: options.voice
      ? {
          enabled: options.voice.enabled,
          consented: options.voice.consented,
          retain_audio: options.voice.retain_audio ?? false,
          max_seconds: options.voice.max_seconds ?? 60,
        }
      : null,
    /** Transcripts returned by successive uploads (falls back to the mock provider text). */
    transcriptTexts: [] as string[],
    nextTranscriptId: 1,
    /** Next upload fails with this error (one-shot). */
    voiceUploadError: null as null | { status: number; code: string; message: string },
    failVoiceConsent: false,
    interview: options.interview
      ? { enabled: options.interview.enabled, cap: options.interview.cap ?? 8 }
      : null,
    followupQueue: [...(options.followups ?? FOLLOWUPS_EN)],
    turns: [] as FakeTurn[],
    /** GET /intake/interview/next fails with 503 while true. */
    failInterviewNext: false,
    /** GET /intake/interview/next never answers while true. */
    hangInterviewNext: false,
    /** GET /intake/interview/next waits until `releaseInterviewNext()` while true. */
    deferInterviewNext: false,
    pendingInterviewNext: [] as (() => void)[],
    /** The next N turn answers fail with 503. */
    failTurnAnswers: 0,
    /** The answer response carries `next` (otherwise the client asks GET .../next). */
    answerIncludesNext: true,
  }

  function interviewNext() {
    const open = state.turns.find((turn) => turn.answers.length === 0)
    if (open) {
      const { turn_id, seq, question, choices, language, translation } = open
      return { kind: 'followup', turn_id, seq, question, choices, language, translation }
    }
    const nextFixed = () => {
      const visible = visibleQuestionIds(QUESTIONS, state.answers)
      return visible.find((id) => !state.answers[id]) ?? null
    }
    const cap = state.interview?.cap ?? 0
    const item = state.turns.length < cap ? state.followupQueue.shift() : undefined
    if (!item) {
      const next = nextFixed()
      return next ? { kind: 'questionnaire', next_question_id: next } : { kind: 'done' }
    }
    const turn: FakeTurn = {
      turn_id: `turn-${state.turns.length + 1}`,
      seq: state.turns.length + 1,
      question: item.question,
      choices: item.choices ?? [],
      language: item.language ?? state.language ?? 'en',
      translation: item.translation ?? null,
      answers: [],
    }
    state.turns.push(turn)
    return {
      kind: 'followup',
      turn_id: turn.turn_id,
      seq: turn.seq,
      question: turn.question,
      choices: turn.choices,
      language: turn.language,
      translation: turn.translation,
    }
  }

  function view(): IntakeSessionView {
    const visible = visibleQuestionIds(QUESTIONS, state.answers)
    return {
      session_id: 'sess-1',
      status: 'active',
      channel: 'kiosk',
      respondent: null,
      language: state.language,
      expires_at: '2026-11-18T12:00:00Z',
      kiosk_timeout_seconds: options.kioskTimeoutSeconds ?? 90,
      phone_idle_minutes: 10,
      demo_mode: options.demoMode ?? true,
      facility_name: 'Demo District Hospital',
      patient: { display_name: 'Asha', token_number: 'GEN-007' },
      department_name: 'General OPD',
      languages: ['en', 'hi'],
      consent: {
        decision: state.consent,
        notice: {
          id: 'notice-1',
          version_no: 1,
          texts: { en: NOTICE_EN, hi: 'नमूना सूचना — अस्पताल द्वारा जाँचे गए पाठ से बदली जानी चाहिए।' },
          is_sample: true,
        },
      },
      questionnaire: {
        version_id: 'qv-1',
        is_sample: true,
        title: { en: 'General OPD intake (sample)', hi: 'सामान्य ओपीडी जानकारी (नमूना)' },
        questions: QUESTIONS,
      },
      answers: state.answers,
      visible_question_ids: visible,
      next_question_id: visible.find((id) => !state.answers[id]) ?? null,
      critical_question_ids: visible.filter((id) => QUESTIONS.find((q) => q.id === id)?.critical),
      confirmed_question_ids: [...state.confirmed],
      safety_rules: options.safetyRules ?? SAFETY_RULES,
      help_requested: false,
      other_language:
        options.bilingual && state.language ? (state.language === 'hi' ? 'en' : 'hi') : null,
      ...(state.voice ? { voice: { ...state.voice } } : {}),
      ...(state.interview
        ? {
            interview: {
              enabled: state.interview.enabled,
              asked: state.turns.length,
              cap: state.interview.cap,
              stopped: options.interviewStopped ?? false,
              done: options.interviewDone ?? false,
              turns: state.turns.map((turn) => {
                const last = turn.answers.at(-1)
                return {
                  turn_id: turn.turn_id,
                  seq: turn.seq,
                  question: turn.question,
                  choices: turn.choices,
                  language: turn.language,
                  translation: turn.translation,
                  status: last ? 'answered' : 'asked',
                  answer: last
                    ? {
                        answer_state: last.answer_state as SavedAnswer['answer_state'],
                        value: last.value as { text: string } | { choice: string } | null,
                      }
                    : null,
                }
              }),
            },
          }
        : {}),
    }
  }

  async function handle(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
    const url = new URL(String(input), 'http://test.local')
    const path = url.pathname.replace(/^\/api\/v1/, '')
    const method = (init?.method ?? 'GET').toUpperCase()
    const headers = (init?.headers ?? {}) as Record<string, string>
    const rawBody = init?.body
    const body =
      typeof rawBody === 'string' ? JSON.parse(rawBody) : rawBody != null ? rawBody : undefined
    const token = headers['X-Intake-Token'] ?? null
    const contentType = headers['Content-Type'] ?? null
    state.calls.push({ method, path, query: url.search, body, token, contentType })

    if (path === '/health') {
      return json(200, { status: 'ok', service: 'MediDesk AI', version: 'test', demo_mode: true })
    }
    if (path.startsWith('/encounters/')) {
      return json(200, {
        id: 'enc-1',
        token_number: 'GEN-007',
        patient: { full_name: 'Asha Verma', birth_year: 1980, patient_number: 'P000123' },
        department: { name: 'General OPD' },
      })
    }
    if (path === '/demo/kiosk-visit') {
      return json(201, { code: 'DEMO01', birth_year: 1985, token_number: 'GM-001' })
    }
    if (path === '/intake/start' || path === '/intake/staff-start') {
      if (options.startError) {
        const e = options.startError
        return apiError(e.status, e.code, e.message)
      }
      return json(200, { intake_token: state.token, session: view() })
    }
    // The sheet token, not the intake token, is the credential here.
    if (path === '/intake/sheet') {
      state.sheetHeaders.push(headers['X-Sheet-Token'])
      if (options.sheetDelayMs) await new Promise((r) => setTimeout(r, options.sheetDelayMs))
      if (options.sheetFails) return apiError(410, 'sheet_unavailable', 'Sheet unavailable')
      return new Response(new Blob(['%PDF-1.4']), {
        status: 200,
        headers: { 'Content-Type': 'application/pdf' },
      })
    }
    if (token !== state.token) return apiError(401, 'intake_expired', 'Bad token')
    if (state.expired) {
      return apiError(401, 'intake_expired', 'This form has timed out. Please ask staff for a new code.')
    }
    if (path === '/intake/session') return json(200, view())
    if (path === '/intake/language') {
      state.language = (body as { language: string }).language
      return json(200, view())
    }
    if (path === '/intake/consent') {
      const decision = (body as { decision: string }).decision
      if (decision === 'declined') return json(200, { status: 'declined' })
      state.consent = 'accepted'
      return json(200, view())
    }
    if (method === 'PUT' && path.startsWith('/intake/answers/')) {
      const qid = decodeURIComponent(path.split('/').pop() ?? '')
      if (state.failSaveFor.has(qid)) {
        return apiError(503, 'unavailable', 'Service unavailable')
      }
      const { answer_state, value } = body as SavedAnswer
      const answerId = `ans-${state.nextAnswerId++}`
      state.answers[qid] = { answer_id: answerId, answer_state, value }
      const visible = visibleQuestionIds(QUESTIONS, state.answers)
      const instructions =
        options.serverSafety === false
          ? []
          : matchSafetyRules(
              options.safetyRules ?? SAFETY_RULES,
              qid,
              answer_state,
              value ?? null,
              QUESTIONS.find((q) => q.id === qid)?.type,
            )
      return json(200, {
        answer_id: answerId,
        visible_question_ids: visible,
        next_question_id: null,
        safety_instructions: instructions,
      })
    }
    if (path === '/intake/voice-consent') {
      if (state.failVoiceConsent) return apiError(503, 'unavailable', 'Service unavailable')
      if (!state.voice) return apiError(403, 'voice_disabled', 'Voice is off')
      state.voice.consented = (body as { decision: string }).decision === 'accepted'
      return json(200, view())
    }
    if (method === 'POST' && /^\/intake\/voice\/[^/]+$/.test(path)) {
      if (state.voiceUploadError) {
        const e = state.voiceUploadError
        state.voiceUploadError = null
        return apiError(e.status, e.code, e.message)
      }
      if (!state.voice?.enabled) return apiError(403, 'voice_disabled', 'Voice is off')
      if (state.voice.consented !== true) {
        return apiError(409, 'voice_consent_required', 'Voice consent required')
      }
      const language = url.searchParams.get('language')
      const text =
        state.transcriptTexts.shift() ?? (language === 'hi' ? MOCK_TRANSCRIPT_HI : MOCK_TRANSCRIPT_EN)
      return json(200, {
        transcript_id: `vt-${state.nextTranscriptId++}`,
        text,
        duration_ms: 3000,
        status: 'completed',
      })
    }
    if (method === 'POST' && /^\/intake\/voice-transcripts\/[^/]+\/discard$/.test(path)) {
      return json(200, { status: 'discarded' })
    }
    if (method === 'GET' && path === '/intake/interview/next') {
      if (state.hangInterviewNext) return new Promise<Response>(() => undefined)
      if (state.deferInterviewNext) {
        return new Promise<Response>((resolve) => {
          state.pendingInterviewNext.push(() => resolve(json(200, interviewNext())))
        })
      }
      if (state.failInterviewNext) return apiError(503, 'unavailable', 'Service unavailable')
      return json(200, interviewNext())
    }
    const turnAnswer = /^\/intake\/interview\/turns\/([^/]+)\/answer$/.exec(path)
    if (method === 'POST' && turnAnswer) {
      if (state.failTurnAnswers > 0) {
        state.failTurnAnswers -= 1
        return apiError(503, 'unavailable', 'Service unavailable')
      }
      const turn = state.turns.find((item) => item.turn_id === decodeURIComponent(turnAnswer[1]))
      if (!turn) return apiError(404, 'not_found', 'Not found')
      const saved = body as FakeTurn['answers'][number]
      // Story 9: a tapped option carries its index; the value must be that original-language option.
      if (saved.choice_index !== undefined) {
        const choice = (saved.value as { choice?: unknown } | null)?.choice
        if (turn.choices[saved.choice_index] !== choice) {
          return apiError(422, 'validation_error', 'choice_index does not match the choice')
        }
      }
      turn.answers.push(saved)
      // Like the server: free_text / mentions_any rules on the follow-up text or choice label.
      const given = saved.value as { text?: unknown; choice?: unknown } | null
      const raw = saved.answer_state === 'answered' && given ? (given.text ?? given.choice) : null
      const text = typeof raw === 'string' ? raw : null
      const safety =
        options.serverSafety === false ? [] : matchFreeTextRules(options.safetyRules ?? SAFETY_RULES, text)
      return json(200, {
        ...(state.answerIncludesNext ? { next: interviewNext() } : {}),
        ...(safety.length > 0 ? { safety_instructions: safety } : {}),
      })
    }
    if (path === '/intake/help') return json(200, { status: 'help_requested' })
    if (path === '/intake/confirm') {
      for (const id of (body as { question_ids: string[] }).question_ids) state.confirmed.add(id)
      return json(200, view())
    }
    if (path === '/intake/submit') {
      const visible = visibleQuestionIds(QUESTIONS, state.answers)
      const missing = visible.filter((id) => {
        const q = QUESTIONS.find((item) => item.id === id)
        const a = state.answers[id]
        if (!q?.critical) return false
        if (a && ['dont_know', 'prefer_not_to_answer'].includes(a.answer_state)) return false
        return !state.confirmed.has(id)
      })
      if (missing.length > 0) {
        return apiError(
          422,
          'confirmation_required',
          'Confirm critical answers',
          missing.map((question_id) => ({ question_id })),
        )
      }
      return json(
        200,
        options.sheetToken
          ? { status: 'submitted', sheet_token: options.sheetToken }
          : { status: 'submitted' },
      )
    }
    if (path === '/intake/end') return json(200, { status: 'ended' })
    return apiError(404, 'not_found', `No fake route for ${method} ${path}`)
  }

  const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(handle)

  return {
    state,
    view,
    fetchMock,
    callsTo: (path: string, method?: string) =>
      state.calls.filter((c) => c.path === path && (!method || c.method === method)),
    saves: () => state.calls.filter((c) => c.method === 'PUT'),
    /** Answer every deferred GET /intake/interview/next. */
    releaseInterviewNext: () => {
      const pending = state.pendingInterviewNext.splice(0)
      for (const release of pending) release()
    },
  }
}
