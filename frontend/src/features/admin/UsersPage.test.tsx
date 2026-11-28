import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { apiError, makeMe, mockApi, page, renderWithAuth } from '../dashboard/shared/testUtils'
import { UsersPage } from './UsersPage'

const admin = makeMe(['facility_admin'])
const nurse = {
  id: 'u-2',
  username: 'reception1',
  full_name: 'Reception One',
  roles: ['registration_staff'],
  permissions: [],
  department_ids: [],
  is_active: true,
  must_change_password: false,
  created_at: '2026-11-01T05:00:00Z',
  mfa_enabled: false,
}
const self = { ...nurse, id: 'user-me', username: 'tester', full_name: 'Test User', roles: ['facility_admin'] }
const departments = {
  items: [{ id: 'dep-1', name: 'General OPD', code: 'GEN', is_active: true, questionnaire_id: null, published_version_id: null }],
}

describe('UsersPage', () => {
  it('lists users with roles and status, without deactivate on yourself', async () => {
    mockApi({ 'GET /users': page([self, nurse]), 'GET /departments': departments })
    renderWithAuth(<UsersPage />, { me: admin })
    expect(await screen.findByText('Reception One')).toBeInTheDocument()
    expect(screen.getByText('Registration Staff')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Deactivate reception1' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Deactivate tester' })).not.toBeInTheDocument()
  })

  it('pages through more than 100 users', async () => {
    const user = userEvent.setup()
    const second = { ...nurse, id: 'u-101', username: 'user101', full_name: 'User One Hundred One' }
    const api = mockApi({
      'GET /users': ({ query }: { query: URLSearchParams }) =>
        query.get('page') === '2'
          ? { items: [second], total: 101, page: 2, page_size: 100 }
          : { items: [self, nurse], total: 101, page: 1, page_size: 100 },
      'GET /departments': departments,
    })
    renderWithAuth(<UsersPage />, { me: admin })
    expect(await screen.findByText('Reception One')).toBeInTheDocument()
    const pager = screen.getByRole('navigation', { name: 'User pages' })
    expect(within(pager).getByText(/Page 1 of 2/)).toBeInTheDocument()

    await user.click(within(pager).getByRole('button', { name: 'Next' }))

    expect(await screen.findByText('User One Hundred One')).toBeInTheDocument()
    expect(screen.queryByText('Reception One')).not.toBeInTheDocument()
    expect(api.callsTo('GET', '/users').at(-1)?.query.get('page')).toBe('2')
  })

  it('creates a user with a temporary password after validation', async () => {
    const user = userEvent.setup()
    const api = mockApi({
      'GET /users': page([self]),
      'GET /departments': departments,
      'POST /users': { ...nurse, id: 'u-3', username: 'dr.mehta', must_change_password: true },
    })
    renderWithAuth(<UsersPage />, { me: admin })

    await user.click(await screen.findByRole('button', { name: 'Add user' }))
    await user.click(screen.getByRole('button', { name: 'Create user' }))
    expect(screen.getByText('Choose at least one role.')).toBeInTheDocument()
    expect(screen.getByText(/Use 3–64 lower-case letters/)).toBeInTheDocument()

    await user.type(screen.getByLabelText(/Username/), 'dr.mehta')
    await user.type(screen.getByLabelText(/Full name/), 'Dr Mehta')
    await user.type(screen.getByLabelText(/Temporary password/), 'short')
    await user.click(screen.getByRole('checkbox', { name: 'Clinician' }))
    await user.click(screen.getByRole('checkbox', { name: /Clinician Approver/ }))
    await user.click(screen.getByRole('checkbox', { name: 'General OPD' }))
    await user.click(screen.getByRole('button', { name: 'Create user' }))
    expect(screen.getByText('Use at least 10 characters.')).toBeInTheDocument()

    await user.clear(screen.getByLabelText(/Temporary password/))
    await user.type(screen.getByLabelText(/Temporary password/), 'Welcome2026x')
    await user.click(screen.getByRole('button', { name: 'Create user' }))

    expect(await screen.findByText(/Account dr.mehta created/)).toBeInTheDocument()
    expect(api.callsTo('POST', '/users')[0].body).toEqual({
      username: 'dr.mehta',
      full_name: 'Dr Mehta',
      roles: ['clinician'],
      permissions: ['clinician_approver'],
      department_ids: ['dep-1'],
      temporary_password: 'Welcome2026x',
    })
  })

  it('shows a conflict when the username is taken', async () => {
    const user = userEvent.setup()
    mockApi({
      'GET /users': page([self]),
      'GET /departments': departments,
      'POST /users': apiError(409, 'conflict', 'That username is already taken.'),
    })
    renderWithAuth(<UsersPage />, { me: admin })
    await user.click(await screen.findByRole('button', { name: 'Add user' }))
    await user.type(screen.getByLabelText(/Username/), 'tester')
    await user.type(screen.getByLabelText(/Full name/), 'Someone')
    await user.type(screen.getByLabelText(/Temporary password/), 'Welcome2026x')
    await user.click(screen.getByRole('checkbox', { name: 'Registration Staff' }))
    await user.click(screen.getByRole('button', { name: 'Create user' }))
    expect(await screen.findByText('That username is already taken.')).toBeInTheDocument()
  })

  it('edits roles and permissions', async () => {
    const user = userEvent.setup()
    const api = mockApi({
      'GET /users': page([self, nurse]),
      'GET /departments': departments,
      'PATCH /users/u-2': { ...nurse, permissions: ['alert_responder'] },
    })
    renderWithAuth(<UsersPage />, { me: admin })

    await user.click(await screen.findByRole('button', { name: 'Edit reception1' }))
    const dialog = screen.getByRole('dialog', { name: 'Edit Reception One' })
    expect(within(dialog).queryByLabelText(/Temporary password/)).not.toBeInTheDocument()
    await user.click(within(dialog).getByRole('checkbox', { name: /Alert Responder/ }))
    await user.click(within(dialog).getByRole('button', { name: 'Save changes' }))

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(api.callsTo('PATCH', '/users/u-2')[0].body).toEqual({
      full_name: 'Reception One',
      roles: ['registration_staff'],
      permissions: ['alert_responder'],
      department_ids: [],
    })
  })

  it('deactivates a user and resets a password', async () => {
    const user = userEvent.setup()
    const api = mockApi({
      'GET /users': page([self, nurse]),
      'GET /departments': departments,
      'PATCH /users/u-2': { ...nurse, is_active: false },
      'POST /users/u-2/reset-password': { ...nurse, must_change_password: true },
    })
    renderWithAuth(<UsersPage />, { me: admin })

    await user.click(await screen.findByRole('button', { name: 'Deactivate reception1' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Deactivate' }))
    expect(await screen.findByText(/reception1 deactivated/)).toBeInTheDocument()
    expect(api.callsTo('PATCH', '/users/u-2')[0].body).toEqual({ is_active: false })

    await user.click(screen.getByRole('button', { name: 'Reset password for reception1' }))
    const dialog = screen.getByRole('dialog')
    await user.type(within(dialog).getByLabelText(/New temporary password/), 'Another2026Pw')
    await user.click(within(dialog).getByRole('button', { name: 'Reset password' }))
    expect(await screen.findByText(/Password for reception1 reset/)).toBeInTheDocument()
    expect(api.callsTo('POST', '/users/u-2/reset-password')[0].body).toEqual({ temporary_password: 'Another2026Pw' })
  })

  it('shows two-step sign-in per user and resets it after confirmation (not for yourself)', async () => {
    const user = userEvent.setup()
    const doctor = { ...nurse, id: 'u-4', username: 'dr.rao', full_name: 'Dr Rao', roles: ['clinician'], mfa_enabled: true }
    const api = mockApi({
      'GET /users': page([{ ...self, mfa_enabled: true }, nurse, doctor]),
      'GET /departments': departments,
      'POST /users/u-4/mfa/reset': { ...doctor, mfa_enabled: false },
    })
    renderWithAuth(<UsersPage />, { me: admin })

    expect(await screen.findByRole('columnheader', { name: 'Two-step sign-in' })).toBeInTheDocument()
    const doctorRow = screen.getByText('Dr Rao').closest('tr')!
    expect(within(doctorRow).getByText('On')).toBeInTheDocument()
    expect(within(screen.getByText('Reception One').closest('tr')!).getByText('Off')).toBeInTheDocument()
    // Not offered for yourself, nor for users without two-step sign-in.
    expect(screen.queryByRole('button', { name: 'Reset two-step sign-in for tester' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Reset two-step sign-in for reception1' })).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Reset two-step sign-in for dr.rao' }))
    const dialog = screen.getByRole('dialog', { name: 'Reset two-step sign-in for dr.rao?' })
    expect(dialog).toHaveTextContent('signs them out everywhere')
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(api.callsTo('POST', '/users/u-4/mfa/reset')).toHaveLength(0)

    await user.click(screen.getByRole('button', { name: 'Reset two-step sign-in for dr.rao' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Reset two-step sign-in' }))
    expect(await screen.findByText(/Two-step sign-in for dr.rao was reset/)).toBeInTheDocument()
    expect(api.callsTo('POST', '/users/u-4/mfa/reset')).toHaveLength(1)
  })

  it('shows the error when resetting two-step sign-in fails', async () => {
    const user = userEvent.setup()
    const doctor = { ...nurse, id: 'u-4', username: 'dr.rao', full_name: 'Dr Rao', mfa_enabled: true }
    mockApi({
      'GET /users': page([self, doctor]),
      'GET /departments': departments,
      'POST /users/u-4/mfa/reset': apiError(409, 'conflict', 'Two-step sign-in could not be reset.'),
    })
    renderWithAuth(<UsersPage />, { me: admin })
    await user.click(await screen.findByRole('button', { name: 'Reset two-step sign-in for dr.rao' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Reset two-step sign-in' }))
    expect(await within(screen.getByRole('dialog')).findByText('Two-step sign-in could not be reset.')).toBeInTheDocument()
  })

  it('unlocks another user after confirmation, never yourself', async () => {
    const user = userEvent.setup()
    const doctor = { ...nurse, id: 'u-4', username: 'dr.rao', full_name: 'Dr Rao' }
    const api = mockApi({
      'GET /users': page([self, doctor]),
      'GET /departments': departments,
      'POST /users/u-4/unlock': { ...doctor },
    })
    renderWithAuth(<UsersPage />, { me: admin })
    await user.click(await screen.findByRole('button', { name: 'Unlock sign-in for dr.rao' }))
    expect(screen.queryByRole('button', { name: 'Unlock sign-in for tester' })).not.toBeInTheDocument()
    const dialog = screen.getByRole('dialog', { name: 'Unlock sign-in for dr.rao?' })
    expect(dialog).toHaveTextContent('confirming it was really them')
    await user.click(within(dialog).getByRole('button', { name: 'Unlock sign-in' }))
    expect(await screen.findByText(/dr.rao can sign in again/)).toBeInTheDocument()
    expect(api.callsTo('POST', '/users/u-4/unlock')).toHaveLength(1)
  })

  it('shows a friendly 403 message', async () => {
    mockApi({ 'GET /users': apiError(403, 'forbidden', 'Forbidden'), 'GET /departments': departments })
    renderWithAuth(<UsersPage />, { me: admin })
    expect(await screen.findByRole('alert')).toHaveTextContent('not allowed to manage users')
  })
})
