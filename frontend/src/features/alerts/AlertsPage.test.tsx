import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { apiError, makeMe, mockApi, page, renderWithAuth } from '../dashboard/shared/testUtils'
import { AlertsPage } from './AlertsPage'

const baseAlert = {
  id: 'al-1',
  kind: 'rule',
  status: 'open',
  encounter_id: 'enc-1',
  token_number: 'GEN-004',
  patient_name: 'Asha Verma',
  department_name: 'General OPD',
  location: 'Kiosk',
  rule: { id: 'r1', name: 'Chest pain screening', is_placeholder: true },
  trigger: { question_id: 'q_urgent', question_text: 'Do you have any of these right now?', answer_display: 'Chest pain' },
  staff_instruction: { en: 'Go to the patient now and inform the duty doctor.', hi: 'तुरंत मरीज़ के पास जाएँ।' },
  reason: null,
  escalation_level: 2,
  created_at: '2026-11-18T06:00:00Z',
  raised_by_name: null,
  acknowledged_by_name: null,
  acknowledged_at: null,
  attended_by_name: null,
  attended_at: null,
  resolved_by_name: null,
  resolved_at: null,
  action_note: null,
}

const summary = { open: 1, active: 1, responders_online: 1 }
const departments = { items: [] }

/** Stateful fake server: each step moves the alert along open → acknowledged → attended → resolved. */
function alertServer() {
  let alert: Record<string, unknown> = { ...baseAlert }
  return mockApi({
    'GET /alerts': () => page(alert.status === 'resolved' ? [] : [alert]),
    'GET /alerts/summary': summary,
    'GET /departments': departments,
    'POST /alerts/al-1/acknowledge': () => (alert = { ...alert, status: 'acknowledged', acknowledged_by_name: 'Test User', acknowledged_at: '2026-11-18T06:03:00Z' }),
    'POST /alerts/al-1/attend': () => (alert = { ...alert, status: 'attended', attended_by_name: 'Test User', attended_at: '2026-11-18T06:05:00Z' }),
    'POST /alerts/al-1/resolve': () => (alert = { ...alert, status: 'resolved' }),
  })
}

afterEach(() => {
  vi.useRealTimers()
})

describe('AlertsPage', () => {
  it('shows a prominent card with location, trigger, staff instruction, placeholder marker and escalation', async () => {
    alertServer()
    renderWithAuth(<AlertsPage />, { me: makeMe(['clinician']) })

    const card = await screen.findByRole('article', { name: 'Alert for token GEN-004' })
    expect(within(card).getByText('Asha Verma')).toBeInTheDocument()
    expect(within(card).getByText('Location: Kiosk')).toBeInTheDocument()
    expect(within(card).getByText('Chest pain')).toBeInTheDocument()
    expect(within(card).getByText('Go to the patient now and inform the duty doctor.')).toBeInTheDocument()
    expect(within(card).getByText('PLACEHOLDER — not clinically validated')).toBeInTheDocument()
    expect(within(card).getByText('Escalation level 2')).toBeInTheDocument()
    expect(within(card).getByText('Open — not yet acknowledged')).toBeInTheDocument()
    expect(screen.getByText("If MediDesk is unavailable, follow the hospital's standard OPD escalation.")).toBeInTheDocument()
    // Never reassuring wording anywhere on the page.
    expect(document.body.textContent).not.toMatch(/\bsafe\b|no need|nothing serious|not urgent/i)
  })

  it('acknowledges, marks attended, and resolves only with an action note', async () => {
    const user = userEvent.setup()
    const api = alertServer()
    renderWithAuth(<AlertsPage />, { me: makeMe(['registration_staff'], ['alert_responder']) })

    await user.click(await screen.findByRole('button', { name: 'Acknowledge' }))
    await user.click(await screen.findByRole('button', { name: 'Mark attended' }))
    expect(api.callsTo('POST', '/alerts/al-1/acknowledge')).toHaveLength(1)

    await user.click(await screen.findByRole('button', { name: 'Resolve…' }))
    expect(api.callsTo('POST', '/alerts/al-1/attend')).toHaveLength(1)
    await user.click(screen.getByRole('button', { name: 'Resolve alert' }))
    expect(screen.getByText('Describe the action taken (at least 3 characters).')).toBeInTheDocument()
    expect(api.callsTo('POST', '/alerts/al-1/resolve')).toHaveLength(0)

    await user.type(screen.getByLabelText(/Action taken/), 'Seen by duty doctor')
    await user.click(screen.getByRole('button', { name: 'Resolve alert' }))

    expect(await screen.findByText('No active alerts recorded')).toBeInTheDocument()
    expect(api.callsTo('POST', '/alerts/al-1/resolve')[0].body).toEqual({ action_note: 'Seen by duty doctor' })
  })

  it('lets a Facility Admin view alerts without response buttons', async () => {
    alertServer()
    renderWithAuth(<AlertsPage />, { me: makeMe(['facility_admin']) })
    await screen.findByRole('article', { name: 'Alert for token GEN-004' })
    expect(screen.queryByRole('button', { name: 'Acknowledge' })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open visit GEN-004' })).toBeInTheDocument()
  })

  it('explains access for staff without the Alert Responder permission and does not call the API', () => {
    const api = mockApi({})
    renderWithAuth(<AlertsPage />, { me: makeMe(['registration_staff']) })
    expect(screen.getByRole('alert')).toHaveTextContent('You do not have access to safety alerts')
    expect(api.callsTo('GET', '/alerts')).toHaveLength(0)
  })

  it('works as the full-screen Alert Station and refreshes every 5 seconds', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const api = mockApi({
      'GET /alerts': page([baseAlert]),
      'GET /alerts/summary': { ...summary, responders_online: 0 },
      'GET /departments': departments,
      'GET /health': { status: 'ok', service: 'MediDesk AI', version: '0.1.0', demo_mode: true },
    })
    renderWithAuth(<AlertsPage />, {
      me: makeMe(['clinician'], ['alert_responder'], {
        session: { alert_station: true, authenticated_at: '2026-11-18T04:00:00Z' },
      }),
    })

    expect(await screen.findByRole('heading', { name: /Alert Station/ })).toBeInTheDocument()
    expect(await screen.findByText('No Alert Responder is signed in.')).toBeInTheDocument()
    expect(await screen.findByText('DEMO MODE — SYNTHETIC DATA — NOT FOR CLINICAL USE')).toBeInTheDocument()
    // A station session can only use alerts: no link into the visit (the API would refuse it).
    await screen.findByRole('article', { name: 'Alert for token GEN-004' })
    expect(screen.queryByRole('link', { name: /Open visit/ })).not.toBeInTheDocument()
    const before = api.callsTo('GET', '/alerts').length

    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_000)
    })
    await waitFor(() => expect(api.callsTo('GET', '/alerts').length).toBeGreaterThan(before))
  })

  it('filters by status', async () => {
    const user = userEvent.setup()
    const api = alertServer()
    renderWithAuth(<AlertsPage />, { me: makeMe(['clinician']) })
    await screen.findByRole('article')
    expect(api.callsTo('GET', '/alerts')[0].query.get('status')).toBe('active')
    await user.selectOptions(screen.getByLabelText('Show'), 'resolved')
    await waitFor(() => expect(api.callsTo('GET', '/alerts').at(-1)!.query.get('status')).toBe('resolved'))
  })

  it('shows an error with reference and retries', async () => {
    const user = userEvent.setup()
    let attempt = 0
    mockApi({
      'GET /alerts': () => (++attempt === 1 ? apiError(500, 'internal_error', 'Something went wrong.', undefined, 'req-al') : page([baseAlert])),
      'GET /alerts/summary': summary,
      'GET /departments': departments,
    })
    renderWithAuth(<AlertsPage />, { me: makeMe(['clinician']) })
    expect(await screen.findByText('Reference: req-al')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('article')).toBeInTheDocument()
  })

  it('shows the server message when a step is refused', async () => {
    const user = userEvent.setup()
    mockApi({
      'GET /alerts': page([baseAlert]),
      'GET /alerts/summary': summary,
      'GET /departments': departments,
      'POST /alerts/al-1/acknowledge': apiError(409, 'conflict', 'This alert was already acknowledged.'),
    })
    renderWithAuth(<AlertsPage />, { me: makeMe(['clinician']) })
    await user.click(await screen.findByRole('button', { name: 'Acknowledge' }))
    expect(await screen.findByText('This alert was already acknowledged.')).toBeInTheDocument()
  })

  it('shows the follow-up question and answer for a free-text rule on a kiosk follow-up', async () => {
    const followupAlert = {
      ...baseAlert,
      rule: { id: 'r9', name: 'Danger words in free text (placeholder)', is_placeholder: true },
      trigger: {
        question_id: 'followup',
        question_text: 'क्या कुछ और हुआ था?',
        answer_display: 'हाँ, बेहोश हो गया था',
        source: 'followup',
        language: 'hi',
      },
    }
    mockApi({ 'GET /alerts': page([followupAlert]), 'GET /alerts/summary': summary, 'GET /departments': departments })
    renderWithAuth(<AlertsPage />, { me: makeMe(['clinician']) })

    const card = await screen.findByRole('article', { name: 'Alert for token GEN-004' })
    expect(within(card).getByText(/kiosk follow-up, free-text rule/)).toBeInTheDocument()
    expect(within(card).getByText(/क्या कुछ और हुआ था\?/)).toHaveAttribute('lang', 'hi')
    expect(within(card).getByText('हाँ, बेहोश हो गया था')).toBeInTheDocument()
    expect(within(card).queryByText(/answer changed later/)).not.toBeInTheDocument()
  })

  it('marks a changed triggering answer and shows the current answer that still matches', async () => {
    const changed = {
      ...baseAlert,
      trigger: {
        question_id: 'q_concern',
        question_text: 'What is the main problem?',
        answer_display: 'chest pain',
        superseded: true,
        current_match: {
          source: 'followup',
          question_text: 'Did anything else happen?',
          answer_display: 'I fainted yesterday',
          language: 'en',
        },
      },
    }
    mockApi({ 'GET /alerts': page([changed]), 'GET /alerts/summary': summary, 'GET /departments': departments })
    renderWithAuth(<AlertsPage />, { me: makeMe(['clinician']) })

    const card = await screen.findByRole('article', { name: 'Alert for token GEN-004' })
    expect(within(card).getByText(/answer changed later/)).toBeInTheDocument()
    expect(within(card).getByText(/Still matches now \(kiosk follow-up\)/)).toBeInTheDocument()
    expect(within(card).getByText('I fainted yesterday')).toBeInTheDocument()
  })
})
