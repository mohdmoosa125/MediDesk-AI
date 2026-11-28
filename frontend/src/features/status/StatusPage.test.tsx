import { act, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { apiError, makeMe, mockApi, renderWithAuth } from '../dashboard/shared/testUtils'
import { StatusPage } from './StatusPage'

const health = { status: 'ok', service: 'MediDesk AI', version: '0.2.0', demo_mode: true }
const ready = { status: 'ready', checks: { database: 'ok' } }

const okStatus = {
  checked_at: '2026-11-18T06:00:00Z',
  database: 'ok',
  ai: {
    provider: 'mock',
    enabled_for_facility: false,
    last_run: { outcome: 'succeeded', at: '2026-11-18T05:50:00Z' },
    last_failure_at: null,
    worker: { enabled: true, last_seen_at: '2026-11-18T05:59:55Z', healthy: true, queued: 0, failed_24h: 0 },
  },
  stt: { provider: 'mock', voice_enabled: true, last_failure_at: null },
  alerts: { responders_online: 1, open: 0, unacknowledged_over_5min: 0, delivery: 'ok' },
  overall: 'ok',
}

const degradedStatus = {
  ...okStatus,
  ai: {
    ...okStatus.ai,
    worker: { enabled: true, last_seen_at: '2026-11-18T05:40:00Z', healthy: false, queued: 4, failed_24h: 2 },
  },
  alerts: { responders_online: 0, open: 2, unacknowledged_over_5min: 1, delivery: 'degraded' },
  overall: 'degraded',
}

const admin = makeMe(['technical_admin'])

afterEach(() => {
  vi.useRealTimers()
})

describe('StatusPage (detailed status)', () => {
  it('shows each service and an all-clear banner when everything is ok', async () => {
    mockApi({ 'GET /health': health, 'GET /health/ready': ready, 'GET /health/status': okStatus })
    renderWithAuth(<StatusPage />, { me: admin })

    const banner = await screen.findByRole('region', { name: 'Overall status' })
    expect(banner).toHaveTextContent('All services are working normally')
    expect(screen.queryByText(/standard OPD escalation/)).not.toBeInTheDocument()

    const ai = screen.getByRole('region', { name: 'AI drafting' })
    expect(ai).toHaveTextContent('Working')
    expect(ai).toHaveTextContent('Healthy')
    expect(within(ai).getByText('Drafts queued').nextSibling).toHaveTextContent('0')
    expect(screen.getByRole('region', { name: 'Speech-to-text' })).toHaveTextContent('Available')
    expect(screen.getByRole('region', { name: 'Alert delivery' })).toHaveTextContent('Delivering')
    expect(screen.getByText('Running')).toBeInTheDocument()
  })

  it('flags a switched-on kiosk interview that cannot run, without degrading overall', async () => {
    mockApi({
      'GET /health': health,
      'GET /health/ready': ready,
      'GET /health/status': {
        ...okStatus,
        kiosk_interview: {
          enabled: true,
          can_run: false,
          reason_code: 'quality_gate',
          message: 'No passing quality run.',
          check: 'attention',
        },
      },
    })
    renderWithAuth(<StatusPage />, { me: admin })
    const section = await screen.findByRole('region', { name: 'Kiosk interview' })
    expect(section).toHaveTextContent('Fixed questions only')
    expect(section).toHaveTextContent('No passing quality run.')
    expect(screen.getByRole('region', { name: 'Overall status' })).toHaveTextContent(
      'All services are working normally',
    )
  })

  it('shows the manual escalation procedure and the failing parts when degraded', async () => {
    mockApi({ 'GET /health': health, 'GET /health/ready': ready, 'GET /health/status': degradedStatus })
    renderWithAuth(<StatusPage />, { me: admin })

    const banner = await screen.findByRole('region', { name: 'Overall status' })
    expect(banner).toHaveTextContent(
      "If MediDesk is unavailable, follow the hospital's standard OPD escalation.",
    )
    const ai = screen.getByRole('region', { name: 'AI drafting' })
    expect(ai).toHaveTextContent('Worker not responding')
    expect(within(ai).getByText('Drafts queued').nextSibling).toHaveTextContent('4')
    expect(within(ai).getByText('Failed in last 24 hours').nextSibling).toHaveTextContent('2')
    const alerts = screen.getByRole('region', { name: 'Alert delivery' })
    expect(alerts).toHaveTextContent('Degraded')
    expect(alerts).toHaveTextContent('No Alert Responder is signed in')
  })

  it('treats an unavailable database as degraded', async () => {
    mockApi({
      'GET /health': health,
      'GET /health/ready': apiError(503, 'not_ready', 'Not ready'),
      'GET /health/status': { ...okStatus, database: 'unavailable', overall: 'degraded' },
    })
    renderWithAuth(<StatusPage />, { me: admin })
    expect(await screen.findByText(/standard OPD escalation/)).toBeInTheDocument()
    expect(await screen.findByText('Unavailable')).toBeInTheDocument()
  })

  it('does not call the detailed endpoint for roles without access', async () => {
    const api = mockApi({ 'GET /health': health, 'GET /health/ready': ready, 'GET /health/status': okStatus })
    renderWithAuth(<StatusPage />, { me: makeMe(['registration_staff']) })
    expect(await screen.findByText('Running')).toBeInTheDocument()
    expect(api.callsTo('GET', '/health/status')).toHaveLength(0)
  })

  it('refreshes automatically every 30 seconds', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let calls = 0
    mockApi({
      'GET /health': health,
      'GET /health/ready': ready,
      'GET /health/status': () => (++calls === 1 ? okStatus : degradedStatus),
    })
    renderWithAuth(<StatusPage />, { me: admin })
    expect(await screen.findByText('All services are working normally')).toBeInTheDocument()

    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000)
    })
    await waitFor(() => expect(screen.getByText(/standard OPD escalation/)).toBeInTheDocument())
  })

  it('shows an error for the detailed check without hiding the basic checks', async () => {
    mockApi({
      'GET /health': health,
      'GET /health/ready': ready,
      'GET /health/status': apiError(500, 'internal_error', 'Something went wrong.', undefined, 'req-st'),
    })
    renderWithAuth(<StatusPage />, { me: admin })
    expect(await screen.findByRole('alert')).toHaveTextContent('Reference: req-st')
    expect(screen.getByText('Connected')).toBeInTheDocument()
  })
})
