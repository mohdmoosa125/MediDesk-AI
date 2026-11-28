import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { apiError, makeMe, mockApi, renderWithAuth } from '../dashboard/shared/testUtils'
import type { MockCall } from '../dashboard/shared/testUtils'
import { CHAT_POLL_MS, CareTeamChat } from './CareTeamChat'
import type { Message } from './api'

const me = makeMe(['registration_staff'])

function message(overrides: Partial<Message> & { id: string }): Message {
  return {
    encounter_id: 'enc-1',
    kind: 'message',
    body: 'Synthetic message',
    urgent: false,
    author: { id: 'u-doc', full_name: 'Dr Rao', roles: ['clinician'] },
    created_at: '2026-11-18T06:00:00Z',
    ...overrides,
  }
}

const fromDoctor = message({ id: 'm-1', body: 'Please send the patient in after vitals.' })
const fromMe = message({
  id: 'm-2',
  body: 'Vitals done.',
  author: { id: 'user-me', full_name: 'Test User', roles: ['registration_staff'] },
  created_at: '2026-11-18T06:05:00Z',
})
const system = message({
  id: 'm-3',
  kind: 'system',
  author: null,
  body: 'Report version 2 approved by Dr Rao.',
  created_at: '2026-11-18T06:10:00Z',
})

const PATH = '/encounters/enc-1/messages'

function renderChat() {
  return renderWithAuth(<CareTeamChat encounterId="enc-1" />, { me })
}

afterEach(() => {
  vi.useRealTimers()
})

describe('CareTeamChat', () => {
  it('shows messages with author, role and time; own messages on the right; system and urgent styled', async () => {
    mockApi({
      [`GET ${PATH}`]: {
        items: [fromDoctor, fromMe, system, message({ id: 'm-4', urgent: true, body: 'Patient looks worse.', created_at: '2026-11-18T06:12:00Z' })],
        last_read_at: '2026-11-18T07:00:00Z',
      },
    })
    renderChat()

    const doctorText = await screen.findByText('Please send the patient in after vitals.')
    const doctorItem = doctorText.closest('li')!
    expect(doctorItem).toHaveAttribute('data-own', 'false')
    expect(doctorItem).toHaveTextContent('Dr Rao')
    expect(doctorItem).toHaveTextContent('Clinician')
    // 06:00 UTC is 11:30 am in India.
    expect(doctorItem).toHaveTextContent(/11:30/)

    const mine = screen.getByText('Vitals done.').closest('li')!
    expect(mine).toHaveAttribute('data-own', 'true')
    expect(mine.className).toContain('justify-end')
    expect(mine).toHaveTextContent('(you)')

    const systemItem = screen.getByText('Report version 2 approved by Dr Rao.').closest('li')!
    expect(systemItem).toHaveAttribute('data-kind', 'system')
    expect(systemItem).toHaveTextContent('System')

    const urgentItem = screen.getByText('Patient looks worse.').closest('li')!
    expect(urgentItem).toHaveAttribute('data-urgent', 'true')
    expect(urgentItem).toHaveTextContent('Urgent')
    expect(screen.getByRole('log', { name: 'Care team messages' })).toBeInTheDocument()
  })

  it('shows an empty state and explains urgent messages are not Safety Alerts', async () => {
    mockApi({ [`GET ${PATH}`]: { items: [], last_read_at: null } })
    renderChat()
    expect(await screen.findByText('No messages yet')).toBeInTheDocument()
    expect(
      screen.getByText('Urgent messages are not Safety Alerts — use Raise alert for patient safety.'),
    ).toBeInTheDocument()
  })

  it('sends with Enter (trimmed, urgent flag), keeps Shift+Enter as a new line', async () => {
    const user = userEvent.setup()
    const api = mockApi({
      [`GET ${PATH}`]: { items: [], last_read_at: null },
      [`POST ${PATH}`]: (call: MockCall) =>
        message({
          id: 'm-new',
          body: (call.body as { body: string }).body,
          urgent: (call.body as { urgent: boolean }).urgent,
          author: { id: 'user-me', full_name: 'Test User', roles: ['registration_staff'] },
          created_at: '2026-11-18T06:30:00Z',
        }),
    })
    renderChat()

    const box = await screen.findByLabelText('Message')
    await user.type(box, '  Line one{Shift>}{Enter}{/Shift}line two  ')
    expect(box).toHaveValue('  Line one\nline two  ')
    expect(api.callsTo('POST', PATH)).toHaveLength(0)
    expect(screen.getByText('17 / 2000 characters')).toBeInTheDocument()

    await user.click(screen.getByRole('checkbox', { name: 'Mark urgent' }))
    await user.keyboard('{Enter}')

    await waitFor(() => expect(api.callsTo('POST', PATH)).toHaveLength(1))
    expect(api.callsTo('POST', PATH)[0].body).toEqual({ body: 'Line one\nline two', urgent: true })
    const sent = (await screen.findByText(/Line one/)).closest('li')!
    expect(sent).toHaveAttribute('data-own', 'true')
    expect(sent).toHaveAttribute('data-urgent', 'true')
    expect(box).toHaveValue('')
    expect(screen.getByRole('checkbox', { name: 'Mark urgent' })).not.toBeChecked()
  })

  it('refuses empty and over-long messages without calling the server', async () => {
    const user = userEvent.setup()
    const api = mockApi({ [`GET ${PATH}`]: { items: [], last_read_at: null } })
    renderChat()

    await user.click(await screen.findByRole('button', { name: 'Send' }))
    expect(screen.getByText('Write a message before sending.')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'x'.repeat(2005) } })
    expect(screen.getByText('2005 / 2000 characters')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Send' }))
    expect(screen.getByText(/at most 2000 characters. Remove 5 characters/)).toBeInTheDocument()
    expect(api.callsTo('POST', PATH)).toHaveLength(0)
  })

  it('keeps the text and shows the server error when sending fails', async () => {
    const user = userEvent.setup()
    mockApi({
      [`GET ${PATH}`]: { items: [], last_read_at: null },
      [`POST ${PATH}`]: apiError(503, 'unavailable', 'Service unavailable.', undefined, 'req-msg'),
    })
    renderChat()
    const box = await screen.findByLabelText('Message')
    await user.type(box, 'Room 4 is free')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    expect(await screen.findByText('Reference: req-msg')).toBeInTheDocument()
    expect(box).toHaveValue('Room 4 is free')
  })

  it('polls every 10 seconds with after= the newest message time and appends new ones', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let gets = 0
    const api = mockApi({
      [`GET ${PATH}`]: () =>
        ++gets === 1
          ? { items: [fromDoctor], last_read_at: '2026-11-18T07:00:00Z' }
          : { items: [message({ id: 'm-9', body: 'New from the lab.', created_at: '2026-11-18T06:40:00Z' })], last_read_at: '2026-11-18T07:00:00Z' },
      [`POST ${PATH}/read`]: { last_read_at: '2026-11-18T07:01:00Z' },
    })
    renderChat()
    await screen.findByText('Please send the patient in after vitals.')
    expect(api.callsTo('GET', PATH)[0].query.get('after')).toBeNull()

    await act(async () => {
      await vi.advanceTimersByTimeAsync(CHAT_POLL_MS)
    })
    expect(await screen.findByText('New from the lab.')).toBeInTheDocument()
    expect(api.callsTo('GET', PATH)[1].query.get('after')).toBe(fromDoctor.created_at)
    // Earlier message still shown once.
    expect(screen.getAllByText('Please send the patient in after vitals.')).toHaveLength(1)
  })

  it('marks the thread read when it has unread messages from others, not for own messages', async () => {
    const onRead = vi.fn()
    const api = mockApi({
      [`GET ${PATH}`]: { items: [fromDoctor, fromMe], last_read_at: null },
      [`POST ${PATH}/read`]: { last_read_at: '2026-11-18T07:00:00Z' },
    })
    renderWithAuth(<CareTeamChat encounterId="enc-1" onRead={onRead} />, { me })
    await screen.findByText('Vitals done.')
    await waitFor(() => expect(api.callsTo('POST', `${PATH}/read`)).toHaveLength(1))
    await waitFor(() => expect(onRead).toHaveBeenCalledTimes(1))
  })

  it('does not mark read when only own messages are new', async () => {
    const api = mockApi({
      [`GET ${PATH}`]: { items: [fromMe], last_read_at: null },
      [`POST ${PATH}/read`]: { last_read_at: '2026-11-18T07:00:00Z' },
    })
    renderChat()
    await screen.findByText('Vitals done.')
    expect(api.callsTo('POST', `${PATH}/read`)).toHaveLength(0)
  })

  it('shows a load error with retry, then the messages', async () => {
    const user = userEvent.setup()
    let gets = 0
    mockApi({
      [`GET ${PATH}`]: () =>
        ++gets === 1
          ? apiError(500, 'internal_error', 'Something went wrong.', undefined, 'req-chat')
          : { items: [fromMe], last_read_at: null },
    })
    renderChat()
    expect(await screen.findByText('Reference: req-chat')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('Vitals done.')).toBeInTheDocument()
  })

  it('keeps messages and shows a notice when a background check fails', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let gets = 0
    mockApi({
      [`GET ${PATH}`]: () =>
        ++gets === 1 ? { items: [fromMe], last_read_at: null } : apiError(503, 'unavailable', 'Down'),
    })
    renderChat()
    await screen.findByText('Vitals done.')
    await act(async () => {
      await vi.advanceTimersByTimeAsync(CHAT_POLL_MS)
    })
    expect(await screen.findByText(/Could not check for new messages/)).toBeInTheDocument()
    expect(screen.getByText('Vitals done.')).toBeInTheDocument()
  })
})
