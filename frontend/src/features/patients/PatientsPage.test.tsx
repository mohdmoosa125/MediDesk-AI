import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { apiError, currentLocation, makeMe, mockApi, page, renderWithAuth } from '../dashboard/shared/testUtils'
import { PatientsPage } from './PatientsPage'

const registration = makeMe(['registration_staff'])
const result = {
  id: 'pat-1',
  patient_number: 'P000001',
  full_name: 'Asha Verma',
  birth_year: 1980,
  sex: 'female',
  uhid: 'UH-1',
  mobile_last4: '4321',
  last_visit_date: '2026-11-17',
}

async function fillRegistration(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole('button', { name: 'Register patient' }))
  await user.type(screen.getByLabelText(/Full name/), 'Ravi Kumar')
  await user.type(screen.getByLabelText(/Year of birth/), '1975')
  await user.selectOptions(screen.getByLabelText(/^Sex/), 'male')
  await user.type(screen.getByLabelText(/Mobile/), '9876543210')
}

describe('PatientsPage', () => {
  it('validates the name length before searching', async () => {
    const user = userEvent.setup()
    const api = mockApi({})
    renderWithAuth(<PatientsPage />, { me: registration })

    await user.type(screen.getByRole('searchbox'), 'As')
    await user.click(screen.getByRole('button', { name: 'Search' }))

    expect(screen.getByText('Enter at least 3 letters of the name.')).toBeInTheDocument()
    expect(api.calls).toHaveLength(0)
  })

  it('searches with a POST body (never the URL) and lists results', async () => {
    const user = userEvent.setup()
    const api = mockApi({ 'POST /patients/search': page([result]) })
    renderWithAuth(<PatientsPage />, { me: registration })

    await user.type(screen.getByRole('searchbox'), 'asha  verma')
    await user.click(screen.getByRole('button', { name: 'Search' }))

    const link = await screen.findByRole('link', { name: 'Asha Verma' })
    expect(link).toHaveAttribute('href', '/patients/pat-1')
    expect(screen.getByText('P000001')).toBeInTheDocument()
    const call = api.callsTo('POST', '/patients/search')[0]
    expect(call.body).toMatchObject({ query: 'asha verma', page: 1 })
    expect(String(api.spy.mock.calls[0][0])).toBe('/api/v1/patients/search')
  })

  it('searches by UHID and shows an empty state', async () => {
    const user = userEvent.setup()
    const api = mockApi({ 'POST /patients/search': page([]) })
    renderWithAuth(<PatientsPage />, { me: registration })

    await user.selectOptions(screen.getByLabelText('Search by'), 'uhid')
    await user.type(screen.getByRole('searchbox'), 'UH-9')
    await user.click(screen.getByRole('button', { name: 'Search' }))

    expect(await screen.findByText('No matching patients')).toBeInTheDocument()
    expect(api.callsTo('POST', '/patients/search')[0].body).toMatchObject({ uhid: 'UH-9' })
  })

  it('shows a search error with reference and retries', async () => {
    const user = userEvent.setup()
    let attempt = 0
    mockApi({
      'POST /patients/search': () =>
        ++attempt === 1 ? apiError(500, 'internal_error', 'Something went wrong.', undefined, 'req-777') : page([result]),
    })
    renderWithAuth(<PatientsPage />, { me: registration })

    await user.type(screen.getByRole('searchbox'), 'Asha')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Reference: req-777')

    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('link', { name: 'Asha Verma' })).toBeInTheDocument()
  })

  it('validates the registration form', async () => {
    const user = userEvent.setup()
    const api = mockApi({})
    renderWithAuth(<PatientsPage />, { me: registration })

    await user.click(screen.getByRole('button', { name: 'Register patient' }))
    await user.type(screen.getByLabelText(/Mobile/), '12345')
    await user.click(screen.getAllByRole('button', { name: 'Register patient' })[0])

    expect(screen.getByText('Enter the full name (at least 2 characters).')).toBeInTheDocument()
    expect(screen.getByText('Enter the year of birth.')).toBeInTheDocument()
    expect(screen.getByText(/10-digit mobile number starting with 6/)).toBeInTheDocument()
    expect(api.calls).toHaveLength(0)
  })

  it('warns about possible duplicates and creates only after explicit confirmation', async () => {
    const user = userEvent.setup()
    const api = mockApi({
      'POST /patients': (call: { body: { confirm_not_duplicate?: boolean } }) =>
        call.body.confirm_not_duplicate
          ? { ...result, id: 'pat-new', full_name: 'Ravi Kumar', encounters: [] }
          : apiError(409, 'possible_duplicate', 'A similar patient exists.', [
              { id: 'pat-old', patient_number: 'P000042', full_name: 'Ravi Kumar', birth_year: 1975, uhid: null },
            ]),
    })
    renderWithAuth(<PatientsPage />, { me: registration, route: '/patients', path: '/patients' })

    await fillRegistration(user)
    await user.click(screen.getAllByRole('button', { name: 'Register patient' })[0])

    const dialog = await screen.findByRole('dialog', { name: 'Possible duplicate patient' })
    expect(within(dialog).getByText('P000042 · Born 1975')).toBeInTheDocument()
    expect(api.callsTo('POST', '/patients')[0].body).toMatchObject({
      full_name: 'Ravi Kumar',
      birth_year: 1975,
      sex: 'male',
      mobile: '9876543210',
      confirm_not_duplicate: false,
    })

    await user.click(within(dialog).getByRole('button', { name: 'Create new — different person' }))

    await waitFor(() => expect(currentLocation()).toBe('/patients/pat-new'))
    expect(api.callsTo('POST', '/patients')[1].body).toMatchObject({ confirm_not_duplicate: true })
  })

  it('"Use existing" opens the existing patient instead of creating one', async () => {
    const user = userEvent.setup()
    const api = mockApi({
      'POST /patients': apiError(409, 'possible_duplicate', 'A similar patient exists.', [
        { id: 'pat-old', patient_number: 'P000042', full_name: 'Ravi Kumar', birth_year: 1975, uhid: null },
      ]),
    })
    renderWithAuth(<PatientsPage />, { me: registration, route: '/patients', path: '/patients' })

    await fillRegistration(user)
    await user.click(screen.getAllByRole('button', { name: 'Register patient' })[0])
    await user.click(await screen.findByRole('button', { name: 'Use existing patient P000042' }))

    expect(currentLocation()).toBe('/patients/pat-old')
    expect(api.callsTo('POST', '/patients')).toHaveLength(1)
  })

  it('explains when the UHID is already in use', async () => {
    const user = userEvent.setup()
    mockApi({
      'POST /patients': apiError(409, 'uhid_in_use', 'UHID already used.', [
        { id: 'pat-9', patient_number: 'P000009' },
      ]),
    })
    renderWithAuth(<PatientsPage />, { me: registration })

    await fillRegistration(user)
    await user.type(screen.getByLabelText(/UHID/), 'UH-9')
    await user.click(screen.getAllByRole('button', { name: 'Register patient' })[0])

    expect(await screen.findByText('This UHID is already used by another patient.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open patient P000009' })).toHaveAttribute('href', '/patients/pat-9')
  })

  it('hides registration from clinicians', () => {
    mockApi({})
    renderWithAuth(<PatientsPage />, { me: makeMe(['clinician']) })
    expect(screen.queryByRole('button', { name: 'Register patient' })).not.toBeInTheDocument()
    expect(screen.getByRole('search', { name: 'Patient search' })).toBeInTheDocument()
  })
})
