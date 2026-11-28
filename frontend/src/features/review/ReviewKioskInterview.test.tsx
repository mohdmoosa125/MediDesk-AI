/** Review page for a kiosk AI interview visit (spec-kiosk-ai-interview, story 4): follow-up
 * history, follow-up answers as sources, and read-only catalogue test suggestions. */
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { describe, expect, it } from 'vitest'
import { AuthContext } from '../auth/auth'
import type { Question } from '../intake/types'
import { withFollowUpQuestions } from './followUps'
import { SUGGESTED_TESTS_COPY } from './labels'
import { ReviewPage } from './ReviewPage'
import { clinicianAuth } from './testing/authStub'
import { createFakeReviewServer, type FakeReviewOptions } from './testing/fakeReviewServer'
import type { DraftContent, ReviewAnswer } from './types'

function setup(options: FakeReviewOptions = {}) {
  const server = createFakeReviewServer(options)
  const user = userEvent.setup()
  const view = render(
    <AuthContext.Provider value={clinicianAuth()}>
      <MemoryRouter initialEntries={['/review/enc-1']}>
        <Routes>
          <Route path="review/:encounterId" element={<ReviewPage />} />
        </Routes>
      </MemoryRouter>
    </AuthContext.Provider>,
  )
  return { server, user, ...view }
}

const loaded = () => screen.findByRole('heading', { name: 'Review — token GEN-007' })
const HPI = 'History of present illness (kiosk follow-up questions)'

describe('Review — kiosk AI interview report', () => {
  it('shows the follow-up history citing the follow-up answers', async () => {
    const { user, container } = setup({ kioskInterview: true })
    await loaded()

    const hpi = screen.getByRole('region', { name: HPI })
    expect(within(hpi).getByText('Three days ago')).toBeInTheDocument()
    expect(within(hpi).getByText('नहीं')).toBeInTheDocument()
    expect(
      within(hpi).getByText('Source: Kiosk follow-up: When did this problem start?'),
    ).toBeInTheDocument()
    expect(
      within(hpi).getByText('Source: Kiosk follow-up: क्या यह पहले भी कभी हुआ है?'),
    ).toBeInTheDocument()

    // Original answers list the follow-ups (badge) right after the main complaint.
    const answers = screen.getByRole('region', { name: /Original answers/ })
    expect(within(answers).getAllByText('Kiosk follow-up')).toHaveLength(2)
    const ids = [...container.querySelectorAll('[data-answer-id]')].map((el) =>
      el.getAttribute('data-answer-id'),
    )
    expect(ids.indexOf('a-turn-1')).toBeGreaterThan(ids.indexOf('a-concern'))
    expect(ids.indexOf('a-turn-1')).toBeLessThan(ids.indexOf('a-onset'))

    await user.click(within(hpi).getByRole('button', { name: /Three days ago/ }))
    expect(container.querySelector('[data-answer-id="a-turn-1"]')).toHaveAttribute(
      'data-highlighted',
      'true',
    )
  })

  it('shows read-only suggested tests that highlight their sources', async () => {
    const { user, container } = setup({ kioskInterview: true })
    await loaded()

    const tests = screen.getByTestId('suggested-tests')
    expect(within(tests).getByText(SUGGESTED_TESTS_COPY.title)).toBeInTheDocument()
    expect(within(tests).getByText(/not orders, not a diagnosis/)).toBeInTheDocument()
    expect(within(tests).getByText('Complete blood count (CBC)')).toBeInTheDocument()
    expect(within(tests).getByText('Patient mentioned “Three days ago” pain.')).toBeInTheDocument()
    expect(within(tests).getByText(SUGGESTED_TESTS_COPY.dropped(2))).toBeInTheDocument()

    await user.click(within(tests).getByRole('button', { name: /Complete blood count/ }))
    expect(container.querySelector('[data-answer-id="a-turn-1"]')).toHaveAttribute(
      'data-highlighted',
      'true',
    )

    // Editing never offers to change the suggestions.
    await user.click(screen.getByRole('button', { name: 'Edit report' }))
    const editingTests = screen.getByTestId('suggested-tests')
    expect(within(editingTests).queryByRole('textbox')).not.toBeInTheDocument()
  })

  it('keeps the follow-up history and suggestions when an edit is saved', async () => {
    const { server, user } = setup({ kioskInterview: true })
    await loaded()
    await user.click(screen.getByRole('button', { name: 'Edit report' }))
    const hpi = screen.getByRole('region', { name: HPI })
    const text = within(hpi).getAllByLabelText('Statement text')[0]
    await user.clear(text)
    await user.type(text, 'Three days ago, evenings')
    await user.click(screen.getByRole('button', { name: 'Save as new version' }))
    expect(await screen.findByText('Your changes were saved as a new version.')).toBeInTheDocument()

    const body = server.callsTo('/reports/rep-1/versions')[0].body as { content: DraftContent }
    expect(body.content.fields.history_of_present_illness?.[0]).toMatchObject({
      text: 'Three days ago, evenings',
      origin: 'clinician',
      source_answer_ids: ['a-turn-1'],
    })
    expect(body.content.suggested_tests?.map((t) => t.code)).toEqual(['cbc'])
  })

  it('renders older reports without the new keys unchanged', async () => {
    setup()
    await loaded()
    expect(screen.queryByRole('region', { name: HPI })).not.toBeInTheDocument()
    expect(screen.queryByTestId('suggested-tests')).not.toBeInTheDocument()
    expect(screen.queryByText('Kiosk follow-up')).not.toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Chief concern' })).toBeInTheDocument()
  })

  function renderWith(edit: (content: DraftContent) => void) {
    const server = createFakeReviewServer({ kioskInterview: true })
    edit(server.state.payload.report!.current_version.content)
    render(
      <AuthContext.Provider value={clinicianAuth()}>
        <MemoryRouter initialEntries={['/review/enc-1']}>
          <Routes>
            <Route path="review/:encounterId" element={<ReviewPage />} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>,
    )
    return server
  }

  it('says so when every AI suggestion was removed', async () => {
    renderWith((content) => {
      content.suggested_tests = []
      content.suggestions_dropped = 1
    })
    await loaded()
    const tests = screen.getByTestId('suggested-tests')
    expect(within(tests).getByText(SUGGESTED_TESTS_COPY.none)).toBeInTheDocument()
    expect(within(tests).getByText(SUGGESTED_TESTS_COPY.dropped(1))).toBeInTheDocument()
  })

  it('hides the suggestions panel when the AI offered nothing', async () => {
    renderWith((content) => {
      content.suggested_tests = []
      content.suggestions_dropped = 0
    })
    await loaded()
    expect(screen.queryByTestId('suggested-tests')).not.toBeInTheDocument()
  })

  it('never shows AI suggestions on a Basic Draft', async () => {
    renderWith((content) => {
      content.draft_kind = 'basic'
      content.label = 'AI summary unavailable — answers shown as given'
    })
    await loaded()
    expect(screen.queryByTestId('suggested-tests')).not.toBeInTheDocument()
    expect(screen.getByRole('region', { name: HPI })).toBeInTheDocument()
  })

  it('shows no follow-up history editor for a visit without follow-ups', async () => {
    const user = userEvent.setup()
    renderWith((content) => {
      content.fields.history_of_present_illness = []
    })
    await loaded()
    await user.click(screen.getByRole('button', { name: 'Edit report' }))
    expect(screen.queryByRole('region', { name: HPI })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Add statement to History of present/ })).not.toBeInTheDocument()
  })

  it('refuses to save an emptied follow-up statement', async () => {
    const { server, user } = setup({ kioskInterview: true })
    await loaded()
    await user.click(screen.getByRole('button', { name: 'Edit report' }))
    const hpi = screen.getByRole('region', { name: HPI })
    await user.clear(within(hpi).getAllByLabelText('Statement text')[0])
    await user.click(screen.getByRole('button', { name: 'Save as new version' }))
    expect(
      await screen.findByText('A statement cannot be empty. Use “Mark incorrect” instead of deleting its text.'),
    ).toBeInTheDocument()
    expect(server.callsTo('/reports/rep-1/versions')).toHaveLength(0)
  })
})

describe('withFollowUpQuestions', () => {
  const questions = [
    { id: 'q_urgent', type: 'multi_choice', text: { en: 'Urgent?' } },
    { id: 'q_concern', type: 'long_text', text: { en: 'Problem?' }, field: 'chief_concern' },
    { id: 'q_onset', type: 'duration', text: { en: 'How long?' } },
  ] as Question[]
  const answer = (question_id: string): ReviewAnswer => ({
    answer_id: `a-${question_id}`,
    question_id,
    question_text: { en: `Q ${question_id}` },
    answer_state: 'answered',
    value: { text: 'x' },
    language: 'en',
    channel: 'kiosk',
    entered_by_staff_name: null,
    created_at: '2026-11-18T04:00:00Z',
    superseded: false,
    voided: false,
    void_reason: null,
    correction_reason: null,
  })

  it('returns the questionnaire unchanged without follow-ups', () => {
    expect(withFollowUpQuestions(questions, [answer('q_concern')])).toBe(questions)
  })

  it('adds one question per follow-up after the main complaint', () => {
    const out = withFollowUpQuestions(questions, [
      answer('turn:1'),
      { ...answer('turn:1'), answer_id: 'a-again' },
      answer('turn:2'),
    ])
    expect(out.map((q) => q.id)).toEqual(['q_urgent', 'q_concern', 'turn:1', 'turn:2', 'q_onset'])
    expect(out[2]).toMatchObject({ type: 'long_text', text: { en: 'Q turn:1' } })
  })
})
