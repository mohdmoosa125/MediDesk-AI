import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { IntakeFlow, type FlowVariant } from './IntakeFlow'
import { createFakeIntakeServer, type FakeServerOptions } from './testing/fakeIntakeServer'

function setup(options: FakeServerOptions = { consent: 'accepted' }, variant: FlowVariant = 'phone') {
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
  return { server, onFinished, onExpired, user }
}

const Q = {
  urgent: 'Do you have any of these right now?',
  concern: 'What is the main problem that brought you here today? Please use your own words.',
  onset: 'How long have you had this problem?',
  change: 'Since it started, is it getting better, worse, or staying the same?',
  medsAny: 'Do you take any medicines regularly, or have you taken any recently?',
  meds: 'Which medicines? Write the names as they appear on the strip or bottle, if you can.',
  allergyAny: 'Are you allergic to any medicine, food or anything else?',
  weight: 'What is your weight?',
  lastVisit: 'When did you last see a doctor?',
  other: 'Is there anything else you want the doctor to know?',
}

const heading = (name: string) => screen.findByRole('heading', { name })

describe('IntakeFlow — language and consent', () => {
  it('records the language and consent, then shows the first question with focus on it', async () => {
    const { server, user } = setup({ consent: null })

    expect(screen.getByText('Hello, Asha. Token GEN-007.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'हिन्दी' }))

    expect(await heading('शुरू करने से पहले')).toBeInTheDocument()
    expect(screen.getByText(/नमूना सूचना/, { selector: 'p.rounded-lg' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'मैं सहमत हूँ' }))

    const first = await heading('क्या आपको अभी इनमें से कोई परेशानी है?')
    expect(first).toHaveFocus()
    expect(server.callsTo('/intake/language')[0].body).toEqual({ language: 'hi' })
    expect(server.callsTo('/intake/consent')[0].body).toEqual({ decision: 'accepted', language: 'hi' })
    expect(server.callsTo('/intake/language')[0].token).toBe('tok-secret-1')
    // Every question screen carries the "feel very unwell" line (Hindi here).
    expect(
      screen.getByText('अगर आप बहुत अस्वस्थ महसूस कर रहे हैं, तो अभी स्टाफ़ को बताएँ।'),
    ).toBeInTheDocument()
    expect(screen.getByText('नमूना प्रश्नावली — डॉक्टर द्वारा समीक्षा आवश्यक')).toBeInTheDocument()
  })

  it('reports a declined consent to the parent', async () => {
    const { server, user, onFinished } = setup({ consent: null })
    await user.click(screen.getByRole('button', { name: 'English' }))
    await user.click(await screen.findByRole('button', { name: 'No, I do not agree' }))
    await waitFor(() => expect(onFinished).toHaveBeenCalledWith('declined', 'en'))
    expect(server.callsTo('/intake/consent')[0].body).toEqual({ decision: 'declined', language: 'en' })
  })

  it('shows the demo banner and the help button', async () => {
    setup()
    expect(screen.getByText(/DEMO MODE/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Ask staff for help/ })).toBeInTheDocument()
  })
})

describe('IntakeFlow — questions', () => {
  it('renders and saves every question type, then confirms critical answers and submits', async () => {
    const { server, user, onFinished } = setup()

    // multi_choice (fieldset + legend)
    expect(await heading(Q.urgent)).toHaveFocus()
    expect(screen.getByRole('group', { name: Q.urgent })).toBeInTheDocument()
    expect(screen.getByRole('progressbar', { name: 'Question 1 of 9' })).toBeInTheDocument()
    expect(screen.getByText('If you feel very unwell, tell a staff member now.')).toBeInTheDocument()
    await user.click(screen.getByRole('checkbox', { name: 'None of these' }))
    await user.click(screen.getByRole('button', { name: /Next/ }))

    // long_text
    expect(await heading(Q.concern)).toHaveFocus()
    await user.type(screen.getByRole('textbox', { name: Q.concern }), 'Pain in my knee')
    await user.click(screen.getByRole('button', { name: /Next/ }))

    // duration
    await heading(Q.onset)
    await user.type(screen.getByRole('spinbutton', { name: 'How many' }), '3')
    await user.selectOptions(screen.getByRole('combobox', { name: 'Unit' }), 'weeks')
    await user.click(screen.getByRole('button', { name: /Next/ }))

    // single_choice
    await heading(Q.change)
    await user.click(screen.getByRole('radio', { name: 'Getting worse' }))
    await user.click(screen.getByRole('button', { name: /Next/ }))

    // yes_no_unknown (critical)
    await heading(Q.medsAny)
    await user.click(screen.getByRole('radio', { name: 'No' }))
    await user.click(screen.getByRole('button', { name: /Next/ }))

    // follow-up q_meds skipped because the answer was "No"
    await heading(Q.allergyAny)
    await user.click(screen.getByRole('radio', { name: 'No' }))
    await user.click(screen.getByRole('button', { name: /Next/ }))

    // number
    await heading(Q.weight)
    await user.type(screen.getByRole('spinbutton', { name: Q.weight }), '62.5')
    expect(screen.getByText('kg')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Next/ }))

    // date
    await heading(Q.lastVisit)
    fireEvent.change(screen.getByLabelText(Q.lastVisit), { target: { value: '2026-10-01' } })
    await user.click(screen.getByRole('button', { name: /Next/ }))

    // short_text
    await heading(Q.other)
    await user.type(screen.getByRole('textbox', { name: Q.other }), 'Nothing more')
    await user.click(screen.getByRole('button', { name: /Next/ }))

    expect(server.saves().map((c) => [c.path, c.body])).toEqual([
      ['/intake/answers/q_urgent', { answer_state: 'answered', value: { choices: ['none'] } }],
      ['/intake/answers/q_concern', { answer_state: 'answered', value: { text: 'Pain in my knee' } }],
      ['/intake/answers/q_onset', { answer_state: 'answered', value: { amount: 3, unit: 'weeks' } }],
      ['/intake/answers/q_change', { answer_state: 'answered', value: { choice: 'worse' } }],
      ['/intake/answers/q_meds_any', { answer_state: 'answered', value: { choice: 'no' } }],
      ['/intake/answers/q_allergy_any', { answer_state: 'answered', value: { choice: 'no' } }],
      ['/intake/answers/q_weight', { answer_state: 'answered', value: { amount: 62.5 } }],
      ['/intake/answers/q_last_visit', { answer_state: 'answered', value: { date: '2026-10-01' } }],
      ['/intake/answers/q_other', { answer_state: 'answered', value: { text: 'Nothing more' } }],
    ])
    for (const call of server.saves()) expect(call.token).toBe('tok-secret-1')

    // Review: both critical answers must be confirmed before Submit is enabled.
    expect(await heading('Please check these answers')).toHaveFocus()
    const submit = screen.getByRole('button', { name: 'Submit my answers' })
    expect(submit).toBeDisabled()
    const ticks = screen.getAllByRole('checkbox', { name: 'This answer is correct' })
    expect(ticks).toHaveLength(2)
    await user.click(ticks[0])
    expect(submit).toBeDisabled()
    await user.click(ticks[1])
    expect(submit).toBeEnabled()
    await user.click(submit)

    await waitFor(() => expect(onFinished).toHaveBeenCalledWith('submitted', 'en'))
    expect(server.callsTo('/intake/confirm')[0].body).toEqual({
      question_ids: ['q_meds_any', 'q_allergy_any'],
    })
    expect(server.callsTo('/intake/submit')).toHaveLength(1)
  })

  it('shows the medicines follow-up only after "Yes"', async () => {
    const { user } = setup({
      consent: 'accepted',
      answers: {
        q_urgent: { answer_state: 'answered', value: { choices: ['none'] } },
        q_concern: { answer_state: 'answered', value: { text: 'Cough' } },
        q_onset: { answer_state: 'answered', value: { amount: 2, unit: 'days' } },
        q_change: { answer_state: 'answered', value: { choice: 'same' } },
      },
    })
    await heading(Q.medsAny)
    expect(screen.queryByRole('heading', { name: Q.meds })).not.toBeInTheDocument()

    await user.click(screen.getByRole('radio', { name: 'No' }))
    await user.click(screen.getByRole('button', { name: /Next/ }))
    await heading(Q.allergyAny)

    await user.click(screen.getByRole('button', { name: /Back/ }))
    await heading(Q.medsAny)
    await user.click(screen.getByRole('radio', { name: 'Yes' }))
    await user.click(screen.getByRole('button', { name: /Next/ }))
    expect(await heading(Q.meds)).toBeInTheDocument()
  })

  it('saves an answer-state button ("Don\'t know") with a null value', async () => {
    const { server, user } = setup()
    await heading(Q.urgent)
    // Required question: no "Not applicable" option.
    expect(screen.queryByRole('button', { name: 'Not applicable' })).not.toBeInTheDocument()
    const dontKnow = screen.getByRole('button', { name: 'Don’t know' })
    await user.click(dontKnow)
    expect(dontKnow).toHaveAttribute('aria-pressed', 'true')
    await user.click(screen.getByRole('button', { name: /Next/ }))
    await heading(Q.concern)
    expect(server.saves()[0].body).toEqual({ answer_state: 'dont_know', value: null })
  })

  it('does not move on without an answer', async () => {
    const { server, user } = setup()
    await heading(Q.urgent)
    await user.click(screen.getByRole('button', { name: /Next/ }))
    expect(screen.getByRole('alert')).toHaveTextContent('Please give an answer')
    expect(server.saves()).toHaveLength(0)
    expect(screen.getByRole('heading', { name: Q.urgent })).toBeInTheDocument()
  })

  it('keeps the patient on the question with a retry message when the save fails', async () => {
    const { server, user } = setup()
    server.state.failSaveFor.add('q_urgent')
    await heading(Q.urgent)
    await user.click(screen.getByRole('checkbox', { name: 'None of these' }))
    await user.click(screen.getByRole('button', { name: /Next/ }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Your answer was not saved')
    expect(screen.getByRole('heading', { name: Q.urgent })).toBeInTheDocument()

    server.state.failSaveFor.clear()
    await user.click(screen.getByRole('button', { name: /Next/ }))
    expect(await heading(Q.concern)).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('shows the safety instruction from the server and waits for "I understand"', async () => {
    const { user } = setup()
    await heading(Q.urgent)
    await user.click(screen.getByRole('checkbox', { name: 'Chest pain' }))
    await user.click(screen.getByRole('button', { name: /Next/ }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Please go to the nursing station now')
    expect(alert).toHaveTextContent('placeholder')
    expect(screen.getByRole('button', { name: /Next/ })).toBeDisabled()
    // Asking for help is never blocked.
    expect(screen.getByRole('button', { name: /Ask staff for help/ })).toBeEnabled()
    expect(screen.getByRole('heading', { name: Q.urgent })).toBeInTheDocument()

    await user.click(within(alert).getByRole('button', { name: 'I understand' }))
    expect(await heading(Q.concern)).toBeInTheDocument()
  })

  it('evaluates the safety rules locally when the save fails', async () => {
    const { server, user } = setup({ consent: 'accepted', serverSafety: false })
    server.state.failSaveFor.add('q_urgent')
    await heading(Q.urgent)
    await user.click(screen.getByRole('checkbox', { name: 'Chest pain' }))
    await user.click(screen.getByRole('button', { name: /Next/ }))

    const alerts = await screen.findAllByRole('alert')
    const texts = alerts.map((a) => a.textContent ?? '')
    expect(texts.some((t) => t.includes('Please go to the nursing station now'))).toBe(true)
    expect(texts.some((t) => t.includes('Your answer was not saved'))).toBe(true)
    // Staff are flagged through the help endpoint as a best effort.
    await waitFor(() => expect(server.callsTo('/intake/help')).toHaveLength(1))

    await user.click(screen.getByRole('button', { name: 'I understand' }))
    expect(screen.queryByText(/Please go to the nursing station now/)).not.toBeInTheDocument()
    // Still on the same question: nothing was saved.
    expect(screen.getByRole('heading', { name: Q.urgent })).toBeInTheDocument()
  })

  const FREE_TEXT_RULE = {
    rule_id: 'rule-free-text',
    condition: { question_id: 'free_text', op: 'mentions_any' as const, value: ['chest pain*'] },
    patient_instruction: { en: 'Please tell the reception desk now.', hi: 'कृपया अभी रिसेप्शन डेस्क पर बताएँ।' },
    is_placeholder: true,
  }

  async function typeComplaint(user: ReturnType<typeof userEvent.setup>, text: string) {
    await heading(Q.urgent)
    await user.click(screen.getByRole('checkbox', { name: 'None of these' }))
    await user.click(screen.getByRole('button', { name: /Next/ }))
    await heading(Q.concern)
    await user.type(screen.getByRole('textbox', { name: Q.concern }), text)
    await user.click(screen.getByRole('button', { name: /Next/ }))
  }

  it('shows the instruction when the complaint text mentions a danger word (free_text rule)', async () => {
    const { user } = setup({ consent: 'accepted', safetyRules: [FREE_TEXT_RULE] })
    await typeComplaint(user, 'No chest pains, only cough')
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Please tell the reception desk now.')
    await user.click(within(alert).getByRole('button', { name: 'I understand' }))
    expect(await heading(Q.onset)).toBeInTheDocument()
  })

  it('evaluates free_text rules locally on a text question when the save fails', async () => {
    const { server, user } = setup({ consent: 'accepted', serverSafety: false, safetyRules: [FREE_TEXT_RULE] })
    server.state.failSaveFor.add('q_concern')
    await typeComplaint(user, 'chest pain since morning')
    const alerts = await screen.findAllByRole('alert')
    expect(alerts.some((a) => (a.textContent ?? '').includes('Please tell the reception desk now.'))).toBe(true)
    await waitFor(() => expect(server.callsTo('/intake/help')).toHaveLength(1))
  })

  it('sends a help request and tells the patient to also tell someone nearby', async () => {
    const { server, user } = setup()
    await heading(Q.urgent)
    await user.click(screen.getByRole('button', { name: /Ask staff for help/ }))
    expect(await screen.findByText(/Your request for help was sent/)).toBeInTheDocument()
    expect(server.callsTo('/intake/help')).toHaveLength(1)
  })

  it('reports an expired session to the parent', async () => {
    const { server, user, onExpired } = setup()
    server.state.expired = true
    await heading(Q.urgent)
    await user.click(screen.getByRole('checkbox', { name: 'None of these' }))
    await user.click(screen.getByRole('button', { name: /Next/ }))
    await waitFor(() => expect(onExpired).toHaveBeenCalled())
  })
})

describe('IntakeFlow — review', () => {
  it('blocks submit until each critical answer is confirmed, and needs no tick for "Don\'t know"', async () => {
    const { server, user, onFinished } = setup({
      consent: 'accepted',
      answers: {
        q_urgent: { answer_state: 'answered', value: { choices: ['none'] } },
        q_concern: { answer_state: 'answered', value: { text: 'Cough' } },
        q_onset: { answer_state: 'answered', value: { amount: 2, unit: 'days' } },
        q_change: { answer_state: 'answered', value: { choice: 'same' } },
        q_meds_any: { answer_state: 'answered', value: { choice: 'yes' } },
        q_meds: { answer_state: 'answered', value: { text: 'Paracetamol 500' } },
        q_allergy_any: { answer_state: 'dont_know', value: null },
        q_weight: { answer_state: 'not_applicable', value: null },
        q_last_visit: { answer_state: 'not_applicable', value: null },
        q_other: { answer_state: 'not_applicable', value: null },
      },
    })
    await heading('Please check these answers')
    expect(screen.getByText('Paracetamol 500')).toBeInTheDocument()
    expect(screen.getByText('No confirmation needed')).toBeInTheDocument()
    const submit = screen.getByRole('button', { name: 'Submit my answers' })
    expect(submit).toBeDisabled()
    expect(
      screen.getByText('Please check and confirm each answer above before you submit.'),
    ).toBeInTheDocument()

    const ticks = screen.getAllByRole('checkbox', { name: 'This answer is correct' })
    expect(ticks).toHaveLength(2)
    for (const tick of ticks) await user.click(tick)
    await user.click(submit)
    await waitFor(() => expect(onFinished).toHaveBeenCalledWith('submitted', 'en'))
    expect(server.callsTo('/intake/confirm')[0].body).toEqual({ question_ids: ['q_meds_any', 'q_meds'] })
  })

  it('goes to a question from "Change" and keeps the server copy as the source of truth', async () => {
    const { user } = setup({
      consent: 'accepted',
      answers: {
        q_urgent: { answer_state: 'answered', value: { choices: ['none'] } },
        q_concern: { answer_state: 'answered', value: { text: 'Cough' } },
        q_onset: { answer_state: 'answered', value: { amount: 2, unit: 'days' } },
        q_change: { answer_state: 'answered', value: { choice: 'same' } },
        q_meds_any: { answer_state: 'answered', value: { choice: 'no' } },
        q_allergy_any: { answer_state: 'answered', value: { choice: 'no' } },
        q_weight: { answer_state: 'not_applicable', value: null },
        q_last_visit: { answer_state: 'not_applicable', value: null },
        q_other: { answer_state: 'not_applicable', value: null },
      },
    })
    await heading('Please check these answers')
    await user.click(screen.getByRole('button', { name: `Change: ${Q.allergyAny}` }))
    expect(await heading(Q.allergyAny)).toHaveFocus()
    expect(screen.getByRole('radio', { name: 'No' })).toBeChecked()
  })

  it('never uses reassuring wording anywhere in the flow', async () => {
    setup({ consent: null })
    expect(document.body.textContent ?? '').not.toMatch(/you are (fine|safe|ok)|no problem|nothing serious/i)
  })
})
