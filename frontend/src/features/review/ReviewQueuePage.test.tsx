import { act, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AuthContext } from '../auth/auth'
import { ReviewQueuePage } from './ReviewQueuePage'
import { clinicianAuth } from './testing/authStub'
import type { ReviewQueueItem } from './types'

function jsonResponse(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function item(overrides: Partial<ReviewQueueItem> = {}): ReviewQueueItem {
  return {
    encounter_id: 'enc-1',
    token_number: 'GEN-007',
    visit_date: '2026-11-18',
    patient: { id: 'p1', full_name: 'Asha Verma', birth_year: 1980, patient_number: 'P000123' },
    department: { id: 'd1', name: 'General OPD' },
    assigned_clinician: null,
    report: { id: 'r1', status: 'draft', draft_kind: 'ai', version_no: 2 },
    open_alert_count: 0,
    submitted_at: '2026-11-18T04:10:00Z',
    ...overrides,
  }
}

function renderQueue() {
  return render(
    <AuthContext.Provider value={clinicianAuth()}>
      <MemoryRouter>
        <ReviewQueuePage />
      </MemoryRouter>
    </AuthContext.Provider>,
  )
}

afterEach(() => {
  vi.useRealTimers()
})

describe('ReviewQueuePage', () => {
  it('lists submitted intakes with status badges and alert markers', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      jsonResponse(200, {
        items: [
          item({ open_alert_count: 2 }),
          item({
            encounter_id: 'enc-2',
            token_number: 'GEN-008',
            patient: { id: 'p2', full_name: 'Ravi Kumar', birth_year: 1975, patient_number: 'P000124' },
            report: { id: 'r2', status: 'needs_rereview', draft_kind: 'basic', version_no: 4 },
          }),
        ],
        total: 2,
        page: 1,
        page_size: 100,
      }),
    )
    renderQueue()

    const first = (await screen.findByText('Asha Verma')).closest('tr')!
    expect(within(first).getByText('Needs review')).toBeInTheDocument()
    expect(within(first).getByText('AI draft')).toBeInTheDocument()
    expect(within(first).getByText(/2 open alerts/)).toBeInTheDocument()
    expect(within(first).getByRole('link', { name: /Review GEN-007/ })).toHaveAttribute('href', '/review/enc-1')

    const second = screen.getByText('Ravi Kumar').closest('tr')!
    expect(within(second).getByText('Needs re-review')).toBeInTheDocument()
    expect(within(second).getByText('Basic draft')).toBeInTheDocument()
    expect(within(second).getByText('None')).toBeInTheDocument()
  })

  it('shows an empty state and refreshes every 30 seconds', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse(200, { items: [], total: 0, page: 1, page_size: 100 }))
      .mockResolvedValue(
        jsonResponse(200, { items: [item()], total: 1, page: 1, page_size: 100 }),
      )
    renderQueue()
    expect(await screen.findByText('Nothing waiting for review')).toBeInTheDocument()

    await act(async () => {
      vi.advanceTimersByTime(30_000)
    })
    expect(await screen.findByText('Asha Verma')).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(String(fetchMock.mock.calls[0][0])).toContain('/api/v1/reviews')
  })

  it('shows an error with retry', async () => {
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        jsonResponse(500, { error: { code: 'internal_error', message: 'Something went wrong.', request_id: 'r-9' } }),
      )
      .mockResolvedValue(jsonResponse(200, { items: [item()], total: 1, page: 1, page_size: 100 }))
    renderQueue()
    expect(await screen.findByRole('alert')).toHaveTextContent('Reference: r-9')
    await act(async () => {
      screen.getByRole('button', { name: 'Try again' }).click()
    })
    expect(await screen.findByText('Asha Verma')).toBeInTheDocument()
  })
})
