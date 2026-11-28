import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { apiError, makeMe, mockApi, renderWithAuth } from '../dashboard/shared/testUtils'
import type { MockCall } from '../dashboard/shared/testUtils'
import { EncounterPage } from './EncounterPage'

const toDataURL = vi.hoisted(() => vi.fn(async (text: string) => `data:image/png;base64,${btoa(text)}`))
vi.mock('qrcode', () => ({ default: { toDataURL } }))

const detail = {
  id: 'enc-1',
  status: 'waiting_for_intake',
  row_version: 3,
  visit_date: '2026-11-18',
  token_number: 'GEN-004',
  patient: {
    id: 'pat-1',
    full_name: 'Asha Verma',
    birth_year: 1980,
    sex: 'female',
    patient_number: 'P000001',
    uhid: null,
    preferred_language: 'hi',
  },
  department: { id: 'dep-1', name: 'General OPD' },
  assigned_clinician: null,
  questionnaire_version_id: 'qv1',
  intake: {
    session_id: 's1',
    code: 'K7P2QX',
    link_path: '/i/K7P2QX',
    channel: 'kiosk',
    status: 'issued',
    respondent: null,
    expires_at: '2026-11-18T08:00:00Z',
    started_at: null,
    submitted_at: null,
    help_requested_at: null,
  },
  status_history: [
    {
      from_status: null,
      to_status: 'waiting_for_intake',
      actor_type: 'staff',
      actor_name: 'Reception One',
      reason: null,
      created_at: '2026-11-18T06:00:00Z',
    },
  ],
  open_alerts: [],
  consent: null,
  report: null,
}

/** Care-team chat on the visit page: empty thread unless a test says otherwise. */
const chat = { 'GET /encounters/enc-1/messages': { items: [], last_read_at: null } }

const render = (me = makeMe(['registration_staff'])) =>
  renderWithAuth(<EncounterPage />, { me, route: '/encounters/enc-1', path: '/encounters/:encounterId' })

describe('EncounterPage', () => {
  it('shows the intake code large with a QR image of the phone link, and a print-only slip', async () => {
    mockApi({ ...chat, 'GET /encounters/enc-1': detail })
    render()

    expect(await screen.findByRole('heading', { name: 'Token GEN-004 · Asha Verma' })).toBeInTheDocument()
    expect(screen.getByText('Intake code K 7 P 2 Q X').closest('p')).toHaveTextContent('K7P2QX')
    const qr = await screen.findByRole('img', { name: /QR code/ })
    expect(qr).toHaveAttribute('src', `data:image/png;base64,${btoa(`${window.location.origin}/i/K7P2QX`)}`)
    expect(toDataURL).toHaveBeenCalledWith(`${window.location.origin}/i/K7P2QX`, expect.anything())

    // Print slip: token, code and bilingual instructions, but no patient name.
    const slip = document.getElementById('intake-slip')!
    expect(slip).toHaveTextContent('GEN-004')
    expect(slip).toHaveTextContent('K7P2QX')
    expect(slip).toHaveTextContent('If you feel very unwell, tell a staff member now.')
    expect(slip).toHaveTextContent('अगर आप बहुत अस्वस्थ')
    expect(slip).not.toHaveTextContent('Asha')

    const print = vi.spyOn(window, 'print').mockImplementation(() => undefined)
    await userEvent.click(screen.getByRole('button', { name: 'Print slip' }))
    expect(print).toHaveBeenCalled()

    expect(screen.getByRole('link', { name: 'Start staff-assisted intake' })).toHaveAttribute(
      'href',
      '/encounters/enc-1/assist',
    )
  })

  it('reissues the intake code', async () => {
    const user = userEvent.setup()
    const api = mockApi({ ...chat,
      'GET /encounters/enc-1': detail,
      'POST /encounters/enc-1/intake-code': {
        ...detail,
        intake: { ...detail.intake, code: 'ZZ9Y8W', link_path: '/i/ZZ9Y8W' },
      },
    })
    render()

    await user.click(await screen.findByRole('button', { name: 'New code' }))
    expect(await screen.findByText('Intake code Z Z 9 Y 8 W')).toBeInTheDocument()
    expect(api.callsTo('POST', '/encounters/enc-1/intake-code')).toHaveLength(1)
  })

  it('asks before replacing a code while the patient is answering', async () => {
    const user = userEvent.setup()
    const api = mockApi({ ...chat,
      'GET /encounters/enc-1': {
        ...detail,
        status: 'intake_in_progress',
        intake: { ...detail.intake, status: 'active', code: null, link_path: null },
      },
      'POST /encounters/enc-1/intake-code': detail,
    })
    render()

    await user.click(await screen.findByRole('button', { name: 'New code' }))
    const dialog = screen.getByRole('dialog', { name: 'Issue a new code?' })
    expect(api.callsTo('POST', '/encounters/enc-1/intake-code')).toHaveLength(0)
    await user.click(within(dialog).getByRole('button', { name: 'Issue new code' }))
    expect(await screen.findByText('Intake code K 7 P 2 Q X')).toBeInTheDocument()
  })

  it('cancels the visit only with a reason, sending the row version', async () => {
    const user = userEvent.setup()
    const api = mockApi({ ...chat,
      'GET /encounters/enc-1': detail,
      'POST /encounters/enc-1/status': (call: MockCall) => ({
        ...detail,
        status: 'cancelled',
        intake: null,
        row_version: 4,
        status_history: [
          ...detail.status_history,
          {
            from_status: 'waiting_for_intake',
            to_status: 'cancelled',
            actor_type: 'staff',
            actor_name: 'Test User',
            reason: (call.body as { reason: string }).reason,
            created_at: '2026-11-18T06:30:00Z',
          },
        ],
      }),
    })
    render()

    await user.click(await screen.findByRole('button', { name: 'Cancel visit' }))
    const dialog = screen.getByRole('dialog', { name: 'Cancel this visit?' })
    await user.click(within(dialog).getByRole('button', { name: 'Cancel visit' }))
    expect(within(dialog).getByText('Enter a reason (at least 3 characters).')).toBeInTheDocument()
    expect(api.callsTo('POST', '/encounters/enc-1/status')).toHaveLength(0)

    await user.type(within(dialog).getByLabelText(/Reason/), 'Patient left')
    await user.click(within(dialog).getByRole('button', { name: 'Cancel visit' }))

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(api.callsTo('POST', '/encounters/enc-1/status')[0].body).toEqual({
      to_status: 'cancelled',
      row_version: 3,
      reason: 'Patient left',
    })
    expect(screen.getByText('Reason: Patient left')).toBeInTheDocument()
    expect(screen.getAllByText('Cancelled').length).toBeGreaterThan(0)
  })

  it('switches to manual intake', async () => {
    const user = userEvent.setup()
    const api = mockApi({ ...chat,
      'GET /encounters/enc-1': detail,
      'POST /encounters/enc-1/status': { ...detail, status: 'manual_intake', row_version: 4 },
    })
    render()
    await user.click(await screen.findByRole('button', { name: 'Switch to manual intake' }))
    const dialog = screen.getByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Switch to manual intake' }))
    await waitFor(() => expect(api.callsTo('POST', '/encounters/enc-1/status')).toHaveLength(1))
    expect(api.callsTo('POST', '/encounters/enc-1/status')[0].body).toEqual({
      to_status: 'manual_intake',
      row_version: 3,
    })
  })

  it('reloads and explains when the visit was changed by someone else (409 stale)', async () => {
    const user = userEvent.setup()
    let gets = 0
    mockApi({ ...chat,
      'GET /encounters/enc-1': () => (++gets === 1 ? detail : { ...detail, status: 'needs_staff_assistance', row_version: 5 }),
      'POST /encounters/enc-1/status': apiError(409, 'stale', 'This visit was changed.'),
    })
    render()
    await user.click(await screen.findByRole('button', { name: 'Switch to manual intake' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Switch to manual intake' }))

    expect(await screen.findByText(/Someone else changed this visit/)).toBeInTheDocument()
    await waitFor(() => expect(gets).toBe(2))
  })

  it('raises a manual alert with a reason', async () => {
    const user = userEvent.setup()
    const api = mockApi({ ...chat, 'GET /encounters/enc-1': detail, 'POST /encounters/enc-1/alerts': { id: 'al-1' } })
    render()

    await user.click(await screen.findByRole('button', { name: 'Raise alert' }))
    await user.type(screen.getByLabelText(/What is the concern/), 'Looks very pale')
    await user.click(screen.getByRole('button', { name: 'Send alert' }))

    expect(await screen.findByText(/Alert raised/)).toBeInTheDocument()
    expect(api.callsTo('POST', '/encounters/enc-1/alerts')[0].body).toEqual({ reason: 'Looks very pale' })
  })

  it('offers PDF links only for an approved report, and Open review to clinicians', async () => {
    mockApi({ ...chat,
      'GET /encounters/enc-1': {
        ...detail,
        status: 'reviewed',
        intake: null,
        consent: { decision: 'accepted', language: 'hi', created_at: '2026-11-18T06:10:00Z' },
        report: { id: 'rep-1', status: 'approved' },
      },
    })
    render(makeMe(['clinician']))

    expect(await screen.findByRole('link', { name: 'Open PDF' })).toHaveAttribute('href', '/api/v1/reports/rep-1/pdf')
    expect(screen.getByRole('link', { name: 'Download PDF' })).toHaveAttribute(
      'href',
      '/api/v1/reports/rep-1/pdf?download=1',
    )
    expect(screen.getByRole('link', { name: 'Open review' })).toHaveAttribute('href', '/review/enc-1')
    expect(screen.getByText('Accepted')).toBeInTheDocument()
    // Clinicians cannot reissue codes.
    expect(screen.queryByRole('button', { name: 'New code' })).not.toBeInTheDocument()
  })

  it('never offers a PDF for a draft report', async () => {
    mockApi({ ...chat,
      'GET /encounters/enc-1': { ...detail, status: 'awaiting_review', intake: null, report: { id: 'rep-1', status: 'draft' } },
    })
    render()
    expect(await screen.findByText('Needs review')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /PDF/ })).not.toBeInTheDocument()
    expect(screen.queryByText('Approved')).not.toBeInTheDocument()
  })

  it('shows the care team chat for the visit and sends a message', async () => {
    const user = userEvent.setup()
    const api = mockApi({
      'GET /encounters/enc-1': detail,
      'GET /encounters/enc-1/messages': {
        items: [
          {
            id: 'm-1',
            encounter_id: 'enc-1',
            kind: 'message',
            body: 'Patient is back from the lab.',
            urgent: false,
            author: { id: 'u-9', full_name: 'Nurse Kavita', roles: ['clinician'] },
            created_at: '2026-11-18T06:20:00Z',
          },
        ],
        last_read_at: '2026-11-18T06:30:00Z',
      },
      'POST /encounters/enc-1/messages': {
        id: 'm-2',
        encounter_id: 'enc-1',
        kind: 'message',
        body: 'Thanks, sending them in.',
        urgent: false,
        author: { id: 'user-me', full_name: 'Test User', roles: ['registration_staff'] },
        created_at: '2026-11-18T06:31:00Z',
      },
    })
    render()

    const panel = (await screen.findByRole('heading', { name: 'Care team' })).closest('section')!
    expect(await within(panel).findByText('Patient is back from the lab.')).toBeInTheDocument()
    await user.type(within(panel).getByLabelText('Message'), 'Thanks, sending them in.{Enter}')
    expect(await within(panel).findByText('Thanks, sending them in.')).toBeInTheDocument()
    expect(api.callsTo('POST', '/encounters/enc-1/messages')[0].body).toEqual({
      body: 'Thanks, sending them in.',
      urgent: false,
    })
  })

  it('shows not found without a retry for a missing visit', async () => {
    mockApi({ ...chat, 'GET /encounters/enc-1': apiError(404, 'not_found', 'Not found') })
    render()
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Not found')
    expect(within(alert).queryByRole('button')).not.toBeInTheDocument()
  })
})

describe('EncounterPage — reprint of the patient sheet', () => {
  const printed = { printed_at: '2026-11-18T07:00:00Z', is_reprint: false }
  const report = { id: 'rep-1', status: 'draft' }

  function stubPrintFrame() {
    const print = vi.fn()
    URL.createObjectURL = vi.fn(() => 'blob:sheet')
    URL.revokeObjectURL = vi.fn()
    const append = document.body.appendChild.bind(document.body)
    vi.spyOn(document.body, 'appendChild').mockImplementation(<T extends Node>(node: T): T => {
      if (node instanceof HTMLIFrameElement) {
        Object.defineProperty(node, 'contentWindow', {
          value: {
            focus: vi.fn(),
            print,
            addEventListener: (_: string, listener: () => void) => queueMicrotask(listener),
          },
        })
        queueMicrotask(() => node.onload?.(new Event('load')))
        return node
      }
      return append(node)
    })
    return print
  }

  it('reprints the last printed sheet from the intake panel', async () => {
    const print = stubPrintFrame()
    const user = userEvent.setup()
    const api = mockApi({
      ...chat,
      'GET /encounters/enc-1': { ...detail, report, sheet: printed },
      'POST /encounters/enc-1/sheet/reprint': new Response(new Blob(['%PDF-1.4']), {
        status: 200,
        headers: { 'Content-Type': 'application/pdf' },
      }),
    })
    render()

    await user.click(await screen.findByRole('button', { name: 'Reprint sheet' }))

    await waitFor(() => expect(print).toHaveBeenCalledTimes(1))
    expect(api.callsTo('POST', '/encounters/enc-1/sheet/reprint')).toHaveLength(1)
  })

  it('offers Print sheet when the kiosk never printed, and no button without a report', async () => {
    const print = stubPrintFrame()
    const user = userEvent.setup()
    mockApi({
      ...chat,
      'GET /encounters/enc-1': { ...detail, report, sheet: null },
      'POST /encounters/enc-1/sheet/reprint': new Response(new Blob(['%PDF-1.4']), {
        status: 200,
        headers: { 'Content-Type': 'application/pdf' },
      }),
    })
    render()

    await user.click(await screen.findByRole('button', { name: 'Print sheet' }))
    await waitFor(() => expect(print).toHaveBeenCalledTimes(1))
    expect(screen.queryByRole('button', { name: 'Reprint sheet' })).not.toBeInTheDocument()
  })

  it('has no print button while the visit has no report', async () => {
    mockApi({ ...chat, 'GET /encounters/enc-1': { ...detail, sheet: null } })
    render()

    await screen.findByRole('heading', { name: 'Token GEN-004 · Asha Verma' })
    expect(screen.queryByRole('button', { name: /print sheet/i })).not.toBeInTheDocument()
  })

  it('shows a distinct message when there is nothing to print (409)', async () => {
    const user = userEvent.setup()
    mockApi({
      ...chat,
      'GET /encounters/enc-1': { ...detail, report, sheet: printed },
      'POST /encounters/enc-1/sheet/reprint': apiError(409, 'no_report', 'No report'),
    })
    render()

    await user.click(await screen.findByRole('button', { name: 'Reprint sheet' }))

    expect(
      await screen.findByText('There is no report to print for this visit yet.'),
    ).toBeInTheDocument()
  })

  it('sends a signed-out session through the normal sign-in handling (401)', async () => {
    const user = userEvent.setup()
    const unauthorized = vi.fn()
    window.addEventListener('medidesk:unauthorized', unauthorized)
    mockApi({
      ...chat,
      'GET /encounters/enc-1': { ...detail, report, sheet: printed },
      'POST /encounters/enc-1/sheet/reprint': apiError(401, 'unauthorized', 'Sign in'),
    })
    render()

    await user.click(await screen.findByRole('button', { name: 'Reprint sheet' }))

    await waitFor(() => expect(unauthorized).toHaveBeenCalled())
    window.removeEventListener('medidesk:unauthorized', unauthorized)
    expect(screen.queryByText(/could not be printed/)).not.toBeInTheDocument()
  })

  it('says so when the reprint fails', async () => {
    const user = userEvent.setup()
    mockApi({
      ...chat,
      'GET /encounters/enc-1': { ...detail, report, sheet: printed },
      'POST /encounters/enc-1/sheet/reprint': apiError(500, 'error', 'Boom'),
    })
    render()

    await user.click(await screen.findByRole('button', { name: 'Reprint sheet' }))

    expect(
      await screen.findByText('The sheet could not be printed. Please try again.'),
    ).toBeInTheDocument()
  })
})
