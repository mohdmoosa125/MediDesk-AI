import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { apiError, makeMe, mockApi, renderWithAuth } from '../dashboard/shared/testUtils'
import { MessagesPage } from './MessagesPage'

const threads = {
  items: [
    {
      encounter_id: 'enc-1',
      token_number: 'GEN-004',
      patient_name: 'Asha Verma',
      department_code: 'GEN',
      status: 'awaiting_review',
      visit_date: '2026-11-18',
      unread: 2,
      last_message: {
        preview: 'Please send the patient in after vitals.',
        author_name: 'Dr Rao',
        kind: 'message',
        urgent: true,
        created_at: '2026-11-18T06:00:00Z',
      },
    },
    {
      encounter_id: 'enc-2',
      token_number: 'GEN-005',
      patient_name: 'Ravi Kumar',
      department_code: 'GEN',
      status: 'reviewed',
      visit_date: '2026-11-17',
      unread: 0,
      last_message: {
        preview: 'Report version 1 approved by Dr Rao.',
        author_name: null,
        kind: 'system',
        urgent: false,
        created_at: '2026-11-17T09:00:00Z',
      },
    },
  ],
}

const me = makeMe(['clinician'])

describe('MessagesPage', () => {
  it('lists threads with token, patient, department, unread count and preview', async () => {
    mockApi({ 'GET /messages/threads': threads })
    renderWithAuth(<MessagesPage />, { me })

    const first = await screen.findByRole('button', {
      name: 'Conversation for token GEN-004, Asha Verma, 2 unread',
    })
    expect(first).toHaveTextContent('GEN')
    expect(first).toHaveTextContent('Dr Rao: Please send the patient in after vitals.')
    expect(first).toHaveTextContent('Urgent')
    const second = screen.getByRole('button', { name: 'Conversation for token GEN-005, Ravi Kumar' })
    expect(second).toHaveTextContent('System: Report version 1 approved by Dr Rao.')
    expect(screen.getByText('Choose a conversation')).toBeInTheDocument()
  })

  it('opens the selected thread, marks it read and refreshes the list', async () => {
    const user = userEvent.setup()
    const api = mockApi({
      'GET /messages/threads': threads,
      'GET /encounters/enc-1/messages': {
        items: [
          {
            id: 'm-1',
            encounter_id: 'enc-1',
            kind: 'message',
            body: 'Please send the patient in after vitals.',
            urgent: true,
            author: { id: 'u-doc', full_name: 'Dr Rao', roles: ['clinician'] },
            created_at: '2026-11-18T06:00:00Z',
          },
        ],
        last_read_at: null,
      },
      'POST /encounters/enc-1/messages/read': { last_read_at: '2026-11-18T07:00:00Z' },
    })
    renderWithAuth(<MessagesPage />, { me })

    await user.click(await screen.findByRole('button', { name: /token GEN-004/ }))
    const panel = screen.getByRole('region', { name: 'Selected conversation' })
    expect(within(panel).getByText(/Token GEN-004 · Asha Verma/)).toBeInTheDocument()
    expect(await within(panel).findByRole('log', { name: 'Care team messages' })).toHaveTextContent(
      'Please send the patient in after vitals.',
    )
    expect(within(panel).getByRole('link', { name: 'Open visit' })).toHaveAttribute('href', '/encounters/enc-1')
    expect(within(panel).getByRole('button', { name: 'Back to conversations' })).toBeInTheDocument()

    await waitFor(() => expect(api.callsTo('POST', '/encounters/enc-1/messages/read')).toHaveLength(1))
    await waitFor(() => expect(api.callsTo('GET', '/messages/threads').length).toBeGreaterThanOrEqual(2))

    await user.click(within(panel).getByRole('button', { name: 'Back to conversations' }))
    expect(screen.getByText('Choose a conversation')).toBeInTheDocument()
  })

  it('shows an empty state without threads', async () => {
    mockApi({ 'GET /messages/threads': { items: [] } })
    renderWithAuth(<MessagesPage />, { me })
    expect(await screen.findByText('No conversations yet')).toBeInTheDocument()
  })

  it('shows a load error with reference', async () => {
    mockApi({ 'GET /messages/threads': apiError(500, 'internal_error', 'Something went wrong.', undefined, 'req-th') })
    renderWithAuth(<MessagesPage />, { me })
    expect(await screen.findByRole('alert')).toHaveTextContent('Reference: req-th')
  })
})
