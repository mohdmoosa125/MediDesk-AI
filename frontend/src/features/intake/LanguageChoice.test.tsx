/**
 * Story 9 (owner change 2026-11-25): the patient sees only the language they chose, and can
 * switch the whole screen to the other language mid-chat (Hindi ↔ English).
 */
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createFakeTts, type FakeTts } from '../interview/testing/fakeTts'
import { TtsContext } from '../interview/tts'
import { installFakeMedia, uninstallFakeMedia } from '../voice/testing/fakeMedia'
import { IntakeFlow, type FlowVariant } from './IntakeFlow'
import { createFakeIntakeServer, type FakeServerOptions } from './testing/fakeIntakeServer'
import type { SavedAnswer } from './types'

const URGENT_HI = 'क्या आपको अभी इनमें से कोई परेशानी है?'
const URGENT_EN = 'Do you have any of these right now?'
const CONCERN_HI = 'आज आप किस मुख्य परेशानी के लिए आए हैं? कृपया अपने शब्दों में बताएँ।'
const CONCERN_EN =
  'What is the main problem that brought you here today? Please use your own words.'
const ONSET_HI = 'यह परेशानी आपको कब से है?'
const F1_HI = 'दर्द ठीक कहाँ है?'
const F1_EN = 'Where exactly is the pain?'
const SAFETY_EN = 'Please go to the nursing station now, or tell any staff member near you.'
const SAFETY_HI = 'कृपया अभी नर्सिंग स्टेशन पर जाएँ, या पास के किसी भी स्टाफ़ सदस्य को बताएँ।'

const UP_TO_CONCERN: Record<string, SavedAnswer> = {
  q_urgent: { answer_id: 'a1', answer_state: 'answered', value: { choices: ['none'] } },
}

/** Asked in Hindi; the interviewer also stored an English translation. */
const TRANSLATED_FOLLOWUP = {
  question: F1_HI,
  choices: ['पेट के ऊपर', 'पेट के नीचे'],
  language: 'hi',
  translation: { language: 'en', question: F1_EN, choices: ['Upper belly', 'Lower belly'] },
}

const INTERVIEW: FakeServerOptions = {
  consent: 'accepted',
  answers: UP_TO_CONCERN,
  interview: { enabled: true },
  bilingual: true,
  followups: [TRANSLATED_FOLLOWUP],
}

function setup(
  options: FakeServerOptions,
  {
    language = 'hi',
    variant = 'kiosk',
    tts = createFakeTts(),
  }: { language?: string; variant?: FlowVariant; tts?: FakeTts } = {},
) {
  const server = createFakeIntakeServer(options)
  server.state.language = language
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
  render(
    <TtsContext.Provider value={tts}>
      <IntakeFlow
        token={server.state.token}
        initialSession={server.view()}
        variant={variant}
        onFinished={vi.fn()}
        onExpired={vi.fn()}
      />
    </TtsContext.Provider>,
  )
  return { server, user, tts }
}

const turnPosts = (server: ReturnType<typeof createFakeIntakeServer>) =>
  server.state.calls.filter(
    (c) => c.method === 'POST' && c.path.startsWith('/intake/interview/turns/'),
  )

const switchButton = (name: 'English' | 'हिन्दी') =>
  within(screen.getByRole('group', { name: /भाषा|Language/ })).getByRole('button', { name })

async function answerComplaintHi(user: ReturnType<typeof userEvent.setup>) {
  await screen.findByRole('heading', { name: CONCERN_HI })
  await user.type(screen.getByRole('textbox'), 'पेट में दर्द')
  await user.click(screen.getByRole('button', { name: /आगे/ }))
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  installFakeMedia()
})

afterEach(() => {
  uninstallFakeMedia()
  vi.useRealTimers()
})

describe('Only the chosen language', () => {
  it('Hindi session: question, options and buttons in Hindi only', async () => {
    setup({ consent: 'accepted', bilingual: true })
    const heading = await screen.findByRole('heading', { level: 1, name: URGENT_HI })
    expect(heading).toHaveFocus()
    expect(heading.closest('[lang]')).toHaveAttribute('lang', 'hi')
    expect(screen.getByRole('checkbox', { name: 'सीने में दर्द' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'आगे' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'पता नहीं' })).toBeInTheDocument()
    for (const english of [URGENT_EN, 'Chest pain', 'Next', 'Choose all that apply.']) {
      expect(screen.queryByText(english)).not.toBeInTheDocument()
    }
    // The only English on screen is the switch to English itself.
    const english = [...document.querySelectorAll('[lang="en"]')]
    expect(english).toEqual([switchButton('English')])
  })

  it('English session: English only', async () => {
    setup({ consent: 'accepted', bilingual: true }, { language: 'en' })
    expect(await screen.findByRole('heading', { level: 1, name: URGENT_EN })).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'Chest pain' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Next' })).toBeInTheDocument()
    expect(screen.queryByText(URGENT_HI)).not.toBeInTheDocument()
    expect(screen.queryByText('सीने में दर्द')).not.toBeInTheDocument()
    expect([...document.querySelectorAll('[lang="hi"]')]).toEqual([switchButton('हिन्दी')])
  })

  it('shows the safety instruction in the chosen language only', async () => {
    const { user } = setup({ consent: 'accepted', bilingual: true }, { language: 'en' })
    await screen.findByRole('heading', { name: URGENT_EN })
    await user.click(screen.getByRole('checkbox', { name: 'Chest pain' }))
    await user.click(screen.getByRole('button', { name: 'Next' }))
    const alert = await screen.findByRole('alert')
    expect(within(alert).getByText(SAFETY_EN)).toBeInTheDocument()
    expect(within(alert).queryByText(SAFETY_HI)).not.toBeInTheDocument()
  })

  it('shows no switch when the Facility offers one language (other_language null)', async () => {
    setup({ consent: 'accepted' }, { language: 'en' })
    expect(await screen.findByRole('heading', { level: 1, name: URGENT_EN })).toBeInTheDocument()
    expect(screen.queryByRole('group', { name: /Language|भाषा/ })).not.toBeInTheDocument()
    expect(document.querySelector('[lang="hi"]')).toBeNull()
  })

  it('shows no switch for staff-assisted intake', async () => {
    setup({ consent: 'accepted', bilingual: true }, { language: 'en', variant: 'staff' })
    expect(await screen.findByRole('heading', { name: URGENT_EN })).toBeInTheDocument()
    expect(screen.queryByRole('group', { name: /Language|भाषा/ })).not.toBeInTheDocument()
  })

  it('shows the voice input labels in the chosen language only', async () => {
    setup({
      consent: 'accepted',
      answers: UP_TO_CONCERN,
      bilingual: true,
      voice: { enabled: true, consented: true },
    })
    await screen.findByRole('heading', { name: CONCERN_HI })
    expect(screen.getByRole('button', { name: 'बोलने के लिए दबाएँ' })).toBeInTheDocument()
    expect(screen.queryByText('Tap to speak')).not.toBeInTheDocument()
  })
})

describe('AI follow-ups in the chosen language', () => {
  it('Hindi session: Hindi question and options; a tap posts the option + its index', async () => {
    const { server, user, tts } = setup(INTERVIEW)
    await answerComplaintHi(user)

    const heading = await screen.findByRole('heading', { name: F1_HI })
    expect(heading.closest('section')).toHaveAttribute('lang', 'hi')
    expect(screen.queryByText(F1_EN)).not.toBeInTheDocument()
    expect(screen.queryByText('Lower belly')).not.toBeInTheDocument()
    expect(tts.spoken.at(-1)).toEqual({
      text: `${F1_HI} विकल्प: पेट के ऊपर, पेट के नीचे।`,
      lang: 'hi-IN',
    })

    await user.click(screen.getByRole('button', { name: 'पेट के नीचे' }))
    await waitFor(() => expect(turnPosts(server)).toHaveLength(1))
    expect(turnPosts(server)[0].body).toEqual({
      answer_state: 'answered',
      value: { choice: 'पेट के नीचे' },
      choice_index: 1,
    })
  })
})

describe('Language switch', () => {
  it('hi → en mid-interview: same turn, nothing lost, everything English, TTS English', async () => {
    const { server, user, tts } = setup({
      ...INTERVIEW,
      followups: [TRANSLATED_FOLLOWUP, { question: 'What does the pain feel like?' }],
    })
    await answerComplaintHi(user)
    await screen.findByRole('heading', { name: F1_HI })
    const nextCalls = server.callsTo('/intake/interview/next', 'GET').length
    const spokenBefore = tts.spoken.length
    expect(switchButton('हिन्दी')).toHaveAttribute('aria-pressed', 'true')

    await user.click(switchButton('English'))

    // Same turn, now in English only (the stored translation); nothing re-asked or re-spoken.
    const heading = await screen.findByRole('heading', { name: F1_EN })
    expect(heading.closest('section')).toHaveAttribute('lang', 'en')
    expect(screen.queryByText(F1_HI)).not.toBeInTheDocument()
    expect(screen.queryByText('पेट के नीचे')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Send answer' })).toBeInTheDocument()
    expect(server.callsTo('/intake/language', 'POST').map((c) => c.body)).toEqual([
      { language: 'en' },
    ])
    expect(server.callsTo('/intake/interview/next', 'GET')).toHaveLength(nextCalls)
    expect(tts.spoken).toHaveLength(spokenBefore)
    expect(switchButton('English')).toHaveAttribute('aria-pressed', 'true')
    expect(server.state.answers.q_concern?.value).toEqual({ text: 'पेट में दर्द' })

    // Repeat speaks the new language only.
    await user.click(screen.getByRole('button', { name: 'Repeat question' }))
    expect(tts.spoken.at(-1)).toEqual({
      text: `${F1_EN} Options: Upper belly, Lower belly.`,
      lang: 'en-IN',
    })

    // The English option is tapped; the stored value stays the original Hindi option + index.
    await user.click(screen.getByRole('button', { name: 'Lower belly' }))
    expect(
      await screen.findByRole('heading', { name: 'What does the pain feel like?' }),
    ).toBeInTheDocument()
    expect(turnPosts(server)[0].body).toEqual({
      answer_state: 'answered',
      value: { choice: 'पेट के नीचे' },
      choice_index: 1,
    })
    const history = screen.getByRole('list', { name: 'Your answers about your problem' })
    expect(within(history).getByText('Lower belly')).toBeInTheDocument()
    expect(within(history).getByText(F1_EN)).toBeInTheDocument()
  })

  it('keeps the step and a typed draft on a fixed question', async () => {
    const { server, user } = setup({ consent: 'accepted', answers: UP_TO_CONCERN, bilingual: true })
    await screen.findByRole('heading', { name: CONCERN_HI })
    await user.type(screen.getByRole('textbox'), 'Sir dard')
    await user.click(switchButton('English'))

    expect(await screen.findByRole('heading', { level: 1, name: CONCERN_EN })).toBeInTheDocument()
    expect(screen.queryByText(CONCERN_HI)).not.toBeInTheDocument()
    expect(screen.getByRole('textbox')).toHaveValue('Sir dard')
    expect(screen.getByRole('button', { name: 'Next' })).toBeInTheDocument()
    expect(server.saves()).toHaveLength(0)
  })

  it('tells the patient when the switch fails and keeps the language', async () => {
    const { server, user } = setup({ consent: 'accepted', bilingual: true })
    await screen.findByRole('heading', { name: URGENT_HI })
    server.fetchMock.mockImplementationOnce(
      async () =>
        new Response(
          JSON.stringify({ error: { code: 'unavailable', message: 'x', request_id: 'r' } }),
          { status: 503, headers: { 'Content-Type': 'application/json' } },
        ),
    )
    await user.click(switchButton('English'))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'भाषा नहीं बदली गई। कृपया दोबारा कोशिश करें।',
    )
    expect(screen.getByRole('heading', { name: URGENT_HI })).toBeInTheDocument()
  })

  it('is disabled while an answer is being saved', async () => {
    const { server, user } = setup({ consent: 'accepted', answers: UP_TO_CONCERN, bilingual: true })
    await screen.findByRole('heading', { name: CONCERN_HI })
    await user.type(screen.getByRole('textbox'), 'Sir dard')
    let release: () => void = () => undefined
    const original = server.fetchMock.getMockImplementation()
    server.fetchMock.mockImplementationOnce(
      (input, init) =>
        new Promise<Response>((resolve) => {
          release = () => resolve(original!(input as RequestInfo, init) as unknown as Response)
        }),
    )
    await user.click(screen.getByRole('button', { name: /आगे/ }))
    await waitFor(() => expect(switchButton('English')).toBeDisabled())
    await act(async () => release())
    await screen.findByRole('heading', { name: ONSET_HI })
    expect(switchButton('English')).toBeEnabled()
  })

  it('is disabled while recording', async () => {
    const { user } = setup({
      consent: 'accepted',
      answers: UP_TO_CONCERN,
      bilingual: true,
      voice: { enabled: true, consented: true },
    })
    await screen.findByRole('heading', { name: CONCERN_HI })
    await user.click(screen.getByRole('button', { name: 'बोलने के लिए दबाएँ' }))
    expect(await screen.findByRole('button', { name: 'रोकने के लिए दबाएँ' })).toBeInTheDocument()
    expect(switchButton('English')).toBeDisabled()
  })

  it('is disabled while the next follow-up is being asked for (F1)', async () => {
    const { server, user } = setup(INTERVIEW)
    server.state.deferInterviewNext = true
    await answerComplaintHi(user)
    expect(await screen.findByText('अगला प्रश्न आ रहा है…')).toBeInTheDocument()
    const english = switchButton('English')
    expect(english).toBeDisabled()
    await user.click(english)
    expect(server.callsTo('/intake/language', 'POST')).toHaveLength(0)

    server.releaseInterviewNext()
    await screen.findByRole('heading', { name: F1_HI })
    expect(english).toBeEnabled()
  })

  it('stays disabled after the client timeout until the late request settles (F1)', async () => {
    const { server, user } = setup(INTERVIEW)
    server.state.deferInterviewNext = true
    await answerComplaintHi(user)
    await screen.findByText('अगला प्रश्न आ रहा है…')
    // Past the 10 s client timeout: back to the fixed questions, server still generating.
    await act(async () => {
      vi.advanceTimersByTime(10_500)
    })
    await screen.findByRole('heading', { name: ONSET_HI })
    const english = switchButton('English')
    expect(english).toBeDisabled()

    await act(async () => {
      server.releaseInterviewNext()
    })
    await waitFor(() => expect(english).toBeEnabled())
  })

  it('does not speak again by itself when voices load after a switch (F8)', async () => {
    const tts = createFakeTts()
    const { user } = setup(INTERVIEW, { tts })
    await answerComplaintHi(user)
    await screen.findByRole('heading', { name: F1_HI })
    // No English voice yet: switching must not speak; voices arriving later must not either.
    tts.available = false
    await user.click(switchButton('English'))
    await screen.findByRole('heading', { name: F1_EN })
    const spoken = tts.spoken.length
    act(() => tts.setAvailable(true))
    expect(tts.spoken).toHaveLength(spoken)
    await user.click(screen.getByRole('button', { name: 'Repeat question' }))
    expect(tts.spoken.at(-1)?.lang).toBe('en-IN')
  })
})
