import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { apiError, makeMe, mockApi, renderWithAuth } from '../dashboard/shared/testUtils'
import { QuestionnairesPage } from './QuestionnairesPage'

const version = (id: string, version_no: number, status: string) => ({
  id,
  version_no,
  status,
  is_sample: true,
  approved_by_name: status === 'draft' ? null : 'Dr Mehta',
  approved_at: status === 'draft' ? null : '2026-11-10T05:00:00Z',
  published_at: status === 'published' ? '2026-11-11T05:00:00Z' : null,
  question_count: 2,
})

const list = {
  items: [
    {
      id: 'q1',
      name: 'General intake',
      versions: [version('v1', 1, 'published'), version('v2', 2, 'approved'), version('v3', 3, 'draft')],
    },
  ],
}

const definition = {
  title: { en: 'General OPD intake (sample)', hi: 'सामान्य ओपीडी जानकारी (नमूना)' },
  questions: [
    {
      id: 'q_concern',
      type: 'long_text',
      text: { en: 'What is the main problem?', hi: 'मुख्य परेशानी क्या है?' },
      required: true,
      critical: false,
      field: 'chief_concern',
      show_if: null,
    },
  ],
}

describe('QuestionnairesPage', () => {
  it('shows status and sample badges; approve only for clinician approvers on drafts', async () => {
    mockApi({ 'GET /questionnaires': list })
    renderWithAuth(<QuestionnairesPage />, { me: makeMe(['clinician'], ['clinician_approver']) })

    expect(await screen.findByText('Published')).toBeInTheDocument()
    expect(screen.getByText('Approved — not yet published')).toBeInTheDocument()
    expect(screen.getByText('Draft')).toBeInTheDocument()
    expect(screen.getAllByText('Sample — requires clinician review')).toHaveLength(3)
    expect(screen.getByRole('button', { name: 'Approve version 3' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Approve version [12]/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Publish/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'New version' })).not.toBeInTheDocument()
  })

  it('shows neither approve nor publish to a clinician without the approver permission', async () => {
    mockApi({ 'GET /questionnaires': list })
    renderWithAuth(<QuestionnairesPage />, { me: makeMe(['clinician']) })
    await screen.findByText('Published')
    expect(screen.queryByRole('button', { name: /Approve/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Publish/ })).not.toBeInTheDocument()
  })

  it('approves a draft', async () => {
    const user = userEvent.setup()
    const api = mockApi({ 'GET /questionnaires': list, 'POST /questionnaire-versions/v3/approve': version('v3', 3, 'approved') })
    renderWithAuth(<QuestionnairesPage />, { me: makeMe(['clinician'], ['clinician_approver']) })
    await user.click(await screen.findByRole('button', { name: 'Approve version 3' }))
    await waitFor(() => expect(api.callsTo('POST', '/questionnaire-versions/v3/approve')).toHaveLength(1))
    await waitFor(() => expect(api.callsTo('GET', '/questionnaires')).toHaveLength(2))
  })

  it('lets admins publish approved versions and explains a rule conflict', async () => {
    const user = userEvent.setup()
    mockApi({
      'GET /questionnaires': list,
      'POST /questionnaire-versions/v2/publish': apiError(409, 'rules_reference_missing_questions', 'Rules reference missing questions.', [
        { rule_id: 'r1', name: 'Chest pain screening', question_id: 'q_urgent' },
      ]),
    })
    renderWithAuth(<QuestionnairesPage />, { me: makeMe(['facility_admin']) })

    expect(screen.queryByRole('button', { name: /Approve/ })).not.toBeInTheDocument()
    await user.click(await screen.findByRole('button', { name: 'Publish version 2' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Cannot publish')
    expect(alert).toHaveTextContent('Rule “Chest pain screening” uses question q_urgent')
  })

  it('views questions in English and Hindi', async () => {
    const user = userEvent.setup()
    mockApi({ 'GET /questionnaires': list, 'GET /questionnaire-versions/v1': { ...version('v1', 1, 'published'), definition } })
    renderWithAuth(<QuestionnairesPage />, { me: makeMe(['clinician']) })

    await user.click(await screen.findByRole('button', { name: 'View questions of version 1' }))
    const dialog = await screen.findByRole('dialog')
    expect(await within(dialog).findByText('What is the main problem?')).toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: 'हिन्दी (Hindi)' }))
    expect(within(dialog).getByText('मुख्य परेशानी क्या है?')).toBeInTheDocument()
  })

  it('creates a new version from JSON and shows validation problems', async () => {
    const user = userEvent.setup()
    const api = mockApi({
      'GET /questionnaires': list,
      'GET /questionnaire-versions/v3': { ...version('v3', 3, 'draft'), definition },
      'POST /questionnaires/q1/versions': apiError(422, 'validation_error', 'Invalid definition.', [
        { message: 'Question q_concern is missing Hindi text.' },
      ]),
    })
    renderWithAuth(<QuestionnairesPage />, { me: makeMe(['facility_admin']) })

    await user.click(await screen.findByRole('button', { name: 'New version' }))
    const textarea = await screen.findByLabelText('Definition (JSON)')
    expect((textarea as HTMLTextAreaElement).value).toContain('q_concern')

    await user.clear(textarea)
    await user.type(textarea, '{{ broken')
    await user.click(screen.getByRole('button', { name: 'Save draft version' }))
    expect(screen.getByText(/This is not valid JSON/)).toBeInTheDocument()
    expect(api.callsTo('POST', '/questionnaires/q1/versions')).toHaveLength(0)

    await user.clear(textarea)
    await user.type(textarea, '{{"questions": [[]}')
    await user.click(screen.getByRole('button', { name: 'Save draft version' }))
    expect(await screen.findByText('Question q_concern is missing Hindi text.')).toBeInTheDocument()
    expect(api.callsTo('POST', '/questionnaires/q1/versions')[0].body).toEqual({ definition: { questions: [] } })
  })
})
