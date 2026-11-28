import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { apiError, currentLocation, makeMe, mockApi, renderWithAuth } from '../dashboard/shared/testUtils'
import { PatientProfilePage } from './PatientProfilePage'

const patient = {
  id: 'pat-1',
  patient_number: 'P000001',
  full_name: 'Asha Verma',
  birth_year: 1980,
  sex: 'female',
  preferred_language: 'hi',
  uhid: null,
  mobile: '9876543210',
  created_at: '2026-11-01T05:00:00Z',
  updated_at: '2026-11-01T05:00:00Z',
  encounters: [
    {
      id: 'enc-2',
      visit_date: '2026-11-18',
      department_name: 'General OPD',
      token_number: 'GEN-004',
      status: 'awaiting_review',
      report_status: 'draft',
      report_id: 'rep-2',
    },
    {
      id: 'enc-1',
      visit_date: '2026-11-10',
      department_name: 'General OPD',
      token_number: 'GEN-001',
      status: 'reviewed',
      report_status: 'approved',
      report_id: 'rep-1',
    },
  ],
}

const departments = {
  items: [
    { id: 'dep-1', name: 'General OPD', code: 'GEN', is_active: true, questionnaire_id: 'q1', published_version_id: 'qv1' },
    { id: 'dep-2', name: 'Eye OPD', code: 'EYE', is_active: true, questionnaire_id: null, published_version_id: null },
  ],
}

const render = (me = makeMe(['registration_staff'])) =>
  renderWithAuth(<PatientProfilePage />, { me, route: '/patients/pat-1', path: '/patients/:patientId' })

describe('PatientProfilePage', () => {
  it('shows details and a visit timeline with the PDF link only for the approved report', async () => {
    mockApi({ 'GET /patients/pat-1': patient })
    render()

    expect(await screen.findByRole('heading', { name: 'Asha Verma' })).toBeInTheDocument()
    const visits = screen.getAllByRole('listitem')
    const draftVisit = visits.find((li) => li.textContent?.includes('GEN-004'))!
    const approvedVisit = visits.find((li) => li.textContent?.includes('GEN-001'))!

    expect(within(draftVisit).getByText('Needs review')).toBeInTheDocument()
    expect(within(draftVisit).queryByText('Approved')).not.toBeInTheDocument()
    expect(within(draftVisit).queryByRole('link', { name: /Download PDF/ })).not.toBeInTheDocument()

    expect(within(approvedVisit).getByText('Approved')).toBeInTheDocument()
    expect(within(approvedVisit).getByRole('link', { name: /Download PDF/ })).toHaveAttribute(
      'href',
      '/api/v1/reports/rep-1/pdf',
    )
    expect(within(approvedVisit).getByRole('link', { name: /Open visit/ })).toHaveAttribute('href', '/encounters/enc-1')
  })

  it('edits details and sends only the changed fields', async () => {
    const user = userEvent.setup()
    const api = mockApi({
      'GET /patients/pat-1': patient,
      'PATCH /patients/pat-1': { ...patient, uhid: 'UH-77' },
    })
    render()

    await user.click(await screen.findByRole('button', { name: 'Edit details' }))
    await user.type(screen.getByLabelText(/UHID/), 'UH-77')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))

    expect(await screen.findByText('UH-77')).toBeInTheDocument()
    expect(api.callsTo('PATCH', '/patients/pat-1')[0].body).toEqual({ uhid: 'UH-77' })
  })

  it('starts a new visit and opens the visit page', async () => {
    const user = userEvent.setup()
    const api = mockApi({
      'GET /patients/pat-1': patient,
      'GET /departments': departments,
      'GET /users/clinicians': { items: [{ id: 'doc-1', full_name: 'Dr Mehta', department_ids: ['dep-1'] }] },
      'POST /encounters': { id: 'enc-new' },
    })
    render()

    await user.click(await screen.findByRole('button', { name: 'New visit' }))
    const department = await screen.findByLabelText(/Department/)
    expect(within(department).getByRole('option', { name: /Eye OPD \(no published questionnaire\)/ })).toBeDisabled()

    await user.click(screen.getByRole('button', { name: 'Start visit' }))
    expect(screen.getByText('Choose a department.')).toBeInTheDocument()

    await user.selectOptions(department, 'dep-1')
    await user.selectOptions(screen.getByLabelText(/Clinician/), 'doc-1')
    await user.click(screen.getByRole('button', { name: 'Start visit' }))

    await waitFor(() => expect(currentLocation()).toBe('/encounters/enc-new'))
    expect(api.callsTo('POST', '/encounters')[0].body).toEqual({
      patient_id: 'pat-1',
      department_id: 'dep-1',
      assigned_clinician_id: 'doc-1',
    })
  })

  it('lets clinicians view but not edit or start visits', async () => {
    mockApi({ 'GET /patients/pat-1': patient })
    render(makeMe(['clinician']))
    expect(await screen.findByRole('heading', { name: 'Asha Verma' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Edit details' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'New visit' })).not.toBeInTheDocument()
  })

  it('shows a friendly message on 403 without a retry button', async () => {
    mockApi({ 'GET /patients/pat-1': apiError(403, 'forbidden', 'Forbidden') })
    render()
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('You do not have access')
    expect(within(alert).queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument()
  })

  it('retries after a server error', async () => {
    const user = userEvent.setup()
    let attempt = 0
    mockApi({
      'GET /patients/pat-1': () =>
        ++attempt === 1 ? apiError(500, 'internal_error', 'Something went wrong.', undefined, 'req-55') : patient,
    })
    render()
    expect(await screen.findByRole('alert')).toHaveTextContent('Reference: req-55')
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('heading', { name: 'Asha Verma' })).toBeInTheDocument()
  })
})
