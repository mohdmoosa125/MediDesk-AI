import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { DashboardPage } from './DashboardPage'
import { apiError, makeMe, mockApi, renderWithAuth } from './shared/testUtils'

const today = {
  date: '2026-11-18',
  timezone: 'Asia/Kolkata',
  counts: {
    encounters: 12,
    waiting_for_intake: 3,
    intake_in_progress: 2,
    needs_staff_assistance: 1,
    manual_intake: 0,
    intake_submitted: 0,
    awaiting_review: 4,
    review_in_progress: 1,
    reviewed: 1,
    cancelled: 0,
    open_alerts: 2,
  },
  responders_online: 0,
}
const departments = {
  items: [{ id: 'dep-1', name: 'General OPD', code: 'GEN', is_active: true, questionnaire_id: null, published_version_id: null }],
}

describe('DashboardPage', () => {
  it("shows today's counts linking into the queue and warns when no responder is online", async () => {
    mockApi({ 'GET /dashboard/today': today, 'GET /departments': departments })
    renderWithAuth(<DashboardPage />, { me: makeMe(['registration_staff']) })

    expect(await screen.findByRole('link', { name: 'Visits today: 12. Open the list' })).toHaveAttribute(
      'href',
      '/queue?date=2026-11-18',
    )
    expect(screen.getByRole('link', { name: 'Awaiting review: 4. Open the list' })).toHaveAttribute(
      'href',
      '/queue?date=2026-11-18&status=awaiting_review',
    )
    expect(screen.getByRole('link', { name: 'Still in progress: 11. Open the list' })).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('No Alert Responder is signed in')
    // Registration staff without the responder permission are not sent to the Alerts page.
    expect(screen.queryByRole('link', { name: /Open safety alerts/ })).not.toBeInTheDocument()
    expect(screen.getByText('Open safety alerts')).toBeInTheDocument()
  })

  it('filters by department', async () => {
    const user = userEvent.setup()
    const api = mockApi({
      'GET /dashboard/today': { ...today, responders_online: 2 },
      'GET /departments': departments,
    })
    renderWithAuth(<DashboardPage />, { me: makeMe(['clinician']) })
    await screen.findByRole('link', { name: /Visits today/ })
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Open safety alerts: 2/ })).toHaveAttribute('href', '/alerts')

    await user.selectOptions(screen.getByLabelText('Department'), 'dep-1')
    await waitFor(() =>
      expect(api.callsTo('GET', '/dashboard/today').at(-1)!.query.get('department_id')).toBe('dep-1'),
    )
    expect(await screen.findByRole('link', { name: /Visits today/ })).toHaveAttribute(
      'href',
      '/queue?date=2026-11-18&department_id=dep-1',
    )
  })

  it('shows an error with reference and retries', async () => {
    const user = userEvent.setup()
    let attempt = 0
    mockApi({
      'GET /departments': departments,
      'GET /dashboard/today': () =>
        ++attempt === 1 ? apiError(500, 'internal_error', 'Something went wrong.', undefined, 'req-d1') : today,
    })
    renderWithAuth(<DashboardPage />, { me: makeMe(['facility_admin']) })
    expect(await screen.findByText('Reference: req-d1')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('link', { name: /Visits today/ })).toBeInTheDocument()
  })
})
