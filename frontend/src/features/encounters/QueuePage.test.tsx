import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { apiError, makeMe, mockApi, renderWithAuth } from '../dashboard/shared/testUtils'
import { QueuePage } from './QueuePage'

const item = (over: Record<string, unknown>) => ({
  id: 'enc-1',
  token_number: 'GEN-001',
  visit_date: '2026-11-18',
  status: 'waiting_for_intake',
  patient: { id: 'pat-1', full_name: 'Asha Verma', birth_year: 1980, patient_number: 'P000001', uhid: null },
  department: { id: 'dep-1', name: 'General OPD' },
  assigned_clinician: null,
  open_alert_count: 0,
  report_status: null,
  intake: null,
  updated_at: '2026-11-18T06:00:00Z',
  ...over,
})

const queue = {
  items: [
    item({}),
    item({
      id: 'enc-2',
      token_number: 'GEN-002',
      status: 'needs_staff_assistance',
      open_alert_count: 2,
      intake: { channel: 'kiosk', status: 'active', help_requested_at: '2026-11-18T06:05:00Z' },
    }),
    item({ id: 'enc-3', token_number: 'GEN-003', status: 'reviewed', report_status: 'approved' }),
  ],
  total: 3,
  page: 1,
  page_size: 100,
}

const departments = {
  items: [{ id: 'dep-1', name: 'General OPD', code: 'GEN', is_active: true, questionnaire_id: null, published_version_id: null }],
}

afterEach(() => {
  vi.useRealTimers()
})

describe('QueuePage', () => {
  it('lists visits with written status labels, flags and report badges', async () => {
    mockApi({ 'GET /encounters': queue, 'GET /departments': departments })
    renderWithAuth(<QueuePage />, { me: makeMe(['registration_staff']) })

    expect(await screen.findByRole('link', { name: 'Open visit GEN-001' })).toHaveAttribute('href', '/encounters/enc-1')
    const rows = screen.getAllByRole('row')
    const row2 = rows.find((r) => r.textContent?.includes('GEN-002'))!
    expect(within(row2).getByText('Needs staff assistance')).toBeInTheDocument()
    expect(within(row2).getByText('2 open alerts')).toBeInTheDocument()
    expect(within(row2).getByText('Help requested')).toBeInTheDocument()
    const row3 = rows.find((r) => r.textContent?.includes('GEN-003'))!
    expect(within(row3).getByText('Reviewed')).toBeInTheDocument()
    expect(within(row3).getByText('Approved')).toBeInTheDocument()
    const row1 = rows.find((r) => r.textContent?.includes('GEN-001'))!
    expect(within(row1).getByText('Waiting for intake')).toBeInTheDocument()
    expect(within(row1).getByText('No report yet')).toBeInTheDocument()
  })

  it('sends date, department and status filters', async () => {
    const user = userEvent.setup()
    const api = mockApi({ 'GET /encounters': queue, 'GET /departments': departments })
    renderWithAuth(<QueuePage />, { me: makeMe(['clinician']), route: '/queue?date=2026-11-18' })

    await screen.findByRole('link', { name: 'Open visit GEN-001' })
    expect(api.callsTo('GET', '/encounters')[0].query.get('visit_date')).toBe('2026-11-18')

    await user.selectOptions(screen.getByLabelText('Department'), 'dep-1')
    await user.selectOptions(screen.getByLabelText('Status'), 'awaiting_review')

    await waitFor(() => {
      const last = api.callsTo('GET', '/encounters').at(-1)!
      expect(last.query.get('department_id')).toBe('dep-1')
      expect(last.query.get('status')).toBe('awaiting_review')
      expect(last.query.get('visit_date')).toBe('2026-11-18')
    })
  })

  it('reads filters from the address (links from the dashboard)', async () => {
    const api = mockApi({ 'GET /encounters': { ...queue, items: [] }, 'GET /departments': departments })
    renderWithAuth(<QueuePage />, {
      me: makeMe(['registration_staff']),
      route: '/queue?date=2026-11-17&status=manual_intake',
    })
    expect(await screen.findByText('No visits match these filters')).toBeInTheDocument()
    const call = api.callsTo('GET', '/encounters')[0]
    expect(call.query.get('visit_date')).toBe('2026-11-17')
    expect(call.query.get('status')).toBe('manual_intake')
  })

  it('refreshes automatically every 15 seconds', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const api = mockApi({ 'GET /encounters': queue, 'GET /departments': departments })
    renderWithAuth(<QueuePage />, { me: makeMe(['registration_staff']) })
    await screen.findByRole('link', { name: 'Open visit GEN-001' })
    expect(api.callsTo('GET', '/encounters')).toHaveLength(1)

    await act(async () => {
      await vi.advanceTimersByTimeAsync(15_000)
    })
    await waitFor(() => expect(api.callsTo('GET', '/encounters')).toHaveLength(2))
  })

  it('shows an error with reference and retries', async () => {
    const user = userEvent.setup()
    let attempt = 0
    mockApi({
      'GET /departments': departments,
      'GET /encounters': () =>
        ++attempt === 1 ? apiError(503, 'unavailable', 'Service unavailable.', undefined, 'req-q1') : queue,
    })
    renderWithAuth(<QueuePage />, { me: makeMe(['registration_staff']) })
    expect(await screen.findByRole('alert')).toHaveTextContent('Reference: req-q1')
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('link', { name: 'Open visit GEN-001' })).toBeInTheDocument()
  })
})
