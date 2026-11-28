import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
import { AuthContext, type AuthValue, type Me } from '../auth/auth'
import { StaffIntakePage } from './StaffIntakePage'
import { ANSWERED_UP_TO_OTHER, createFakeIntakeServer } from './testing/fakeIntakeServer'

const me: Me = {
  id: 'user-1',
  username: 'reg1',
  full_name: 'Registration One',
  roles: ['registration_staff'],
  permissions: [],
  department_ids: [],
  must_change_password: false,
  clinic: {
    id: 'clinic-1',
    name: 'Demo',
    timezone: 'Asia/Kolkata',
    supported_languages: ['en', 'hi'],
  },
  session: { alert_station: false, authenticated_at: '2026-11-18T10:00:00Z' },
}

const auth: AuthValue = {
  state: { status: 'signed_in', me },
  me,
  signIn: vi.fn(),
  signOut: vi.fn(),
  setMe: vi.fn(),
  reload: vi.fn(),
  hasRole: (...roles) => roles.some((role) => me.roles.includes(role)),
  hasPermission: () => false,
}

function renderStaff() {
  return render(
    <AuthContext.Provider value={auth}>
      <MemoryRouter initialEntries={['/encounters/enc-1/assist']}>
        <Routes>
          <Route path="encounters/:encounterId/assist" element={<StaffIntakePage />} />
          <Route path="encounters/:encounterId" element={<p>Visit page</p>} />
        </Routes>
      </MemoryRouter>
    </AuthContext.Provider>,
  )
}

describe('StaffIntakePage', () => {
  it('starts with the chosen respondent and requires the read-back tick before submit', async () => {
    const server = createFakeIntakeServer({ consent: 'accepted', answers: ANSWERED_UP_TO_OTHER })
    const user = userEvent.setup()
    renderStaff()

    expect(await screen.findByText(/Asha Verma · P000123 · Token GEN-007/)).toBeInTheDocument()
    await user.click(screen.getByRole('radio', { name: /Guardian/ }))
    await user.click(screen.getByRole('button', { name: 'Start intake' }))

    expect(
      await screen.findByText('Staff-assisted — read each question to the patient'),
    ).toBeInTheDocument()
    expect(server.callsTo('/intake/staff-start')[0].body).toEqual({
      encounter_id: 'enc-1',
      respondent: 'guardian',
    })

    await screen.findByRole('heading', {
      name: 'Is there anything else you want the doctor to know?',
    })
    await user.type(screen.getByRole('textbox'), 'Brought by daughter')
    await user.click(screen.getByRole('button', { name: /Next/ }))
    await screen.findByRole('heading', { name: 'Please check these answers' })
    expect(server.saves()[0].token).toBe('tok-secret-1')

    const submit = screen.getByRole('button', { name: 'Submit my answers' })
    await user.click(screen.getByRole('checkbox', { name: 'This answer is correct' }))
    expect(submit).toBeDisabled()
    await user.click(
      screen.getByRole('checkbox', { name: 'I read the critical answers back to the patient' }),
    )
    expect(submit).toBeEnabled()
    await user.click(submit)

    expect(await screen.findByText(/The doctor will review your information/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to visit' })).toHaveAttribute(
      'href',
      '/encounters/enc-1',
    )
  })

  it('asks who is answering before starting', async () => {
    const server = createFakeIntakeServer()
    const user = userEvent.setup()
    renderStaff()
    await screen.findByText(/Asha Verma/)
    await user.click(screen.getByRole('button', { name: 'Start intake' }))
    expect(screen.getByRole('alert')).toHaveTextContent('Choose who is answering the questions.')
    expect(server.callsTo('/intake/staff-start')).toHaveLength(0)
  })

  it('ends the session and returns to the visit', async () => {
    const server = createFakeIntakeServer({ consent: 'accepted', answers: ANSWERED_UP_TO_OTHER })
    const user = userEvent.setup()
    renderStaff()
    await screen.findByText(/Asha Verma/)
    await user.click(screen.getByRole('radio', { name: /^Patient/ }))
    await user.click(screen.getByRole('button', { name: 'Start intake' }))
    await user.click(
      await screen.findByRole('button', { name: 'End session and return to visit' }),
    )
    expect(await screen.findByText('Visit page')).toBeInTheDocument()
    await waitFor(() => expect(server.callsTo('/intake/end')).toHaveLength(1))
  })
})
