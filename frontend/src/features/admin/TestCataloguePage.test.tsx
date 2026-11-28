import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { apiError, makeMe, mockApi, renderWithAuth } from '../dashboard/shared/testUtils'
import { TestCataloguePage } from './TestCataloguePage'

const entry = (over: Record<string, unknown>) => ({
  id: 't1',
  code: 'cbc',
  name_en: 'Complete blood count',
  name_hi: 'पूर्ण रक्त गणना',
  status: 'placeholder',
  is_placeholder: true,
  is_sample: false,
  label: 'Placeholder — not clinically validated',
  created_by_id: 'someone-else',
  created_by_name: 'Neha Admin',
  approved_by_name: null,
  approved_at: null,
  retired_at: null,
  created_at: '2026-11-18T04:00:00Z',
  ...over,
})

const entries = {
  items: [
    entry({}),
    entry({
      id: 't2',
      code: 'ecg',
      name_en: 'ECG',
      name_hi: null,
      status: 'approved',
      is_placeholder: false,
      is_sample: true,
      label: 'Sample — not clinically validated',
      approved_by_name: 'Dr Prakash',
      approved_at: '2026-11-10T05:00:00Z',
    }),
    entry({ id: 't3', code: 'old_test', name_en: 'Old test', status: 'retired', is_placeholder: false, label: null }),
  ],
  total: 3,
}

const section = async (name: RegExp) => (await screen.findByRole('heading', { name })).closest('section')!

describe('TestCataloguePage', () => {
  it('labels placeholder and sample entries and hides retired ones by default', async () => {
    const user = userEvent.setup()
    mockApi({ 'GET /test-catalogue': entries })
    renderWithAuth(<TestCataloguePage />, { me: makeMe(['clinician']) })

    const placeholder = await section(/Complete blood count/)
    expect(within(placeholder).getByText('Placeholder — not clinically validated')).toBeInTheDocument()
    expect(within(placeholder).getByText('पूर्ण रक्त गणना')).toHaveAttribute('lang', 'hi')
    const sample = await section(/ECG/)
    expect(within(sample).getByText('Sample — not clinically validated')).toBeInTheDocument()
    expect(within(sample).getByText(/Approved by Dr Prakash, 10 Nov 2026, 10:30 am/)).toBeInTheDocument()
    expect(screen.queryByText('Old test')).not.toBeInTheDocument()

    await user.click(screen.getByRole('checkbox', { name: 'Show retired tests' }))
    expect(screen.getByRole('heading', { name: /Old test/ })).toBeInTheDocument()
    // A clinician without the approver permission cannot approve, but may retire.
    expect(screen.queryByRole('button', { name: /Approve/ })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retire test ECG' })).toBeInTheDocument()
  })

  it('reception staff see no actions (page is guarded by role; no buttons rendered)', async () => {
    mockApi({ 'GET /test-catalogue': entries })
    renderWithAuth(<TestCataloguePage />, { me: makeMe(['registration_staff']) })
    await section(/Complete blood count/)
    expect(screen.queryByRole('button', { name: /Approve|Retire|Add test/ })).not.toBeInTheDocument()
  })

  it('lets another clinician approver approve a placeholder', async () => {
    const user = userEvent.setup()
    const api = mockApi({
      'GET /test-catalogue': entries,
      'POST /test-catalogue/t1/approve': entry({ status: 'approved' }),
    })
    renderWithAuth(<TestCataloguePage />, { me: makeMe(['clinician'], ['clinician_approver']) })

    await user.click(await screen.findByRole('button', { name: 'Approve test Complete blood count' }))
    await waitFor(() => expect(api.callsTo('POST', '/test-catalogue/t1/approve')).toHaveLength(1))
    expect(screen.queryByRole('button', { name: 'Approve test ECG' })).not.toBeInTheDocument()
  })

  it('does not offer approval to the person who added the entry', async () => {
    mockApi({ 'GET /test-catalogue': { items: [entry({ created_by_id: 'user-me' })], total: 1 } })
    renderWithAuth(<TestCataloguePage />, { me: makeMe(['clinician'], ['clinician_approver']) })

    expect(await screen.findByText(/Another Clinician Approver must approve it/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Approve test/ })).not.toBeInTheDocument()
  })

  it('shows the server refusal when approval is not allowed', async () => {
    const user = userEvent.setup()
    mockApi({
      'GET /test-catalogue': entries,
      'POST /test-catalogue/t1/approve': () =>
        apiError(409, 'same_person_not_allowed', 'You added this test. Another Clinician Approver must approve it.'),
    })
    renderWithAuth(<TestCataloguePage />, { me: makeMe(['clinician'], ['clinician_approver']) })
    await user.click(await screen.findByRole('button', { name: 'Approve test Complete blood count' }))
    expect(await screen.findByText(/Another Clinician Approver must approve it/)).toBeInTheDocument()
  })

  it('reloads the list after a refused action so stale buttons disappear', async () => {
    const user = userEvent.setup()
    let loads = 0
    const approvedNow = { items: [entry({ status: 'approved', is_placeholder: false, label: null, approved_by_name: 'Dr Other', approved_at: '2026-11-18T05:00:00Z' })], total: 1 }
    const api = mockApi({
      'GET /test-catalogue': () => (++loads === 1 ? entries : approvedNow),
      'POST /test-catalogue/t1/approve': () =>
        apiError(409, 'invalid_status', 'Only an entry waiting for approval can be approved.'),
    })
    renderWithAuth(<TestCataloguePage />, { me: makeMe(['clinician'], ['clinician_approver']) })
    await user.click(await screen.findByRole('button', { name: 'Approve test Complete blood count' }))
    expect(await screen.findByText(/Only an entry waiting for approval/)).toBeInTheDocument()
    await waitFor(() => expect(api.callsTo('GET', '/test-catalogue').length).toBeGreaterThanOrEqual(2))
    await waitFor(() =>
      expect(screen.queryByRole('button', { name: 'Approve test Complete blood count' })).not.toBeInTheDocument(),
    )
    expect(screen.getByText(/Approved by Dr Other/)).toBeInTheDocument()
  })

  it('reloads the list after a refused retire (entry gone)', async () => {
    const user = userEvent.setup()
    let loads = 0
    const api = mockApi({
      'GET /test-catalogue': () => (++loads === 1 ? entries : { items: [entries.items[0]], total: 1 }),
      'POST /test-catalogue/t2/retire': () => apiError(404, 'not_found', 'Not found.'),
    })
    renderWithAuth(<TestCataloguePage />, { me: makeMe(['facility_admin']) })
    await user.click(await screen.findByRole('button', { name: 'Retire test ECG' }))
    await user.click(screen.getByRole('button', { name: 'Confirm retire' }))
    await waitFor(() => expect(api.callsTo('GET', '/test-catalogue').length).toBeGreaterThanOrEqual(2))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Retire test ECG' })).not.toBeInTheDocument())
  })

  it('lets an admin retire an entry after confirming', async () => {
    const user = userEvent.setup()
    const api = mockApi({
      'GET /test-catalogue': entries,
      'POST /test-catalogue/t2/retire': entry({ id: 't2', status: 'retired' }),
    })
    renderWithAuth(<TestCataloguePage />, { me: makeMe(['facility_admin']) })

    await user.click(await screen.findByRole('button', { name: 'Retire test ECG' }))
    await user.click(screen.getByRole('button', { name: 'Confirm retire' }))
    await waitFor(() => expect(api.callsTo('POST', '/test-catalogue/t2/retire')).toHaveLength(1))
  })

  it('adds a test, checking the code format first', async () => {
    const user = userEvent.setup()
    const api = mockApi({ 'GET /test-catalogue': { items: [], total: 0 }, 'POST /test-catalogue': entry({ id: 't9' }) })
    renderWithAuth(<TestCataloguePage />, { me: makeMe(['facility_admin']) })

    expect(await screen.findByText('No tests to show')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Add test' }))
    await user.type(screen.getByLabelText(/^Code/), 'Blood Sugar')
    await user.type(screen.getByLabelText(/Name \(English\)/), '  Random   blood sugar ')
    await user.click(screen.getByRole('button', { name: 'Save as placeholder' }))
    expect(screen.getByText(/Use 2 to 40 lower-case letters/)).toBeInTheDocument()
    expect(api.callsTo('POST', '/test-catalogue')).toHaveLength(0)

    await user.clear(screen.getByLabelText(/^Code/))
    await user.type(screen.getByLabelText(/^Code/), 'blood_sugar_random')
    await user.click(screen.getByRole('button', { name: 'Save as placeholder' }))
    await waitFor(() => expect(api.callsTo('POST', '/test-catalogue')).toHaveLength(1))
    expect(api.callsTo('POST', '/test-catalogue')[0].body).toEqual({
      code: 'blood_sugar_random',
      name_en: 'Random blood sugar',
    })
  })

  it('shows a duplicate code refusal from the server', async () => {
    const user = userEvent.setup()
    mockApi({
      'GET /test-catalogue': { items: [], total: 0 },
      'POST /test-catalogue': () =>
        apiError(409, 'duplicate_code', 'A test with this code already exists. Retire it first to replace it.'),
    })
    renderWithAuth(<TestCataloguePage />, { me: makeMe(['clinician']) })
    await user.click(await screen.findByRole('button', { name: 'Add test' }))
    await user.type(screen.getByLabelText(/^Code/), 'cbc')
    await user.type(screen.getByLabelText(/Name \(English\)/), 'CBC')
    await user.type(screen.getByLabelText(/Name \(Hindi\)/), 'सीबीसी')
    await user.click(screen.getByRole('button', { name: 'Save as placeholder' }))
    expect(await screen.findByText(/already exists/)).toBeInTheDocument()
  })

  it('shows an error with retry', async () => {
    const user = userEvent.setup()
    let attempt = 0
    mockApi({
      'GET /test-catalogue': () =>
        ++attempt === 1 ? apiError(500, 'internal_error', 'Something went wrong.', undefined, 'req-tc') : entries,
    })
    renderWithAuth(<TestCataloguePage />, { me: makeMe(['facility_admin']) })
    expect(await screen.findByText('Reference: req-tc')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('heading', { name: /Complete blood count/ })).toBeInTheDocument()
  })
})
