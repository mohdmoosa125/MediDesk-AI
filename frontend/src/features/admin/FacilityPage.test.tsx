import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { apiError, makeMe, mockApi, renderWithAuth } from '../dashboard/shared/testUtils'
import { FacilityPage } from './FacilityPage'

const facility = {
  id: 'clinic-1',
  name: 'Demo District Hospital',
  timezone: 'Asia/Kolkata',
  supported_languages: ['en', 'hi'],
  address: null,
  contact_line: null,
  report_footer: null,
  kiosk_timeout_seconds: 90,
  ai_enabled: false,
  ai_dpa_reference: null,
  ai_dpa_recorded_at: null,
  demo_mode: true,
  ai_provider: 'mock',
  voice_enabled: false,
  voice_retain_audio: false,
  stt_provider: 'mock',
  voice_audio_dir_configured: false,
  mfa_required: false,
}
const runs = {
  items: [
    {
      id: 'run-1',
      provider: 'mock',
      model: null,
      prompt_version: 'v1',
      cases_total: 32,
      cases_passed: 30,
      passed: false,
      started_at: '2026-11-17T05:00:00Z',
      finished_at: '2026-11-17T05:01:00Z',
    },
  ],
}
const departments = {
  items: [{ id: 'dep-1', name: 'General OPD', code: 'GEN', is_active: true, questionnaire_id: null, published_version_id: null }],
}
const questionnaires = { items: [{ id: 'q1', name: 'General intake', versions: [] }] }

const admin = makeMe(['facility_admin'])

function server(extra: Record<string, unknown> = {}) {
  return mockApi({
    'GET /facility': facility,
    'GET /departments': departments,
    'GET /questionnaires': questionnaires,
    'GET /ai-quality/runs': runs,
    ...extra,
  })
}

describe('FacilityPage', () => {
  it('requires a DPA reference before enabling AI', async () => {
    const user = userEvent.setup()
    const api = server({
      'POST /facility/ai': {
        ...facility,
        ai_enabled: true,
        ai_dpa_reference: 'DPA-2026-01',
        ai_dpa_recorded_at: '2026-11-18T06:00:00Z',
      },
    })
    renderWithAuth(<FacilityPage />, { me: admin })

    await user.click(await screen.findByRole('button', { name: 'Enable AI drafting' }))
    expect(screen.getByText('Enter the DPA reference before enabling AI.')).toBeInTheDocument()
    expect(api.callsTo('POST', '/facility/ai')).toHaveLength(0)

    await user.type(screen.getByLabelText(/DPA reference/), 'DPA-2026-01')
    await user.click(screen.getByRole('button', { name: 'Enable AI drafting' }))

    expect(await screen.findByRole('button', { name: 'Disable AI drafting' })).toBeInTheDocument()
    expect(screen.getByText('Enabled')).toBeInTheDocument()
    expect(api.callsTo('POST', '/facility/ai')[0].body).toEqual({ enabled: true, dpa_reference: 'DPA-2026-01' })
  })

  it('disables AI after confirmation', async () => {
    const user = userEvent.setup()
    const api = server({
      'GET /facility': { ...facility, ai_enabled: true, ai_dpa_reference: 'DPA-1' },
      'POST /facility/ai': { ...facility, ai_enabled: false, ai_dpa_reference: 'DPA-1' },
    })
    renderWithAuth(<FacilityPage />, { me: admin })
    await user.click(await screen.findByRole('button', { name: 'Disable AI drafting' }))
    await user.click(screen.getByRole('button', { name: 'Confirm disable' }))
    expect(await screen.findByRole('button', { name: 'Enable AI drafting' })).toBeInTheDocument()
    expect(api.callsTo('POST', '/facility/ai')[0].body).toEqual({ enabled: false })
  })

  it('saves the profile with validation', async () => {
    const user = userEvent.setup()
    const api = server({ 'PATCH /facility': { ...facility, kiosk_timeout_seconds: 120 } })
    renderWithAuth(<FacilityPage />, { me: admin })

    const timeout = await screen.findByLabelText(/Kiosk idle timeout/)
    await user.clear(timeout)
    await user.type(timeout, '10')
    await user.click(screen.getByRole('button', { name: 'Save profile' }))
    expect(screen.getByText(/between 30 and 600/)).toBeInTheDocument()

    await user.clear(timeout)
    await user.type(timeout, '120')
    await user.click(screen.getByRole('checkbox', { name: /Marathi/ }))
    await user.click(screen.getByRole('button', { name: 'Save profile' }))
    expect(await screen.findByText('Facility profile saved.')).toBeInTheDocument()
    expect(api.callsTo('PATCH', '/facility')[0].body).toMatchObject({
      kiosk_timeout_seconds: 120,
      supported_languages: ['en', 'hi', 'mr'],
      timezone: 'Asia/Kolkata',
    })
  })

  it('adds a department and links a questionnaire', async () => {
    const user = userEvent.setup()
    const api = server({
      'POST /departments': { id: 'dep-2', name: 'Eye OPD', code: 'EYE', is_active: true, questionnaire_id: null, published_version_id: null },
      'PATCH /departments/dep-1': { ...departments.items[0], questionnaire_id: 'q1' },
    })
    renderWithAuth(<FacilityPage />, { me: admin })

    await user.click(await screen.findByRole('button', { name: 'Add department' }))
    const form = screen.getByRole('form', { name: 'Add department' })
    await user.type(within(form).getByLabelText(/Department name/), 'Eye OPD')
    await user.type(within(form).getByLabelText(/Code/), 'eye')
    await user.click(within(form).getByRole('button', { name: 'Add department' }))
    await waitFor(() => expect(api.callsTo('POST', '/departments')).toHaveLength(1))
    expect(api.callsTo('POST', '/departments')[0].body).toEqual({ name: 'Eye OPD', code: 'EYE' })

    await user.click(screen.getByRole('button', { name: 'Edit department General OPD' }))
    const dialog = screen.getByRole('dialog')
    await user.selectOptions(within(dialog).getByLabelText('Questionnaire'), 'q1')
    await user.click(within(dialog).getByRole('button', { name: 'Save department' }))
    await waitFor(() => expect(api.callsTo('PATCH', '/departments/dep-1')).toHaveLength(1))
    expect(api.callsTo('PATCH', '/departments/dep-1')[0].body).toEqual({
      name: 'General OPD',
      is_active: true,
      questionnaire_id: 'q1',
    })
  })

  it('explains in plain words when AI needs a passing quality suite first (409)', async () => {
    const user = userEvent.setup()
    server({
      'POST /facility/ai': apiError(409, 'quality_suite_required', 'quality suite required'),
    })
    renderWithAuth(<FacilityPage />, { me: admin })
    await user.type(await screen.findByLabelText(/DPA reference/), 'DPA-2026-01')
    await user.click(screen.getByRole('button', { name: 'Enable AI drafting' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Run the AI quality suite first')
    expect(alert).toHaveTextContent('have not passed the AI quality suite yet')
  })

  it('lists AI quality runs and runs the suite', async () => {
    const user = userEvent.setup()
    const api = server({
      'POST /ai-quality/runs': {
        id: 'run-2',
        provider: 'mock',
        model: null,
        prompt_version: 'v1',
        cases_total: 32,
        cases_passed: 32,
        passed: true,
        started_at: '2026-11-18T06:00:00Z',
        finished_at: '2026-11-18T06:01:00Z',
      },
    })
    renderWithAuth(<FacilityPage />, { me: admin })

    const table = await screen.findByRole('table', { name: /AI quality runs/ })
    expect(within(table).getByText('30/32')).toBeInTheDocument()
    expect(within(table).getByText('Failed')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Run quality suite' }))
    expect(await screen.findByText(/Quality suite passed: 32 of\s+32 cases passed/)).toBeInTheDocument()
    expect(api.callsTo('POST', '/ai-quality/runs')).toHaveLength(1)
    const rows = within(screen.getByRole('table', { name: /AI quality runs/ })).getAllByRole('row')
    // Header, then the newest run first.
    expect(rows[1]).toHaveTextContent('32/32')
    expect(rows[1]).toHaveTextContent('Passed')
    expect(rows[2]).toHaveTextContent('30/32')
  })

  it('turns voice answers on; audio retention is disabled without a recordings folder', async () => {
    const user = userEvent.setup()
    const api = server({ 'PATCH /facility': { ...facility, voice_enabled: true } })
    renderWithAuth(<FacilityPage />, { me: admin })

    const retain = await screen.findByRole('checkbox', { name: /Keep audio recordings/ })
    expect(retain).toBeDisabled()
    expect(screen.getByText(/no folder for recordings \(VOICE_AUDIO_DIR\)/)).toBeInTheDocument()
    expect(screen.getByText(/approved retention policy/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save voice settings' })).toBeDisabled()

    await user.click(screen.getByRole('checkbox', { name: /Offer voice answers/ }))
    await user.click(screen.getByRole('button', { name: 'Save voice settings' }))
    expect(await screen.findByText('Voice settings saved.')).toBeInTheDocument()
    // Retention is not sent when the server cannot keep recordings.
    expect(api.callsTo('PATCH', '/facility')[0].body).toEqual({ voice_enabled: true })
  })

  it('allows audio retention when the server has a recordings folder', async () => {
    const user = userEvent.setup()
    const withDir = { ...facility, voice_enabled: true, voice_audio_dir_configured: true }
    const api = server({
      'GET /facility': withDir,
      'PATCH /facility': { ...withDir, voice_retain_audio: true },
    })
    renderWithAuth(<FacilityPage />, { me: admin })
    const retain = await screen.findByRole('checkbox', { name: /Keep audio recordings/ })
    expect(retain).toBeEnabled()
    await user.click(retain)
    await user.click(screen.getByRole('button', { name: 'Save voice settings' }))
    await waitFor(() => expect(api.callsTo('PATCH', '/facility')).toHaveLength(1))
    expect(api.callsTo('PATCH', '/facility')[0].body).toEqual({ voice_enabled: true, voice_retain_audio: true })
  })

  it('warns when the kiosk interview is on but cannot run', async () => {
    const blocked = {
      ...facility,
      kiosk_interview_enabled: true,
      kiosk_interview_status: {
        enabled: true,
        can_run: false,
        reason_code: 'quality_gate',
        message: 'The AI provider has no passing quality test run for the interview.',
      },
    }
    server({ 'GET /facility': blocked })
    renderWithAuth(<FacilityPage />, { me: admin })
    expect(await screen.findByText(/The kiosk will use the fixed questions only/)).toHaveTextContent(
      'no passing quality test run',
    )
  })

  it('shows no warning when the interview can run or the switch is off', async () => {
    server({
      'GET /facility': {
        ...facility,
        kiosk_interview_enabled: true,
        kiosk_interview_status: { enabled: true, can_run: true, reason_code: null, message: null },
      },
    })
    const { unmount } = renderWithAuth(<FacilityPage />, { me: admin })
    await screen.findByRole('checkbox', { name: /Ask AI follow-up questions/ })
    expect(screen.queryByText(/fixed questions only/)).not.toBeInTheDocument()
    unmount()

    server({
      'GET /facility': {
        ...facility,
        kiosk_interview_status: { enabled: false, can_run: false, reason_code: 'disabled', message: 'AI is off.' },
      },
    })
    renderWithAuth(<FacilityPage />, { me: admin })
    await screen.findByRole('checkbox', { name: /Ask AI follow-up questions/ })
    expect(screen.queryByText(/fixed questions only/)).not.toBeInTheDocument()
  })

  it('saves the kiosk interview switch', async () => {
    const user = userEvent.setup()
    const api = server({ 'PATCH /facility': { ...facility, kiosk_interview_enabled: true } })
    renderWithAuth(<FacilityPage />, { me: admin })
    await user.click(await screen.findByRole('checkbox', { name: /Ask AI follow-up questions/ }))
    await user.click(screen.getByRole('button', { name: 'Save kiosk interview settings' }))
    expect(await screen.findByText('Kiosk interview settings saved.')).toBeInTheDocument()
    expect(api.callsTo('PATCH', '/facility')[0].body).toEqual({ kiosk_interview_enabled: true })
  })

  it('requires two-step sign-in only after confirmation', async () => {
    const user = userEvent.setup()
    const api = server({ 'PATCH /facility': { ...facility, mfa_required: true } })
    renderWithAuth(<FacilityPage />, { me: admin })

    expect(await screen.findByText(/must set it up at their next sign-in/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Require two-step sign-in' }))
    expect(api.callsTo('PATCH', '/facility')).toHaveLength(0)
    expect(screen.getByText(/This includes you/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Confirm: require two-step sign-in' }))
    expect(await screen.findByText('Two-step sign-in is now required.')).toBeInTheDocument()
    expect(api.callsTo('PATCH', '/facility')[0].body).toEqual({ mfa_required: true })
    expect(screen.getByRole('button', { name: 'Stop requiring two-step sign-in' })).toBeInTheDocument()
  })

  it('shows an error with retry when the facility cannot be loaded', async () => {
    const user = userEvent.setup()
    let attempt = 0
    server({
      'GET /facility': () => (++attempt === 1 ? apiError(500, 'internal_error', 'Something went wrong.', undefined, 'req-f') : facility),
    })
    renderWithAuth(<FacilityPage />, { me: admin })
    expect(await screen.findByText('Reference: req-f')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('button', { name: 'Save profile' })).toBeInTheDocument()
  })
})
