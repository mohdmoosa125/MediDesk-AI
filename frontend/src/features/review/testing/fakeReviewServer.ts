/** Test-only fake of the review/report API (contract BE-C), driven through a mocked fetch. */
import { vi } from 'vitest'
import { QUESTIONS } from '../../intake/testing/fakeIntakeServer'
import { clinicianMe } from './authStub'
import type { AiJobStatus, DraftContent, ReviewPayload } from '../types'

export function sampleContent(): DraftContent {
  return {
    draft_kind: 'ai',
    label: 'AI-generated draft — requires clinician review',
    fields: {
      chief_concern: {
        id: 's1',
        text: 'Pain in left knee',
        quote: 'Pain in left knee',
        source_answer_ids: ['a-concern'],
        source_question_ids: ['q_concern'],
        origin: 'patient',
        marked_incorrect: false,
      },
      onset_and_duration: null,
      change_over_time: null,
      medications: [
        {
          id: 's2',
          text: 'Paracetamol',
          quote: 'Paracetamol',
          source_answer_ids: ['a-meds'],
          source_question_ids: ['q_meds'],
          origin: 'ai',
          marked_incorrect: false,
        },
        {
          id: 's3',
          text: 'Metformin',
          quote: 'Metformin',
          source_answer_ids: ['a-meds'],
          source_question_ids: ['q_meds'],
          origin: 'ai',
          marked_incorrect: false,
        },
      ],
      allergies: [
        {
          id: 's4',
          text: 'Patient answered: No',
          quote: null,
          source_answer_ids: ['a-allergy-any'],
          source_question_ids: ['q_allergy_any'],
          origin: 'patient',
          marked_incorrect: false,
        },
      ],
      history: [],
      associated: [],
      other: [],
    },
    missing: [
      {
        question_id: 'q_onset',
        question_text: 'How long have you had this problem?',
        answer_state: 'dont_know',
      },
    ],
    contradictions: [
      {
        description: 'Medicines question answered but a tablet is mentioned elsewhere',
        question_ids: ['q_meds_any', 'q_meds'],
      },
    ],
    uncertain: [{ description: 'Duration is unclear', question_ids: ['q_onset'] }],
    summary: { text: 'Patient reports pain in left knee.', origin: 'ai' },
    clinician_note: '',
    clinician_assessment: '',
  }
}

function answer(
  answer_id: string,
  question_id: string,
  answer_state: ReviewPayload['answers'][number]['answer_state'],
  value: ReviewPayload['answers'][number]['value'],
  extra: Partial<ReviewPayload['answers'][number]> = {},
): ReviewPayload['answers'][number] {
  const question = QUESTIONS.find((q) => q.id === question_id)
  return {
    answer_id,
    question_id,
    question_text: question?.text ?? { en: question_id },
    answer_state,
    value,
    language: 'en',
    channel: 'kiosk',
    entered_by_staff_name: null,
    created_at: '2026-11-18T04:00:00Z',
    superseded: false,
    voided: false,
    void_reason: null,
    correction_reason: null,
    ...extra,
  }
}

export function samplePayload(): ReviewPayload {
  return {
    encounter: {
      id: 'enc-1',
      status: 'review_in_progress',
      token_number: 'GEN-007',
      visit_date: '2026-11-18',
      row_version: 3,
    },
    patient: {
      id: 'pat-1',
      full_name: 'Asha Verma',
      birth_year: 1980,
      sex: 'female',
      patient_number: 'P000123',
      uhid: 'UH/42',
      preferred_language: 'hi',
    },
    department: { id: 'dep-1', name: 'General OPD' },
    intake: {
      channel: 'kiosk',
      respondent: 'patient',
      language: 'en',
      submitted_at: '2026-11-18T04:10:00Z',
    },
    questionnaire: { version_id: 'qv-1', version_no: 1, is_sample: true, questions: QUESTIONS },
    answers: [
      answer('a-urgent', 'q_urgent', 'answered', { choices: ['none'] }),
      answer('a-concern-old', 'q_concern', 'answered', { text: 'Knee pain' }, { superseded: true }),
      answer(
        'a-concern',
        'q_concern',
        'answered',
        { text: 'Pain in left knee' },
        {
          entered_by_staff_name: 'Registration One',
          correction_reason: 'Patient clarified which knee',
          channel: 'staff_assisted',
          created_at: '2026-11-18T04:05:00Z',
        },
      ),
      answer('a-onset', 'q_onset', 'dont_know', null),
      answer('a-meds-any', 'q_meds_any', 'answered', { choice: 'yes' }),
      answer('a-meds', 'q_meds', 'answered', { text: 'Paracetamol, Metformin' }, { input_mode: 'voice' }),
      answer('a-allergy-any', 'q_allergy_any', 'answered', { choice: 'no' }),
      answer(
        'a-other',
        'q_other',
        'answered',
        { text: 'Wrong patient text' },
        { voided: true, void_reason: 'Entered for the wrong patient' },
      ),
    ],
    report: {
      id: 'rep-1',
      status: 'draft',
      current_version: {
        id: 'v2',
        version_no: 2,
        content: sampleContent(),
        created_by_name: null,
        created_at: '2026-11-18T04:11:00Z',
        source_draft_kind: 'ai',
      },
      approved_version_id: null,
      versions: [
        { id: 'v1', version_no: 1, created_by_name: null, created_at: '2026-11-18T04:10:30Z' },
        { id: 'v2', version_no: 2, created_by_name: null, created_at: '2026-11-18T04:11:00Z' },
      ],
      reviews: [],
    },
    newer_ai_draft: null,
    alerts: [
      {
        id: 'al-1',
        kind: 'rule',
        status: 'open',
        rule_name: 'Chest pain now (placeholder)',
        created_at: '2026-11-18T04:02:00Z',
      },
    ],
    consent: { decision: 'accepted', created_at: '2026-11-18T04:00:00Z' },
    approval_history: [],
    unresolved_alerts_count: 1,
    ai_job: { status: 'done' },
  }
}

/** A synthetic SHA-256 (64 hex); its fingerprint is the first 16 characters. */
export const FAKE_SHA256 = 'ab12cd34ef56a7b8' + '0'.repeat(48)


export interface FakeReviewOptions {
  /** Answer the first approve with 401 reauth_required. */
  reauthRequired?: boolean
  /** Answer POST /versions with 409 stale. */
  staleOnSave?: boolean
  /** Staff corrected an answer: the first approve gets 409 answers_changed and a new version 3 exists. */
  answersChangedOnApprove?: boolean
  /** The approver has two-step sign-in: approve needs mfa_code 123456 (403 mfa_step_up_required). */
  mfaStepUp?: boolean
  /** Re-authentication needs code 654321 as well as the password. */
  mfaReauth?: boolean
  /** Security-key checks refused before one is accepted (default 0). */
  keyRejections?: number
  /** The page loads without alerts; an alert appears just before the first approve (422). */
  alertAppearsOnApprove?: boolean
  /** ai_job.status for successive GET /review calls (the last one repeats). */
  aiJobSequence?: AiJobStatus[]
  /** Statuses after which a newer AI draft is offered (when the job reaches done). */
  newerDraftWhenDone?: boolean
  /** A kiosk AI interview visit: follow-up answers, a follow-up history and test suggestions. */
  kioskInterview?: boolean
}

/** Adds kiosk AI follow-up answers, history statements and catalogue test suggestions. */
export function withKioskInterview(payload: ReviewPayload): ReviewPayload {
  const followUp = (
    answer_id: string,
    turn: string,
    question: Record<string, string>,
    value: ReviewPayload['answers'][number]['value'],
    language = 'en',
  ): ReviewPayload['answers'][number] => ({
    answer_id,
    question_id: `turn:${turn}`,
    question_text: question,
    answer_state: 'answered',
    value,
    language,
    channel: 'kiosk',
    entered_by_staff_name: null,
    created_at: '2026-11-18T04:03:00Z',
    superseded: false,
    voided: false,
    void_reason: null,
    correction_reason: null,
    input_mode: 'typed',
    follow_up: true,
  })
  payload.answers.push(
    followUp('a-turn-1', 't1', { en: 'When did this problem start?' }, { text: 'Three days ago' }),
    followUp('a-turn-2', 't2', { hi: 'क्या यह पहले भी कभी हुआ है?' }, { choice: 'नहीं' }, 'hi'),
  )
  const content = payload.report!.current_version.content
  content.fields.history_of_present_illness = [
    {
      id: 'turn:t1-1',
      text: 'Three days ago',
      quote: 'Three days ago',
      source_answer_ids: ['a-turn-1'],
      source_question_ids: ['turn:t1'],
      origin: 'patient',
      marked_incorrect: false,
    },
    {
      id: 'turn:t2-1',
      text: 'नहीं',
      quote: 'नहीं',
      source_answer_ids: ['a-turn-2'],
      source_question_ids: ['turn:t2'],
      origin: 'patient',
      marked_incorrect: false,
    },
  ]
  content.suggested_tests = [
    {
      code: 'cbc',
      name: 'Complete blood count (CBC)',
      reason: 'Patient mentioned “Three days ago” pain.',
      source_answer_ids: ['a-turn-1'],
    },
  ]
  content.suggestions_dropped = 2
  return payload
}

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function apiError(status: number, code: string, message: string) {
  return json(status, { error: { code, message, request_id: 'req-test' } })
}

export function createFakeReviewServer(options: FakeReviewOptions = {}) {
  const state = {
    payload: options.kioskInterview ? withKioskInterview(samplePayload()) : samplePayload(),
    reauthRequired: options.reauthRequired ?? false,
    mfaStepUp: options.mfaStepUp ?? false,
    reviewGets: 0,
    /** Number of security-key checks the server refuses before accepting one. */
    keyRejections: options.keyRejections ?? 0,
    calls: [] as { method: string; path: string; body: unknown }[],
  }

  if (options.alertAppearsOnApprove) {
    state.payload.alerts = []
    state.payload.unresolved_alerts_count = 0
  }

  async function handle(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
    const url = new URL(String(input), 'http://test.local')
    const path = url.pathname.replace(/^\/api\/v1/, '') + url.search
    const method = (init?.method ?? 'GET').toUpperCase()
    const body = init?.body ? JSON.parse(String(init.body)) : undefined
    state.calls.push({ method, path, body })
    const report = state.payload.report!

    if (method === 'GET' && path === '/encounters/enc-1/review') {
      const sequence = options.aiJobSequence
      if (sequence) {
        const status = sequence[Math.min(state.reviewGets, sequence.length - 1)]
        state.payload.ai_job = { status }
        if (status === 'done' && options.newerDraftWhenDone) {
          state.payload.newer_ai_draft = { id: 'draft-ai-2', created_at: '2026-11-18T04:20:00Z' }
        }
      }
      state.reviewGets += 1
      return json(200, JSON.parse(JSON.stringify(state.payload)))
    }
    if (method === 'POST' && path === '/reports/rep-1/versions') {
      if (options.staleOnSave) {
        // Someone else saved version 3 meanwhile.
        report.current_version = { ...report.current_version, id: 'v3', version_no: 3 }
        report.versions.push({ id: 'v3', version_no: 3, created_by_name: 'Dr. Other', created_at: '2026-11-18T05:00:00Z' })
        return apiError(409, 'stale', 'This report changed. Reload it.')
      }
      const content = (body as { content: DraftContent }).content
      report.current_version = {
        id: 'v3',
        version_no: 3,
        content,
        created_by_name: 'Dr. Mehta',
        created_at: '2026-11-18T05:00:00Z',
        source_draft_kind: 'ai',
      }
      report.versions.push({ id: 'v3', version_no: 3, created_by_name: 'Dr. Mehta', created_at: '2026-11-18T05:00:00Z' })
      return json(201, { id: 'v3', version_no: 3 })
    }
    if (method === 'POST' && path === '/reports/rep-1/approve') {
      const approveBody = body as {
        version_id: string
        identity_confirmed: boolean
        alerts_acknowledged?: boolean
        mfa_code?: string | null
      }
      if (state.reauthRequired) {
        return apiError(401, 'reauth_required', 'Please confirm your password.')
      }
      if (options.answersChangedOnApprove && approveBody.version_id === 'v2') {
        report.current_version = { ...report.current_version, id: 'v3', version_no: 3, created_by_name: null }
        report.versions.push({ id: 'v3', version_no: 3, created_by_name: null, created_at: '2026-11-18T05:10:00Z' })
        return apiError(409, 'answers_changed', "The patient's answers changed after this version was made.")
      }
      if (options.alertAppearsOnApprove && state.payload.alerts.length === 0) {
        state.payload.alerts = [
          {
            id: 'al-2',
            kind: 'rule',
            status: 'open',
            rule_name: 'Severe breathlessness (placeholder)',
            created_at: '2026-11-18T05:20:00Z',
          },
        ]
        state.payload.unresolved_alerts_count = 1
      }
      if ((state.payload.unresolved_alerts_count ?? 0) > 0 && !approveBody.alerts_acknowledged) {
        return apiError(422, 'alerts_not_acknowledged', 'Open safety alerts must be acknowledged.')
      }
      if (state.mfaStepUp && approveBody.mfa_code !== '123456') {
        return apiError(403, 'mfa_step_up_required', 'Enter a code from your authenticator app.')
      }
      report.status = 'approved'
      state.payload.approval_history = [
        ...(state.payload.approval_history ?? []),
        {
          decision: 'approve',
          clinician_name: 'Dr. Mehta',
          at: '2026-11-18T05:30:00Z',
          reason: null,
          version_no: report.current_version.version_no,
          content_sha256: FAKE_SHA256,
          mfa_verified: !!approveBody.mfa_code || (!!options.mfaStepUp && !state.mfaStepUp),
          alerts_acknowledged: !!approveBody.alerts_acknowledged,
        },
      ]
      report.approved_version_id = report.current_version.id
      report.reviews.push({
        decision: 'approve',
        clinician_name: 'Dr. Mehta',
        reason: null,
        identity_confirmed: true,
        created_at: '2026-11-18T05:30:00Z',
      })
      return json(200, { id: 'rep-1', status: 'approved' })
    }
    if (method === 'POST' && path === '/auth/reauthenticate') {
      const reauth = body as { password: string; code?: string }
      if (reauth.password !== 'correct horse' || (options.mfaReauth && reauth.code !== '654321')) {
        return apiError(401, 'unauthorized', 'Wrong password.')
      }
      state.reauthRequired = false
      // Re-authentication with a code also counts as a fresh two-step check.
      if (options.mfaReauth) state.mfaStepUp = false
      return json(200, { ...clinicianMe, session: { ...clinicianMe.session, authenticated_at: '2026-11-18T05:29:00Z' } })
    }
    if (method === 'POST' && path === '/auth/webauthn/authenticate/options') {
      return json(200, {
        challenge: 'c3RlcC11cA',
        timeout: 300000,
        rpId: 'localhost',
        allowCredentials: [{ id: 'Y3JlZC0x', type: 'public-key' }],
        userVerification: 'preferred',
      })
    }
    if (method === 'POST' && path === '/auth/webauthn/authenticate/verify') {
      if (state.keyRejections > 0) {
        state.keyRejections -= 1
        return apiError(400, 'webauthn_invalid', 'Key not accepted.')
      }
      // A key check is a fresh two-step check and a recent sign-in.
      state.mfaStepUp = false
      state.reauthRequired = false
      return json(200, {
        ...clinicianMe,
        session: { ...clinicianMe.session, authenticated_at: '2026-11-18T05:29:00Z' },
      })
    }
    if (method === 'POST' && path === '/reports/rep-1/reject') {
      report.status = 'rejected'
      report.reviews.push({
        decision: 'reject',
        clinician_name: 'Dr. Mehta',
        reason: (body as { reason: string }).reason,
        identity_confirmed: false,
        created_at: '2026-11-18T05:30:00Z',
      })
      state.payload.approval_history?.push({
        decision: 'reject',
        clinician_name: 'Dr. Mehta',
        at: '2026-11-18T05:30:00Z',
        reason: (body as { reason: string }).reason,
        version_no: report.current_version.version_no,
        content_sha256: null,
        mfa_verified: false,
        alerts_acknowledged: false,
      })
      return json(200, { id: 'rep-1', status: 'rejected' })
    }
    if (method === 'POST' && path === '/reports/rep-1/follow-up') {
      report.reviews.push({
        decision: 'request_staff_follow_up',
        clinician_name: 'Dr. Mehta',
        reason: (body as { reason: string }).reason,
        identity_confirmed: false,
        created_at: '2026-11-18T05:30:00Z',
      })
      return json(200, { id: 'rep-1', status: 'draft' })
    }
    if (method === 'POST' && path === '/encounters/enc-1/drafts/retry') {
      return json(200, { draft: null, outcome: 'invalid_output' })
    }
    if (method === 'POST' && path === '/reports/rep-1/use-draft') {
      state.payload.newer_ai_draft = null
      return json(200, { id: 'v3' })
    }
    return apiError(404, 'not_found', `No fake route for ${method} ${path}`)
  }

  const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(handle)
  return {
    state,
    fetchMock,
    callsTo: (path: string, method = 'POST') =>
      state.calls.filter((c) => c.path === path && c.method === method),
  }
}
