import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { apiError, makeMe, mockApi, renderWithAuth } from '../dashboard/shared/testUtils'
import { SafetyRulesPage } from './SafetyRulesPage'

const rule = (over: Record<string, unknown>) => ({
  id: 'r1',
  rule_key: 'chest_pain',
  name: 'Chest pain screening',
  status: 'placeholder',
  version_no: 1,
  condition: { question_id: 'q_urgent', op: 'includes', value: 'chest_pain' },
  patient_instruction: { en: 'Please tell a staff member now.', hi: 'कृपया अभी स्टाफ़ को बताएँ।' },
  staff_instruction: { en: 'Go to the patient now.', hi: 'तुरंत मरीज़ के पास जाएँ।' },
  approved_by_name: null,
  approved_at: null,
  is_placeholder: true,
  ...over,
})

const rules = {
  items: [
    rule({}),
    rule({ id: 'r2', name: 'Breathing difficulty', rule_key: 'breathing', status: 'approved', is_placeholder: false, approved_by_name: 'Dr Mehta', approved_at: '2026-11-10T05:00:00Z' }),
    rule({ id: 'r3', name: 'Old rule', rule_key: 'old', status: 'retired', is_placeholder: false }),
  ],
}

describe('SafetyRulesPage', () => {
  it('marks placeholder rules clearly and hides retired rules by default', async () => {
    const user = userEvent.setup()
    mockApi({ 'GET /safety-rules': rules })
    renderWithAuth(<SafetyRulesPage />, { me: makeMe(['clinician']) })

    const placeholder = (await screen.findByRole('heading', { name: /Chest pain screening/ })).closest('section')!
    expect(within(placeholder).getByText('PLACEHOLDER — not clinically validated')).toBeInTheDocument()
    expect(within(placeholder).getByText('q_urgent includes chest_pain')).toBeInTheDocument()
    expect(screen.getByText('Approved by Dr Mehta, 10 Nov 2026, 10:30 am')).toBeInTheDocument()
    expect(screen.queryByText('Old rule')).not.toBeInTheDocument()

    await user.click(screen.getByRole('checkbox', { name: 'Show retired rules' }))
    expect(screen.getByRole('heading', { name: /Old rule/ })).toBeInTheDocument()
    // Clinicians without the approver permission cannot approve; only admins retire.
    expect(screen.queryByRole('button', { name: /Approve/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Retire/ })).not.toBeInTheDocument()
  })

  it('lets a clinician approver approve a placeholder rule', async () => {
    const user = userEvent.setup()
    const api = mockApi({ 'GET /safety-rules': rules, 'POST /safety-rules/r1/approve': rule({ status: 'approved' }) })
    renderWithAuth(<SafetyRulesPage />, { me: makeMe(['clinician'], ['clinician_approver']) })

    expect(await screen.findByRole('button', { name: 'Approve rule Chest pain screening' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve rule Breathing difficulty' })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Approve rule Chest pain screening' }))
    await waitFor(() => expect(api.callsTo('POST', '/safety-rules/r1/approve')).toHaveLength(1))
  })

  it('lets an admin retire a rule after confirming', async () => {
    const user = userEvent.setup()
    const api = mockApi({ 'GET /safety-rules': rules, 'POST /safety-rules/r2/retire': rule({ id: 'r2', status: 'retired' }) })
    renderWithAuth(<SafetyRulesPage />, { me: makeMe(['facility_admin']) })

    await user.click(await screen.findByRole('button', { name: 'Retire rule Breathing difficulty' }))
    await user.click(screen.getByRole('button', { name: 'Confirm retire' }))
    await waitFor(() => expect(api.callsTo('POST', '/safety-rules/r2/retire')).toHaveLength(1))
  })

  it('creates a rule, refusing reassuring patient wording', async () => {
    const user = userEvent.setup()
    const api = mockApi({ 'GET /safety-rules': { items: [] }, 'POST /safety-rules': rule({ id: 'r9' }) })
    renderWithAuth(<SafetyRulesPage />, { me: makeMe(['facility_admin']) })

    await user.click(await screen.findByRole('button', { name: 'New rule' }))
    await user.type(screen.getByLabelText(/Rule name/), 'Fainting')
    await user.type(screen.getByLabelText(/Question id/), 'q_urgent')
    await user.type(screen.getByLabelText(/Option value/), 'fainting')
    const patientFields = screen.getByRole('group', { name: 'Instruction shown to the patient' })
    const staffFields = screen.getByRole('group', { name: 'Instruction shown to staff' })
    await user.type(within(patientFields).getByLabelText(/English/), 'You are safe, wait here.')
    await user.type(within(patientFields).getByLabelText(/Hindi/), 'कृपया अभी स्टाफ़ को बताएँ।')
    await user.type(within(staffFields).getByLabelText(/English/), 'Go to the patient now.')
    await user.type(within(staffFields).getByLabelText(/Hindi/), 'तुरंत मरीज़ के पास जाएँ।')
    await user.click(screen.getByRole('button', { name: 'Save as placeholder' }))

    expect(screen.getByText(/Remove reassuring wording/)).toBeInTheDocument()
    expect(api.callsTo('POST', '/safety-rules')).toHaveLength(0)

    await user.clear(within(patientFields).getByLabelText(/English/))
    await user.type(within(patientFields).getByLabelText(/English/), 'Please tell a staff member now.')
    await user.click(screen.getByRole('button', { name: 'Save as placeholder' }))

    await waitFor(() => expect(api.callsTo('POST', '/safety-rules')).toHaveLength(1))
    expect(api.callsTo('POST', '/safety-rules')[0].body).toEqual({
      name: 'Fainting',
      condition: { question_id: 'q_urgent', op: 'includes', value: 'fainting' },
      patient_instruction: { en: 'Please tell a staff member now.', hi: 'कृपया अभी स्टाफ़ को बताएँ।' },
      staff_instruction: { en: 'Go to the patient now.', hi: 'तुरंत मरीज़ के पास जाएँ।' },
    })
  })

  it('shows an error with retry', async () => {
    const user = userEvent.setup()
    let attempt = 0
    mockApi({
      'GET /safety-rules': () => (++attempt === 1 ? apiError(500, 'internal_error', 'Something went wrong.', undefined, 'req-sr') : rules),
    })
    renderWithAuth(<SafetyRulesPage />, { me: makeMe(['clinician']) })
    expect(await screen.findByText('Reference: req-sr')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('heading', { name: /Chest pain screening/ })).toBeInTheDocument()
  })

  async function fillInstructions(user: ReturnType<typeof userEvent.setup>) {
    const patientFields = screen.getByRole('group', { name: 'Instruction shown to the patient' })
    const staffFields = screen.getByRole('group', { name: 'Instruction shown to staff' })
    await user.type(within(patientFields).getByLabelText(/English/), 'Please tell the reception desk now.')
    await user.type(within(patientFields).getByLabelText(/Hindi/), 'कृपया अभी रिसेप्शन डेस्क पर बताएँ।')
    await user.type(within(staffFields).getByLabelText(/English/), 'Go to the patient now.')
    await user.type(within(staffFields).getByLabelText(/Hindi/), 'तुरंत मरीज़ के पास जाएँ।')
  }

  it('creates a free-text danger-word rule for any free-text answer, checking the phrase list', async () => {
    const user = userEvent.setup()
    const api = mockApi({ 'GET /safety-rules': { items: [] }, 'POST /safety-rules': rule({ id: 'r10' }) })
    renderWithAuth(<SafetyRulesPage />, { me: makeMe(['facility_admin']) })

    await user.click(await screen.findByRole('button', { name: 'New rule' }))
    await user.type(screen.getByLabelText(/Rule name/), 'Danger words')
    await user.selectOptions(screen.getByLabelText('Match'), 'mentions_any')
    // Default: any free-text answer, so no question id is asked for.
    expect(screen.getByLabelText('Answers to check')).toHaveDisplayValue(
      'Any free-text answer (incl. kiosk follow-ups)',
    )
    expect(screen.queryByLabelText(/Question id/)).not.toBeInTheDocument()
    const words = screen.getByLabelText(/Words or phrases/)
    await user.type(words, 'chest pain{Enter}Chest  Pain!')
    await fillInstructions(user)
    await user.click(screen.getByRole('button', { name: 'Save as placeholder' }))
    expect(screen.getByText(/is listed twice/)).toBeInTheDocument()
    expect(api.callsTo('POST', '/safety-rules')).toHaveLength(0)

    await user.clear(words)
    await user.type(words, 'chest pain{Enter}x')
    await user.click(screen.getByRole('button', { name: 'Save as placeholder' }))
    expect(screen.getByText(/needs 2–60 characters/)).toBeInTheDocument()

    await user.clear(words)
    await user.click(screen.getByRole('button', { name: 'Save as placeholder' }))
    expect(screen.getByText(/at least one word or phrase/)).toBeInTheDocument()

    await user.type(words, 'chest pain{Enter}  सीने में दर्द  {Enter}{Enter}behosh')
    await user.click(screen.getByRole('button', { name: 'Save as placeholder' }))
    await waitFor(() => expect(api.callsTo('POST', '/safety-rules')).toHaveLength(1))
    expect(api.callsTo('POST', '/safety-rules')[0].body).toMatchObject({
      name: 'Danger words',
      condition: { question_id: 'free_text', op: 'mentions_any', value: ['chest pain', 'सीने में दर्द', 'behosh'] },
    })
  })

  it('lists every phrase problem, checks "*" and refuses the reserved free_text id', async () => {
    const user = userEvent.setup()
    const api = mockApi({ 'GET /safety-rules': { items: [] }, 'POST /safety-rules': rule({ id: 'r13' }) })
    renderWithAuth(<SafetyRulesPage />, { me: makeMe(['facility_admin']) })

    await user.click(await screen.findByRole('button', { name: 'New rule' }))
    await user.type(screen.getByLabelText(/Rule name/), 'Danger words')
    await user.selectOptions(screen.getByLabelText('Match'), 'mentions_any')
    expect(screen.getByText(/End a phrase with \* to match word endings/)).toBeInTheDocument()
    await user.type(screen.getByLabelText(/Words or phrases/), 'fa*{Enter}x{Enter}fa*nt{Enter}faint*{Enter}faint')
    await fillInstructions(user)
    await user.click(screen.getByRole('button', { name: 'Save as placeholder' }))
    const error = screen.getByText(/Put at least 3 letters before/)
    expect(error).toHaveTextContent(/needs 2–60 characters/)
    expect(error).toHaveTextContent(/only once, at the end/)
    expect(api.callsTo('POST', '/safety-rules')).toHaveLength(0)

    await user.selectOptions(screen.getByLabelText('Answers to check'), 'question')
    expect(screen.getByText(/A short or long text question/)).toBeInTheDocument()
    await user.type(screen.getByLabelText(/Question id/), 'free_text')
    await user.click(screen.getByRole('button', { name: 'Save as placeholder' }))
    expect(screen.getByText(/"free_text" is reserved/)).toBeInTheDocument()
    expect(api.callsTo('POST', '/safety-rules')).toHaveLength(0)
  })

  it('can limit a phrase rule to one question and describes phrase rules in the list', async () => {
    const user = userEvent.setup()
    const api = mockApi({
      'GET /safety-rules': {
        items: [
          rule({
            id: 'r11',
            name: 'Danger words in free text',
            condition: { question_id: 'free_text', op: 'mentions_any', value: ['chest pain', 'बेहोश'] },
          }),
        ],
      },
      'POST /safety-rules': rule({ id: 'r12' }),
    })
    renderWithAuth(<SafetyRulesPage />, { me: makeMe(['facility_admin']) })
    expect(
      await screen.findByText('Any free-text answer (incl. kiosk follow-ups) mentions any of: chest pain, बेहोश'),
    ).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'New rule' }))
    await user.type(screen.getByLabelText(/Rule name/), 'Complaint words')
    await user.selectOptions(screen.getByLabelText('Match'), 'mentions_any')
    await user.selectOptions(screen.getByLabelText('Answers to check'), 'question')
    await user.type(screen.getByLabelText(/Question id/), 'q_concern')
    await user.type(screen.getByLabelText(/Words or phrases/), 'fainted')
    await fillInstructions(user)
    await user.click(screen.getByRole('button', { name: 'Save as placeholder' }))
    await waitFor(() => expect(api.callsTo('POST', '/safety-rules')).toHaveLength(1))
    expect(api.callsTo('POST', '/safety-rules')[0].body).toMatchObject({
      condition: { question_id: 'q_concern', op: 'mentions_any', value: ['fainted'] },
    })
  })
})
