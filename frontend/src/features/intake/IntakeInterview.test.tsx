/** Kiosk AI interview screen (story 2): follow-up loop, spoken questions, Speak / Type, fallbacks. */
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createFakeTts, type FakeTts } from '../interview/testing/fakeTts'
import { TtsContext } from '../interview/tts'
import { installFakeMedia, uninstallFakeMedia } from '../voice/testing/fakeMedia'
import { IntakeFlow, type FlowVariant } from './IntakeFlow'
import {
  ANSWERED_UP_TO_OTHER,
  MOCK_TRANSCRIPT_EN,
  createFakeIntakeServer,
  type FakeServerOptions,
} from './testing/fakeIntakeServer'
import type { SavedAnswer } from './types'

const Q = {
  urgent: 'Do you have any of these right now?',
  concern: 'What is the main problem that brought you here today? Please use your own words.',
  onset: 'How long have you had this problem?',
}
const F1 = 'Where exactly is the pain?'
const F2 = 'What does the pain feel like?'
const F3 = 'Does anything make it better or worse?'
const F1_SPOKEN = `${F1} Options: Upper belly, Lower belly, All over.`

const UP_TO_CONCERN: Record<string, SavedAnswer> = {
  q_urgent: { answer_id: 'a1', answer_state: 'answered', value: { choices: ['none'] } },
}
const INTERVIEW: FakeServerOptions = {
  consent: 'accepted',
  answers: UP_TO_CONCERN,
  interview: { enabled: true },
}
const VOICE_ON = { enabled: true, consented: true } as const

function setup(
  options: FakeServerOptions = INTERVIEW,
  {
    variant = 'kiosk',
    tts = createFakeTts(),
    language,
    onInactive,
  }: { variant?: FlowVariant; tts?: FakeTts; language?: string; onInactive?: () => void } = {},
) {
  const server = createFakeIntakeServer(options)
  if (language) server.state.language = language
  const onFinished = vi.fn()
  const onExpired = vi.fn()
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
  const result = render(
    <TtsContext.Provider value={tts}>
      <IntakeFlow
        token={server.state.token}
        initialSession={server.view()}
        variant={variant}
        onFinished={onFinished}
        onExpired={onExpired}
        onInactive={onInactive}
      />
    </TtsContext.Provider>,
  )
  return { server, user, tts, onFinished, ...result }
}

const heading = (name: string) => screen.findByRole('heading', { name })
const turnPosts = (server: ReturnType<typeof createFakeIntakeServer>) =>
  server.state.calls.filter((c) => c.method === 'POST' && c.path.startsWith('/intake/interview/turns/'))

async function answerComplaint(user: ReturnType<typeof userEvent.setup>, text = 'Pet mein dard 3 din se') {
  await heading(Q.concern)
  await user.type(screen.getByRole('textbox', { name: Q.concern }), text)
  await user.click(screen.getByRole('button', { name: /Next/ }))
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  installFakeMedia()
})

afterEach(() => {
  uninstallFakeMedia()
  vi.useRealTimers()
})

describe('Kiosk interview — follow-up loop', () => {
  it('asks, shows and speaks each follow-up after the complaint, then continues the fixed questions', async () => {
    const { server, user, tts } = setup()
    await answerComplaint(user)

    // Follow-up 1: a bubble with the "not a doctor" label, spoken, focused, announced.
    expect(await heading(F1)).toHaveFocus()
    expect(screen.getByText('Automated questions from the hospital — not a doctor')).toBeInTheDocument()
    expect(screen.getAllByRole('status').some((el) => el.textContent === F1)).toBe(true)
    expect(tts.spoken.at(-1)).toEqual({ text: F1_SPOKEN, lang: 'en-IN' })
    // Choices are large buttons, plus "Something else".
    expect(screen.getByRole('button', { name: 'Upper belly' })).toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: 'Something else' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Upper belly' }))

    // Follow-up 2: free text.
    await heading(F2)
    expect(tts.spoken.at(-1)).toEqual({ text: F2, lang: 'en-IN' })
    await user.type(screen.getByRole('textbox', { name: 'Your answer' }), 'Burning')
    await user.click(screen.getByRole('button', { name: 'Send answer' }))

    // Follow-up 3, then back to the fixed questionnaire.
    await heading(F3)
    await user.click(screen.getByRole('button', { name: 'Don’t know' }))
    expect(await heading(Q.onset)).toBeInTheDocument()
    expect(tts.spoken.at(-1)).toEqual({ text: Q.onset, lang: 'en-IN' })

    expect(turnPosts(server).map((c) => [c.path, c.body])).toEqual([
      [
        '/intake/interview/turns/turn-1/answer',
        { answer_state: 'answered', value: { choice: 'Upper belly' }, choice_index: 0 },
      ],
      ['/intake/interview/turns/turn-2/answer', { answer_state: 'answered', value: { text: 'Burning' } }],
      ['/intake/interview/turns/turn-3/answer', { answer_state: 'dont_know', value: null }],
    ])
    // The patient's own answers are never spoken back.
    expect(tts.spoken.map((s) => s.text)).not.toContain('Burning')
    expect(tts.spoken.map((s) => s.text)).not.toContain('Pet mein dard 3 din se')
  })

  it('asks GET /next when the answer response carries no next question', async () => {
    const { server, user } = setup()
    server.state.answerIncludesNext = false
    await answerComplaint(user)
    await heading(F1)
    await user.click(screen.getByRole('button', { name: 'All over' }))
    await heading(F2)
    expect(server.callsTo('/intake/interview/next', 'GET')).toHaveLength(2)
  })

  it('speaks Hindi questions with hi-IN and marks them as Hindi', async () => {
    const tts = createFakeTts()
    const { user } = setup(
      {
        ...INTERVIEW,
        followups: [{ question: 'दर्द ठीक कहाँ है?', choices: ['पेट के ऊपर', 'पेट के नीचे'], language: 'hi' }],
      },
      { tts, language: 'hi' },
    )
    await heading('आज आप किस मुख्य परेशानी के लिए आए हैं? कृपया अपने शब्दों में बताएँ।')
    await user.type(screen.getByRole('textbox'), 'पेट में दर्द')
    await user.click(screen.getByRole('button', { name: /आगे/ }))

    const followup = await heading('दर्द ठीक कहाँ है?')
    expect(followup.closest('[lang]')).toHaveAttribute('lang', 'hi')
    expect(tts.spoken.at(-1)).toEqual({ text: 'दर्द ठीक कहाँ है? विकल्प: पेट के ऊपर, पेट के नीचे।', lang: 'hi-IN' })
    expect(tts.spoken.every((s) => s.lang === 'hi-IN')).toBe(true)
    // Monolingual session (no second language): controls in Hindi only.
    expect(screen.getByRole('button', { name: 'प्रश्न दोबारा सुनें' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'आवाज़ बंद करें' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Repeat question/ })).not.toBeInTheDocument()
  })
})

describe('Kiosk interview — errors and fallbacks', () => {
  it('shows a retry message when a choice is not saved, then saves on the second try', async () => {
    const { server, user } = setup()
    await answerComplaint(user)
    await heading(F1)
    server.state.failTurnAnswers = 1
    await user.click(screen.getByRole('button', { name: 'Upper belly' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Your answer was not saved. Please try again.')
    expect(screen.getByRole('heading', { name: F1 })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Upper belly' }))
    expect(await heading(F2)).toBeInTheDocument()
  })

  it('goes on to the next fixed question when the answer still cannot be saved', async () => {
    const { server, user } = setup()
    await answerComplaint(user)
    await heading(F1)
    server.state.failTurnAnswers = 2
    await user.click(screen.getByRole('button', { name: 'Upper belly' }))
    await screen.findByRole('alert')
    await user.click(screen.getByRole('button', { name: 'Upper belly' }))
    expect(await heading(Q.onset)).toBeInTheDocument()
  })

  it('continues the fixed questions when the interviewer fails (5xx)', async () => {
    const { server, user } = setup()
    server.state.failInterviewNext = true
    await answerComplaint(user)
    expect(await heading(Q.onset)).toBeInTheDocument()
    expect(turnPosts(server)).toHaveLength(0)
  })

  it('continues the fixed questions when the interviewer says "questionnaire" at once', async () => {
    const { server, user } = setup({ ...INTERVIEW, followups: [] })
    await answerComplaint(user)
    expect(await heading(Q.onset)).toBeInTheDocument()
    expect(server.callsTo('/intake/interview/next', 'GET')).toHaveLength(1)
  })

  it('does not wait forever for the next question', async () => {
    const { server, user } = setup()
    server.state.hangInterviewNext = true
    await answerComplaint(user)
    expect(await screen.findByText('Getting the next question…')).toBeInTheDocument()
    await act(async () => {
      vi.advanceTimersByTime(10_500)
    })
    expect(await heading(Q.onset)).toBeInTheDocument()
  })
})

describe('Kiosk interview — voice and touch', () => {
  it('posts a confirmed voice answer with its transcript id, recorded for the turn', async () => {
    const { server, user, tts } = setup({ ...INTERVIEW, voice: VOICE_ON })
    await answerComplaint(user)
    await heading(F1)
    // Speak mode is the default once the patient agreed to voice.
    expect(screen.getByRole('button', { name: /^Speak/ })).toHaveAttribute('aria-pressed', 'true')

    const cancelsBefore = tts.cancels
    await user.click(screen.getByRole('button', { name: /Tap to speak/ }))
    await user.click(await screen.findByRole('button', { name: /Tap to stop/ }))
    // Speech is stopped while the microphone is on.
    expect(tts.cancels).toBeGreaterThan(cancelsBefore)
    const box = await screen.findByRole('textbox', { name: 'Something else' })
    await waitFor(() => expect(box).toHaveValue(MOCK_TRANSCRIPT_EN))
    const upload = server.state.calls.find((c) => c.path.startsWith('/intake/voice/'))
    expect(decodeURIComponent(upload?.path ?? '')).toBe('/intake/voice/turn:turn-1')
    expect(upload?.query).toBe('?language=en')

    // Not used until the patient confirms it.
    await user.click(screen.getByRole('button', { name: 'Send answer' }))
    expect(screen.getByRole('alert')).toHaveTextContent('Please check the text from your voice.')
    expect(turnPosts(server)).toHaveLength(0)

    await user.click(screen.getByRole('button', { name: 'Correct — use this' }))
    await heading(F2)
    expect(turnPosts(server)[0].body).toEqual({
      answer_state: 'answered',
      value: { text: MOCK_TRANSCRIPT_EN },
      voice_transcript_id: 'vt-1',
    })
  })

  it('keeps the same turn when switching Speak → Type → Speak, with no duplicate post', async () => {
    const { server, user } = setup({ ...INTERVIEW, voice: VOICE_ON })
    await answerComplaint(user)
    await heading(F1)
    await user.click(screen.getByRole('button', { name: /Type/ }))
    expect(screen.queryByRole('button', { name: /Tap to speak/ })).not.toBeInTheDocument()
    await user.type(screen.getByRole('textbox', { name: 'Something else' }), 'Near the navel')
    await user.click(screen.getByRole('button', { name: /Speak/ }))
    expect(screen.getByRole('button', { name: /Tap to speak/ })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: F1 })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Type/ }))
    expect(screen.getByRole('textbox', { name: 'Something else' })).toHaveValue('Near the navel')

    await user.click(screen.getByRole('button', { name: 'Send answer' }))
    await heading(F2)
    expect(turnPosts(server)).toHaveLength(1)
    expect(server.state.turns[0].answers).toEqual([
      { answer_state: 'answered', value: { text: 'Near the navel' } },
    ])
    // The chosen mode is remembered for the next question.
    expect(screen.getByRole('button', { name: /Type/ })).toHaveAttribute('aria-pressed', 'true')
  })

  it('offers no Speak mode when the patient declined voice (touch-only interview)', async () => {
    setup({ ...INTERVIEW, voice: { enabled: true, consented: false } })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    await answerComplaint(user)
    await heading(F1)
    expect(screen.queryByRole('group', { name: 'How to answer' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Tap to speak/ })).not.toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: 'Something else' })).toBeInTheDocument()
  })
})

describe('Kiosk interview — spoken question controls', () => {
  it('Repeat speaks the current question again', async () => {
    const { user, tts } = setup()
    await answerComplaint(user)
    await heading(F1)
    const count = tts.spoken.length
    await user.click(screen.getByRole('button', { name: /Repeat question/ }))
    expect(tts.spoken.length).toBe(count + 1)
    expect(tts.spoken.at(-1)).toEqual({ text: F1_SPOKEN, lang: 'en-IN' })
  })

  it('shows a notice when no voice is available, and Repeat does not crash', async () => {
    const { user, tts } = setup(INTERVIEW, { tts: createFakeTts({ available: false }) })
    await heading(Q.concern)
    expect(screen.getByText('Voice not available — please read')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Repeat question/ }))
    expect(tts.spoken).toHaveLength(0)
    await answerComplaint(user, 'Headache')
    expect(await heading(F1)).toBeInTheDocument()
    expect(screen.getByText('Voice not available — please read')).toBeInTheDocument()
  })

  it('Mute stops speech and keeps it off until Unmute', async () => {
    const { user, tts } = setup()
    await answerComplaint(user)
    await heading(F1)
    const cancels = tts.cancels
    await user.click(screen.getByRole('button', { name: /Mute/ }))
    expect(tts.cancels).toBeGreaterThan(cancels)
    expect(screen.getByRole('button', { name: /Unmute/ })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: /Repeat question/ })).toBeDisabled()

    const spoken = tts.spoken.length
    await user.click(screen.getByRole('button', { name: 'Upper belly' }))
    await heading(F2)
    expect(tts.spoken.length).toBe(spoken)

    await user.click(screen.getByRole('button', { name: /Unmute/ }))
    await user.click(screen.getByRole('button', { name: /Repeat question/ }))
    expect(tts.spoken.at(-1)).toEqual({ text: F2, lang: 'en-IN' })
  })

  it('cancels speech when the kiosk idle timeout resets the screen', async () => {
    const onInactive = vi.fn()
    const { server, tts } = setup({ ...INTERVIEW, kioskTimeoutSeconds: 30 }, { onInactive })
    await heading(Q.concern)
    const cancels = tts.cancels
    await act(async () => {
      vi.advanceTimersByTime(31_000)
    })
    await waitFor(() => expect(onInactive).toHaveBeenCalled())
    expect(server.callsTo('/intake/end')).toHaveLength(1)
    expect(tts.cancels).toBeGreaterThan(cancels)
  })

  it('cancels speech on unmount', async () => {
    const { tts, unmount } = setup()
    await heading(Q.concern)
    const cancels = tts.cancels
    unmount()
    expect(tts.cancels).toBeGreaterThan(cancels)
  })
})

describe('Kiosk interview — changing an earlier follow-up answer', () => {
  it('re-posts the same turn from the history and comes back to the open question', async () => {
    const { server, user } = setup()
    await answerComplaint(user)
    await heading(F1)
    await user.click(screen.getByRole('button', { name: 'Upper belly' }))
    await heading(F2)

    const history = screen.getByRole('list', { name: 'Your answers about your problem' })
    expect(within(history).getByText('Upper belly')).toBeInTheDocument()
    await user.click(within(history).getByRole('button', { name: `Change: ${F1}` }))

    expect(await heading(F1)).toHaveFocus()
    expect(screen.getByRole('button', { name: /Upper belly/ })).toHaveAttribute('aria-pressed', 'true')
    await user.click(screen.getByRole('button', { name: 'Lower belly' }))

    expect(await heading(F2)).toBeInTheDocument()
    expect(server.state.turns[0].answers.map((a) => a.value)).toEqual([
      { choice: 'Upper belly' },
      { choice: 'Lower belly' },
    ])
    expect(server.state.turns).toHaveLength(2)
  })

  it('shows the follow-ups in the conversation after the complaint and lets them be changed later', async () => {
    const { server, user } = setup({ ...INTERVIEW, followups: [{ question: F1, choices: ['Upper belly', 'Lower belly'] }] })
    await answerComplaint(user)
    await heading(F1)
    await user.click(screen.getByRole('button', { name: 'Upper belly' }))
    await heading(Q.onset)

    // Kiosk interview shows the conversation (chat view) by default.
    const conversation = screen.getByRole('list', { name: 'Your answers so far' })
    const items = within(conversation).getAllByRole('listitem').map((li) => li.textContent ?? '')
    expect(items.findIndex((text) => text.includes(F1))).toBeGreaterThan(
      items.findIndex((text) => text.includes('Pet mein dard')),
    )
    await user.click(within(conversation).getByRole('button', { name: `Change: ${F1}` }))
    await heading(F1)
    await user.click(screen.getByRole('button', { name: 'Lower belly' }))
    expect(await heading(Q.onset)).toBeInTheDocument()
    expect(server.state.turns[0].answers).toHaveLength(2)
  })
})

describe('Kiosk interview — switched off', () => {
  it.each<[string, FakeServerOptions, FlowVariant]>([
    ['interview disabled', { ...INTERVIEW, interview: { enabled: false } }, 'kiosk'],
    ['no interview block', { consent: 'accepted', answers: UP_TO_CONCERN }, 'kiosk'],
    ['phone channel', INTERVIEW, 'phone'],
    ['staff channel', INTERVIEW, 'staff'],
  ])('%s: behaves exactly as before', async (_name, options, variant) => {
    const { server, user, tts } = setup(options, { variant })
    await answerComplaint(user)
    expect(await heading(Q.onset)).toBeInTheDocument()
    expect(server.callsTo('/intake/interview/next')).toHaveLength(0)
    expect(tts.spoken).toHaveLength(0)
    expect(screen.queryByRole('button', { name: /Repeat question/ })).not.toBeInTheDocument()
  })
})

describe('Kiosk interview — review fixes', () => {
  it('asks the follow-ups after "I understand" when the complaint raised a safety instruction', async () => {
    const { server, user } = setup({
      ...INTERVIEW,
      safetyRules: [
        {
          rule_id: 'rule-complaint',
          condition: { question_id: 'q_concern', op: 'answered' },
          patient_instruction: { en: 'Please tell the nurse now.' },
          is_placeholder: true,
        },
      ],
    })
    await answerComplaint(user)
    expect(await screen.findByText('Please tell the nurse now.')).toBeInTheDocument()
    expect(server.callsTo('/intake/interview/next')).toHaveLength(0)
    await user.click(screen.getByRole('button', { name: 'I understand' }))
    expect(await heading(F1)).toBeInTheDocument()
    expect(server.callsTo('/intake/interview/next', 'GET')).toHaveLength(1)
  })

  it('shows the instruction when a follow-up answer mentions a danger word, then continues', async () => {
    const { server, user } = setup({
      ...INTERVIEW,
      safetyRules: [
        {
          rule_id: 'rule-free-text',
          condition: { question_id: 'free_text', op: 'mentions_any', value: ['बेहोश', 'fainted'] },
          patient_instruction: {
            en: 'Please tell the reception desk now.',
            hi: 'कृपया अभी रिसेप्शन डेस्क पर बताएँ।',
          },
          is_placeholder: true,
        },
      ],
    })
    await answerComplaint(user)
    await heading(F1)
    await user.click(screen.getByRole('button', { name: 'Upper belly' }))
    await heading(F2)
    // No danger word: no instruction.
    expect(screen.queryByText('Please tell the reception desk now.')).not.toBeInTheDocument()
    await user.type(screen.getByRole('textbox', { name: 'Your answer' }), 'हाँ, बेहोश हो गया था')
    await user.click(screen.getByRole('button', { name: 'Send answer' }))

    const alert = await screen.findByRole('alert')
    expect(within(alert).getByText('Please tell the reception desk now.')).toBeInTheDocument()
    // The follow-ups wait for "I understand", then continue with the next question.
    expect(screen.queryByRole('heading', { name: F3 })).not.toBeInTheDocument()
    await user.click(within(alert).getByRole('button', { name: 'I understand' }))
    expect(await heading(F3)).toBeInTheDocument()
    expect(screen.queryByText('Please tell the reception desk now.')).not.toBeInTheDocument()
    expect(turnPosts(server)).toHaveLength(2)
  })

  const FREE_TEXT_RULES = [
    {
      rule_id: 'rule-free-text',
      condition: { question_id: 'free_text', op: 'mentions_any' as const, value: ['बेहोश*', 'faint*'] },
      patient_instruction: { en: 'Please tell the reception desk now.', hi: 'कृपया अभी रिसेप्शन डेस्क पर बताएँ।' },
      is_placeholder: true,
    },
  ]

  it('shows the instruction locally when a follow-up answer with a danger word cannot be saved', async () => {
    const { server, user } = setup({ ...INTERVIEW, serverSafety: false, safetyRules: FREE_TEXT_RULES })
    await answerComplaint(user)
    await heading(F1)
    server.state.failTurnAnswers = 1
    await user.type(screen.getByRole('textbox', { name: 'Something else' }), 'I fainted at home')
    await user.click(screen.getByRole('button', { name: 'Send answer' }))

    const alerts = await screen.findAllByRole('alert')
    const instruction = alerts.find((a) => (a.textContent ?? '').includes('Please tell the reception desk now.'))
    expect(instruction).toBeDefined()
    await waitFor(() => expect(server.callsTo('/intake/help')).toHaveLength(1))
    // After "I understand" the patient can send the answer again (same turn).
    await user.click(within(instruction!).getByRole('button', { name: 'I understand' }))
    expect(screen.getByRole('heading', { name: F1 })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Send answer' }))
    expect(await heading(F2)).toBeInTheDocument()
  })

  it('disables "Change" on earlier follow-ups while a safety instruction is shown', async () => {
    const { user } = setup({ ...INTERVIEW, safetyRules: FREE_TEXT_RULES })
    await answerComplaint(user)
    await heading(F1)
    await user.click(screen.getByRole('button', { name: 'Upper belly' }))
    await heading(F2)
    await user.type(screen.getByRole('textbox', { name: 'Your answer' }), 'बेहोशी आई')
    await user.click(screen.getByRole('button', { name: 'Send answer' }))
    const alert = await screen.findByRole('alert')
    const changes = screen.getAllByRole('button', { name: /Change/ })
    expect(changes.length).toBeGreaterThan(0)
    for (const button of changes) expect(button).toBeDisabled()
    await user.click(within(alert).getByRole('button', { name: 'I understand' }))
    expect(await heading(F3)).toBeInTheDocument()
  })

  it('Back from a follow-up returns to the complaint; Next shows the same open turn again', async () => {
    const { server, user } = setup()
    await answerComplaint(user)
    await heading(F1)
    await user.click(screen.getByRole('button', { name: /Back/ }))
    expect(await heading(Q.concern)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Next/ }))
    expect(await heading(F1)).toBeInTheDocument()
    expect(server.state.turns).toHaveLength(1)
  })

  it('a late next-question response after Back does not move the patient', async () => {
    const { server, user } = setup()
    server.state.deferInterviewNext = true
    await answerComplaint(user)
    await screen.findByText('Getting the next question…')
    await user.click(screen.getByRole('button', { name: /Back/ }))
    await heading(Q.concern)
    await act(async () => {
      server.releaseInterviewNext()
    })
    expect(screen.getByRole('heading', { name: Q.concern })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: F1 })).not.toBeInTheDocument()
  })

  it('speaks the question once voices finish loading, and the notice disappears', async () => {
    const tts = createFakeTts({ available: false })
    setup(INTERVIEW, { tts })
    await heading(Q.concern)
    expect(screen.getByText('Voice not available — please read')).toBeInTheDocument()
    expect(tts.spoken).toHaveLength(0)
    act(() => tts.setAvailable(true))
    expect(screen.queryByText('Voice not available — please read')).not.toBeInTheDocument()
    expect(tts.spoken).toEqual([{ text: Q.concern, lang: 'en-IN' }])
  })

  it('goes to review on kind "done" and lists the follow-ups there, with Change', async () => {
    const { q_concern: _complaint, ...rest } = ANSWERED_UP_TO_OTHER
    const { server, user } = setup({
      ...INTERVIEW,
      answers: {
        ...rest,
        q_other: { answer_id: 'a9', answer_state: 'not_applicable', value: null },
      },
      followups: [{ question: F1, choices: ['Upper belly', 'Lower belly'] }],
    })
    await answerComplaint(user)
    await heading(F1)
    await user.click(screen.getByRole('button', { name: 'Upper belly' }))

    expect(await heading('Please check these answers')).toBeInTheDocument()
    const section = screen.getByRole('region', { name: 'More questions about your problem' })
    expect(within(section).getByText(F1)).toBeInTheDocument()
    expect(within(section).getByText('Upper belly')).toBeInTheDocument()
    await user.click(within(section).getByRole('button', { name: `Change: ${F1}` }))
    await heading(F1)
    await user.click(screen.getByRole('button', { name: 'Lower belly' }))
    expect(await heading('Please check these answers')).toBeInTheDocument()
    expect(server.state.turns[0].answers).toHaveLength(2)
    expect(
      within(screen.getByRole('region', { name: 'More questions about your problem' })).getByText(
        'Lower belly',
      ),
    ).toBeInTheDocument()
  })

  it('does not ask for follow-ups when the server has stopped them', async () => {
    const { server, user } = setup({ ...INTERVIEW, interviewStopped: true })
    await answerComplaint(user)
    expect(await heading(Q.onset)).toBeInTheDocument()
    expect(server.callsTo('/intake/interview/next')).toHaveLength(0)
  })

  it('discards an unconfirmed transcript when the patient leaves the turn', async () => {
    const { server, user } = setup({ ...INTERVIEW, voice: VOICE_ON })
    await answerComplaint(user)
    await heading(F1)
    await user.click(screen.getByRole('button', { name: /Tap to speak/ }))
    await user.click(await screen.findByRole('button', { name: /Tap to stop/ }))
    await waitFor(() =>
      expect(screen.getByRole('textbox', { name: 'Something else' })).toHaveValue(MOCK_TRANSCRIPT_EN),
    )
    await user.click(screen.getByRole('button', { name: /Back/ }))
    await heading(Q.concern)
    await waitFor(() =>
      expect(server.callsTo('/intake/voice-transcripts/vt-1/discard', 'POST')).toHaveLength(1),
    )
    expect(turnPosts(server)).toHaveLength(0)
  })

  it('shows each choice once even when the interviewer repeats or blanks one', async () => {
    const tts = createFakeTts()
    const { user } = setup(
      { ...INTERVIEW, followups: [{ question: F1, choices: ['Upper belly', '', 'Upper belly', 'Lower belly'] }] },
      { tts },
    )
    await answerComplaint(user)
    await heading(F1)
    expect(screen.getAllByRole('button', { name: 'Upper belly' })).toHaveLength(1)
    expect(tts.spoken.at(-1)?.text).toBe(`${F1} Options: Upper belly, Lower belly.`)
  })

  it('restores earlier follow-up turns from the session view', async () => {
    const server = createFakeIntakeServer({ ...INTERVIEW })
    server.state.turns.push({
      turn_id: 'turn-1',
      seq: 1,
      question: F1,
      choices: [],
      language: 'en',
      translation: null,
      answers: [{ answer_state: 'answered', value: { text: 'Upper belly' } }],
    })
    server.state.answers.q_concern = {
      answer_id: 'a2',
      answer_state: 'answered',
      value: { text: 'Pain' },
    }
    render(
      <TtsContext.Provider value={createFakeTts()}>
        <IntakeFlow
          token={server.state.token}
          initialSession={server.view()}
          variant="kiosk"
          onFinished={vi.fn()}
          onExpired={vi.fn()}
        />
      </TtsContext.Provider>,
    )
    await heading(Q.onset)
    const conversation = screen.getByRole('list', { name: 'Your answers so far' })
    expect(within(conversation).getByText(F1)).toBeInTheDocument()
    expect(within(conversation).getByRole('button', { name: `Change: ${F1}` })).toBeInTheDocument()
  })

  it('does not speak while the patient is recording', async () => {
    const { user, tts } = setup({ ...INTERVIEW, voice: VOICE_ON })
    await answerComplaint(user)
    await heading(F1)
    await user.click(screen.getByRole('button', { name: /Tap to speak/ }))
    await screen.findByRole('button', { name: /Tap to stop/ })
    const spoken = tts.spoken.length
    await user.click(screen.getByRole('button', { name: /Repeat question/ }))
    expect(tts.spoken.length).toBe(spoken)
    await user.click(screen.getByRole('button', { name: /Tap to stop/ }))
    await screen.findByRole('button', { name: 'Correct — use this' })
    // The end of the recording does not re-speak the question either.
    expect(tts.spoken.length).toBe(spoken)
  })
})

describe('Kiosk interview — privacy', () => {
  it('writes nothing to browser storage', async () => {
    const setItem = vi.spyOn(Storage.prototype, 'setItem')
    const { user } = setup({ ...INTERVIEW, voice: VOICE_ON })
    await answerComplaint(user)
    await heading(F1)
    await user.click(screen.getByRole('button', { name: 'Upper belly' }))
    await heading(F2)
    expect(setItem).not.toHaveBeenCalled()
    expect(window.localStorage.length).toBe(0)
    expect(window.sessionStorage.length).toBe(0)
    expect(document.body.textContent ?? '').not.toMatch(/you are (fine|safe|ok)|nothing serious/i)
  })
})
