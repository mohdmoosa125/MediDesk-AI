import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { describe, expect, it } from 'vitest'
import { PhoneIntakePage } from './PhoneIntakePage'
import { ANSWERED_UP_TO_OTHER, createFakeIntakeServer } from './testing/fakeIntakeServer'

function renderPhone(code = 'xk42pq') {
  return render(
    <MemoryRouter initialEntries={[`/i/${code}`]}>
      <Routes>
        <Route path="i/:code" element={<PhoneIntakePage />} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('PhoneIntakePage', () => {
  it('starts with the code from the link and the year of birth', async () => {
    const server = createFakeIntakeServer()
    const user = userEvent.setup()
    renderPhone()

    expect(screen.getByText('XK42PQ')).toBeInTheDocument()
    expect(screen.queryByLabelText(/Intake code/)).not.toBeInTheDocument()
    await user.type(screen.getByLabelText(/Year of birth/), '1980')
    await user.click(screen.getByRole('button', { name: /^Start/ }))

    expect(await screen.findByText('Hello, Asha. Token GEN-007.')).toBeInTheDocument()
    expect(server.callsTo('/intake/start')[0].body).toEqual({
      code: 'XK42PQ',
      birth_year: 1980,
      channel: 'patient_phone',
    })
  })

  it('shows a clear message when the form has timed out (401 intake_expired)', async () => {
    const server = createFakeIntakeServer({ consent: 'accepted', answers: ANSWERED_UP_TO_OTHER })
    const user = userEvent.setup()
    renderPhone()
    await user.type(screen.getByLabelText(/Year of birth/), '1980')
    await user.click(screen.getByRole('button', { name: /^Start/ }))
    await screen.findByRole('heading', {
      name: 'Is there anything else you want the doctor to know?',
    })

    server.state.expired = true
    await user.type(screen.getByRole('textbox'), 'More')
    await user.click(screen.getByRole('button', { name: /Next/ }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('This form has timed out. Please ask staff for a new code.')
    expect(alert).toHaveTextContent('इस फ़ॉर्म का समय समाप्त हो गया है')
    // The question and the patient's text are gone.
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
    expect(screen.queryByText(/Asha/)).not.toBeInTheDocument()
  })

  it('uses at least 18 px text and keeps the thank-you screen after submit', async () => {
    createFakeIntakeServer({
      consent: 'accepted',
      answers: {
        ...ANSWERED_UP_TO_OTHER,
        q_meds_any: { answer_state: 'dont_know', value: null },
        q_other: { answer_state: 'not_applicable', value: null },
      },
    })
    const user = userEvent.setup()
    const { container } = renderPhone()
    expect(container.querySelector('.text-lg')).not.toBeNull()
    await user.type(screen.getByLabelText(/Year of birth/), '1980')
    await user.click(screen.getByRole('button', { name: /^Start/ }))
    await screen.findByRole('heading', { name: 'Please check these answers' })
    await user.click(screen.getByRole('button', { name: 'Submit my answers' }))
    expect(await screen.findByText(/The doctor will review your information/)).toBeInTheDocument()
  })
})
