import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { installFakeMedia, uninstallFakeMedia } from '../voice/testing/fakeMedia'
import { IntakeFlow, type FlowVariant } from './IntakeFlow'
import {
  MOCK_TRANSCRIPT_EN,
  createFakeIntakeServer,
  type FakeServerOptions,
} from './testing/fakeIntakeServer'
import type { SavedAnswer } from './types'

function setup(options: FakeServerOptions, variant: FlowVariant = 'kiosk') {
  const server = createFakeIntakeServer(options)
  const onFinished = vi.fn()
  const onExpired = vi.fn()
  const user = userEvent.setup()
  render(
    <IntakeFlow
      token={server.state.token}
      initialSession={server.view()}
      variant={variant}
      onFinished={onFinished}
      onExpired={onExpired}
    />,
  )
  return { server, user, onFinished }
}

const Q = {
  urgent: 'Do you have any of these right now?',
  concern: 'What is the main problem that brought you here today? Please use your own words.',
  onset: 'How long have you had this problem?',
  change: 'Since it started, is it getting better, worse, or staying the same?',
  meds: 'Which medicines? Write the names as they appear on the strip or bottle, if you can.',
}

const VOICE_ON = { enabled: true, consented: true } as const
const UP_TO_CONCERN: Record<string, SavedAnswer> = {
  q_urgent: { answer_id: 'a1', answer_state: 'answered', value: { choices: ['none'] } },
}
const UP_TO_CHANGE: Record<string, SavedAnswer> = {
  q_urgent: { answer_id: 'a1', answer_state: 'dont_know', value: null },
  q_concern: { answer_id: 'a2', answer_state: 'answered', value: { text: 'Pain in knee' } },
  q_onset: { answer_id: 'a3', answer_state: 'answered', value: { amount: 3, unit: 'days' } },
}

const heading = (name: string) => screen.findByRole('heading', { name })

async function speak(user: ReturnType<typeof userEvent.setup>, label = /Tap to speak/) {
  await user.click(await screen.findByRole('button', { name: label }))
  await user.click(await screen.findByRole('button', { name: /Tap to stop/ }))
}

beforeEach(() => {
  installFakeMedia()
})

afterEach(() => {
  uninstallFakeMedia()
})

describe('Intake — voice agreement', () => {
  it('asks after the privacy notice, says the recording is deleted, and records the choice', async () => {
    const { server, user } = setup({ consent: null, voice: { enabled: true, consented: null } })
    await user.click(screen.getByRole('button', { name: 'English' }))
    await user.click(await screen.findByRole('button', { name: 'I agree' }))

    expect(await heading('Answer by speaking?')).toHaveFocus()
    expect(
      screen.getByText('The recording is deleted after it is turned into text.'),
    ).toBeInTheDocument()
    expect(screen.getByText('You can always type your answers instead.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Yes, I will speak' }))

    expect(await heading(Q.urgent)).toBeInTheDocument()
    expect(server.callsTo('/intake/voice-consent')[0].body).toEqual({ decision: 'accepted' })
    expect(server.callsTo('/intake/voice-consent')[0].token).toBe('tok-secret-1')
  })

  it('says honestly when the hospital keeps recordings; declining means typing only', async () => {
    const { server, user } = setup({
      consent: 'accepted',
      answers: UP_TO_CONCERN,
      voice: { enabled: true, consented: null, retain_audio: true },
    })
    await heading('Answer by speaking?')
    expect(
      screen.getByText('The hospital keeps a copy of the recording with your answers.'),
    ).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'No, I will type' }))

    expect(await heading(Q.concern)).toBeInTheDocument()
    expect(server.callsTo('/intake/voice-consent')[0].body).toEqual({ decision: 'declined' })
    expect(screen.getByRole('textbox', { name: Q.concern })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Tap to speak/ })).not.toBeInTheDocument()
  })

  it('never blocks intake: declining still continues when the choice cannot be saved', async () => {
    const { server, user } = setup({
      consent: 'accepted',
      voice: { enabled: true, consented: null },
    })
    server.state.failVoiceConsent = true
    await user.click(await screen.findByRole('button', { name: 'No, I will type' }))
    expect(await heading(Q.urgent)).toBeInTheDocument()
  })

  it('is not shown when voice is off for the Facility', async () => {
    setup({ consent: 'accepted', voice: { enabled: false, consented: null } })
    expect(await heading(Q.urgent)).toBeInTheDocument()
    expect(screen.queryByText('Answer by speaking?')).not.toBeInTheDocument()
  })

  it('addresses the staff member in staff-assisted intake', async () => {
    const { user, server } = setup(
      { consent: 'accepted', voice: { enabled: true, consented: null } },
      'staff',
    )
    expect(await heading('Voice recording — ask the patient first')).toBeInTheDocument()
    expect(
      screen.getByText(/Ask the patient \(or the person answering\) whether they agree/),
    ).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'The patient agrees' }))
    await heading(Q.urgent)
    expect(server.callsTo('/intake/voice-consent')[0].body).toEqual({ decision: 'accepted' })
  })

  it('shows the voice agreement in Hindi', async () => {
    const { user } = setup({ consent: null, voice: { enabled: true, consented: null } })
    await user.click(screen.getByRole('button', { name: 'हिन्दी' }))
    await user.click(await screen.findByRole('button', { name: 'मैं सहमत हूँ' }))
    expect(await heading('बोलकर जवाब देना चाहेंगे?')).toBeInTheDocument()
    expect(screen.getByText('लिखे जाने के बाद रिकॉर्डिंग मिटा दी जाती है।')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'नहीं, मैं लिखूँगा/लिखूँगी' })).toBeInTheDocument()
  })
})

describe('Intake — voice answers', () => {
  it('puts the transcript in the text box as a draft that must be checked, then saves it with the transcript id', async () => {
    const { server, user } = setup({ consent: 'accepted', answers: UP_TO_CONCERN, voice: VOICE_ON })
    await heading(Q.concern)
    expect(screen.getByText('Or speak your answer')).toBeInTheDocument()

    await speak(user)
    const box = screen.getByRole('textbox', { name: Q.concern })
    await waitFor(() => expect(box).toHaveValue(MOCK_TRANSCRIPT_EN))
    expect(screen.getByText('Check the text. Change anything that is wrong.')).toBeInTheDocument()
    expect(box).toHaveAccessibleDescription(/Check the text/)
    // The audio upload went to the voice endpoint for this question, in the intake language.
    const upload = server.state.calls.find((c) => c.path === '/intake/voice/q_concern')
    expect(upload?.query).toBe('?language=en')
    expect(upload?.body).toBeInstanceOf(Blob)

    // The patient edits the draft.
    await user.type(box, ' Also swelling.')

    // Next alone does not accept an unchecked transcript.
    await user.click(screen.getByRole('button', { name: /Next/ }))
    expect(screen.getByRole('alert')).toHaveTextContent('Please check the text from your voice.')
    expect(server.saves()).toHaveLength(0)

    await user.click(screen.getByRole('button', { name: 'Correct — use this' }))
    expect(await heading(Q.onset)).toBeInTheDocument()
    expect(server.saves()[0].body).toEqual({
      answer_state: 'answered',
      value: { text: `${MOCK_TRANSCRIPT_EN} Also swelling.` },
      voice_transcript_id: 'vt-1',
    })

    // Going back and re-saving is a typed correction: the used transcript is not sent again.
    await user.click(screen.getByRole('button', { name: /Back/ }))
    await heading(Q.concern)
    await user.click(screen.getByRole('button', { name: /Next/ }))
    await heading(Q.onset)
    expect(server.saves()[1].body).toEqual({
      answer_state: 'answered',
      value: { text: `${MOCK_TRANSCRIPT_EN} Also swelling.` },
    })
  })

  it('"Say again" replaces the text and discards the earlier transcript', async () => {
    const { server, user } = setup({ consent: 'accepted', answers: UP_TO_CONCERN, voice: VOICE_ON })
    server.state.transcriptTexts.push('Head hurts', 'Headache for two days')
    await heading(Q.concern)
    const box = screen.getByRole('textbox', { name: Q.concern })

    await speak(user)
    await waitFor(() => expect(box).toHaveValue('Head hurts'))
    await speak(user, /Say again/)
    await waitFor(() => expect(box).toHaveValue('Headache for two days'))
    await waitFor(() =>
      expect(server.callsTo('/intake/voice-transcripts/vt-1/discard', 'POST')).toHaveLength(1),
    )

    await user.click(screen.getByRole('button', { name: 'Correct — use this' }))
    await heading(Q.onset)
    expect(server.saves()[0].body).toMatchObject({ voice_transcript_id: 'vt-2' })
  })

  it('"Type instead" clears the transcript, focuses the box and saves a typed answer', async () => {
    const { server, user } = setup({ consent: 'accepted', answers: UP_TO_CONCERN, voice: VOICE_ON })
    await heading(Q.concern)
    await speak(user)
    const box = screen.getByRole('textbox', { name: Q.concern })
    await waitFor(() => expect(box).toHaveValue(MOCK_TRANSCRIPT_EN))

    await user.click(screen.getByRole('button', { name: 'Type instead' }))
    expect(box).toHaveValue('')
    expect(box).toHaveFocus()
    expect(screen.queryByText('Check the text. Change anything that is wrong.')).not.toBeInTheDocument()
    await waitFor(() =>
      expect(server.callsTo('/intake/voice-transcripts/vt-1/discard', 'POST')).toHaveLength(1),
    )

    await user.type(box, 'Fever')
    await user.click(screen.getByRole('button', { name: /Next/ }))
    await heading(Q.onset)
    expect(server.saves()[0].body).toEqual({ answer_state: 'answered', value: { text: 'Fever' } })
  })

  it('asks to check medicine names carefully on the medicines question', async () => {
    const { user } = setup({
      consent: 'accepted',
      voice: VOICE_ON,
      answers: {
        ...UP_TO_CHANGE,
        q_change: { answer_state: 'answered', value: { choice: 'same' } },
        q_meds_any: { answer_state: 'answered', value: { choice: 'yes' } },
      },
    })
    await heading(Q.meds)
    await speak(user)
    expect(await screen.findByText('Please check the medicine names carefully.')).toBeInTheDocument()
  })

  it('locks Next and Back while recording', async () => {
    const { user } = setup({ consent: 'accepted', answers: UP_TO_CONCERN, voice: VOICE_ON })
    await heading(Q.concern)
    await user.click(screen.getByRole('button', { name: /Tap to speak/ }))
    await screen.findByRole('button', { name: /Tap to stop/ })
    expect(screen.getByRole('button', { name: /Next/ })).toBeDisabled()
    expect(screen.getByRole('button', { name: /Back/ })).toBeDisabled()
    // Asking for help is never blocked.
    expect(screen.getByRole('button', { name: /Ask staff for help/ })).toBeEnabled()
    await user.click(screen.getByRole('button', { name: /Tap to stop/ }))
    await waitFor(() => expect(screen.getByRole('button', { name: /Next/ })).toBeEnabled())
  })

  it('explains a failed transcription in plain language and keeps typing possible', async () => {
    const { server, user } = setup({ consent: 'accepted', answers: UP_TO_CONCERN, voice: VOICE_ON })
    server.state.voiceUploadError = { status: 502, code: 'stt_failed', message: 'x' }
    await heading(Q.concern)
    await speak(user)
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'We could not turn the recording into text. Please try again or type your answer.',
    )
    await user.type(screen.getByRole('textbox', { name: Q.concern }), 'Cough')
    await user.click(screen.getByRole('button', { name: /Next/ }))
    await heading(Q.onset)
  })

  it('shows no microphone on choice questions', async () => {
    setup({ consent: 'accepted', voice: VOICE_ON })
    await heading(Q.urgent)
    expect(screen.queryByRole('button', { name: /Tap to speak/ })).not.toBeInTheDocument()
  })
})

describe('Intake — chat view', () => {
  it('is the default on the patient phone: bubbles, disclaimer, answer states in words', async () => {
    setup({ consent: 'accepted', answers: UP_TO_CHANGE }, 'phone')
    expect(await heading(Q.change)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Chat view' })).toHaveAttribute('aria-pressed', 'true')
    expect(
      screen.getByText('Automated questions from the hospital — not a doctor'),
    ).toBeInTheDocument()

    const conversation = screen.getByRole('list', { name: 'Your answers so far' })
    expect(within(conversation).getByText(Q.urgent)).toBeInTheDocument()
    expect(within(conversation).getByText('Don’t know')).toBeInTheDocument()
    expect(within(conversation).getByText('Pain in knee')).toBeInTheDocument()
    expect(within(conversation).getByText('3 Days')).toBeInTheDocument()
    expect(within(conversation).getAllByRole('button', { name: /^Change:/ })).toHaveLength(3)
    // The current question keeps its normal controls.
    expect(screen.getByRole('radio', { name: 'Getting worse' })).toBeInTheDocument()
    expect(screen.getByRole('progressbar', { name: 'Question 4 of 9' })).toBeInTheDocument()
  })

  it('goes back to an earlier question from its "Change" button and continues from there', async () => {
    const { server, user } = setup({ consent: 'accepted', answers: UP_TO_CHANGE }, 'phone')
    await heading(Q.change)
    await user.click(screen.getByRole('button', { name: `Change: ${Q.concern}` }))

    expect(await heading(Q.concern)).toHaveFocus()
    expect(screen.getByRole('textbox', { name: Q.concern })).toHaveValue('Pain in knee')
    // Only the questions before the one being edited stay in the conversation.
    const conversation = screen.getByRole('list', { name: 'Your answers so far' })
    expect(within(conversation).queryByText('Pain in knee')).not.toBeInTheDocument()

    await user.clear(screen.getByRole('textbox', { name: Q.concern }))
    await user.type(screen.getByRole('textbox', { name: Q.concern }), 'Knee swelling')
    await user.click(screen.getByRole('button', { name: /Next/ }))
    await heading(Q.onset)
    expect(server.saves()[0].body).toEqual({
      answer_state: 'answered',
      value: { text: 'Knee swelling' },
    })
    expect(screen.getByText('Knee swelling')).toBeInTheDocument()
  })

  it('tapping an answer bubble also goes back to it', async () => {
    const { user } = setup({ consent: 'accepted', answers: UP_TO_CHANGE }, 'phone')
    await heading(Q.change)
    await user.click(screen.getByText('Pain in knee'))
    expect(await heading(Q.concern)).toBeInTheDocument()
  })

  it('switches between chat view and one question per screen at any time', async () => {
    const { user } = setup({ consent: 'accepted', answers: UP_TO_CHANGE }, 'kiosk')
    await heading(Q.change)
    // Kiosk default: one question per screen.
    expect(screen.getByRole('button', { name: 'One question per screen' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    expect(screen.queryByRole('list', { name: 'Your answers so far' })).not.toBeInTheDocument()

    await user.click(screen.getByRole('radio', { name: 'Getting worse' }))
    await user.click(screen.getByRole('button', { name: 'Chat view' }))
    expect(screen.getByRole('list', { name: 'Your answers so far' })).toBeInTheDocument()
    // The unsaved choice survives the switch.
    expect(screen.getByRole('radio', { name: 'Getting worse' })).toBeChecked()

    await user.click(screen.getByRole('button', { name: 'One question per screen' }))
    expect(screen.queryByRole('list', { name: 'Your answers so far' })).not.toBeInTheDocument()
  })

  it('defaults to one question per screen for staff-assisted intake', async () => {
    setup({ consent: 'accepted', answers: UP_TO_CHANGE }, 'staff')
    await heading(Q.change)
    expect(screen.queryByRole('list', { name: 'Your answers so far' })).not.toBeInTheDocument()
  })

  it('renders the conversation and chat labels in Hindi', async () => {
    const server = createFakeIntakeServer({ consent: 'accepted', answers: UP_TO_CHANGE })
    server.state.language = 'hi'
    render(
      <IntakeFlow
        token={server.state.token}
        initialSession={server.view()}
        variant="phone"
        onFinished={vi.fn()}
        onExpired={vi.fn()}
      />,
    )
    await heading('शुरू होने के बाद से यह बेहतर हो रहा है, बदतर हो रहा है, या वैसा ही है?')
    const conversation = screen.getByRole('list', { name: 'अब तक के आपके जवाब' })
    expect(within(conversation).getByText('पता नहीं')).toBeInTheDocument()
    expect(screen.getByText('अस्पताल के तय किए गए प्रश्न — यह डॉक्टर नहीं है')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'बातचीत की तरह' })).toBeInTheDocument()
  })
})

describe('Intake — privacy', () => {
  it('writes nothing to localStorage or sessionStorage during voice and chat use', async () => {
    const setItem = vi.spyOn(Storage.prototype, 'setItem')
    const { user } = setup({ consent: 'accepted', answers: UP_TO_CONCERN, voice: VOICE_ON }, 'phone')
    await heading(Q.concern)
    await speak(user)
    await user.click(await screen.findByRole('button', { name: 'Correct — use this' }))
    await heading(Q.onset)
    await user.click(screen.getByRole('button', { name: 'One question per screen' }))
    await user.click(screen.getByRole('button', { name: 'Chat view' }))

    expect(setItem).not.toHaveBeenCalled()
    expect(window.localStorage.length).toBe(0)
    expect(window.sessionStorage.length).toBe(0)
    expect(document.body.textContent ?? '').not.toMatch(
      /you are (fine|safe|ok)|no problem|nothing serious/i,
    )
  })
})
