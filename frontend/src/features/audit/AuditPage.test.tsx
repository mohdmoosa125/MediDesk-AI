import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { apiError, makeMe, mockApi, page, renderWithAuth } from '../dashboard/shared/testUtils'
import { AuditPage } from './AuditPage'

const event = {
  id: 'ev-1',
  created_at: '2026-11-18T06:00:00Z',
  actor_type: 'staff',
  actor_user_id: 'u-2',
  actor_name: 'Reception One',
  action: 'patient.create',
  target_type: 'patient',
  target_id: '0b5c3a9e-1111-2222-3333-444455556666',
  details: { candidate_count: 0 },
}
const users = page([
  {
    id: 'u-2',
    username: 'reception1',
    full_name: 'Reception One',
    roles: ['registration_staff'],
    permissions: [],
    department_ids: [],
    is_active: true,
    must_change_password: false,
    created_at: '2026-11-01T05:00:00Z',
  },
])

describe('AuditPage', () => {
  it('lists events and applies filters to the API and the CSV export link', async () => {
    const user = userEvent.setup()
    const api = mockApi({ 'GET /audit-events': page([event]), 'GET /users': users })
    renderWithAuth(<AuditPage />, { me: makeMe(['facility_admin']) })

    expect(await screen.findByText('patient.create')).toBeInTheDocument()
    expect(screen.getByText('{"candidate_count":0}')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Export CSV/ })).toHaveAttribute('href', '/api/v1/audit-events/export')

    await user.type(screen.getByLabelText('From date'), '2026-11-01')
    await user.type(screen.getByLabelText('To date'), '2026-11-18')
    await user.type(screen.getByLabelText(/Action/), 'patient.create')
    await user.selectOptions(screen.getByLabelText('Target type'), 'patient')
    await waitFor(() => expect(screen.getByRole('option', { name: 'Reception One (reception1)' })).toBeInTheDocument())
    await user.selectOptions(screen.getByLabelText('Staff member'), 'u-2')
    await user.click(screen.getByRole('button', { name: 'Apply filters' }))

    await waitFor(() => expect(api.callsTo('GET', '/audit-events')).toHaveLength(2))
    const query = api.callsTo('GET', '/audit-events')[1].query
    expect(query.get('date_from')).toBe('2026-11-01')
    expect(query.get('date_to')).toBe('2026-11-18')
    expect(query.get('action')).toBe('patient.create')
    expect(query.get('target_type')).toBe('patient')
    expect(query.get('actor_user_id')).toBe('u-2')
    expect(query.get('page')).toBe('1')
    const href = screen.getByRole('link', { name: /Export CSV/ }).getAttribute('href')!
    expect(href).toContain('/api/v1/audit-events/export?')
    expect(href).toContain('action=patient.create')
    expect(href).toContain('actor_user_id=u-2')
  })

  it('rejects a start date after the end date', async () => {
    const user = userEvent.setup()
    const api = mockApi({ 'GET /audit-events': page([event]), 'GET /users': users })
    renderWithAuth(<AuditPage />, { me: makeMe(['facility_admin']) })
    await screen.findByText('patient.create')
    await user.type(screen.getByLabelText('From date'), '2026-11-18')
    await user.type(screen.getByLabelText('To date'), '2026-11-01')
    await user.click(screen.getByRole('button', { name: 'Apply filters' }))
    expect(screen.getByText('The start date must be on or before the end date.')).toBeInTheDocument()
    expect(api.callsTo('GET', '/audit-events')).toHaveLength(1)
  })

  it('pages through results', async () => {
    const user = userEvent.setup()
    const api = mockApi({
      'GET /audit-events': { items: [event], total: 120, page: 1, page_size: 50 },
      'GET /users': users,
    })
    renderWithAuth(<AuditPage />, { me: makeMe(['facility_admin']) })
    await user.click(await screen.findByRole('button', { name: 'Next' }))
    await waitFor(() => expect(api.callsTo('GET', '/audit-events').at(-1)!.query.get('page')).toBe('2'))
  })

  it('tells a Technical Admin about the limited scope and does not load users', async () => {
    const api = mockApi({ 'GET /audit-events': page([{ ...event, action: 'auth.login', target_type: 'session' }]) })
    renderWithAuth(<AuditPage />, { me: makeMe(['technical_admin']) })
    expect(await screen.findByText('auth.login')).toBeInTheDocument()
    expect(screen.getByText(/sign-in \(auth\.\) and system events only/)).toBeInTheDocument()
    expect(screen.queryByLabelText('Staff member')).not.toBeInTheDocument()
    expect(api.callsTo('GET', '/users')).toHaveLength(0)
  })

  it('shows empty and error states with retry', async () => {
    const user = userEvent.setup()
    let attempt = 0
    mockApi({
      'GET /audit-events': () => (++attempt === 1 ? apiError(500, 'internal_error', 'Something went wrong.', undefined, 'req-au') : page([])),
      'GET /users': users,
    })
    renderWithAuth(<AuditPage />, { me: makeMe(['facility_admin']) })
    expect(await screen.findByText('Reference: req-au')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('No audit events match these filters')).toBeInTheDocument()
  })
})
