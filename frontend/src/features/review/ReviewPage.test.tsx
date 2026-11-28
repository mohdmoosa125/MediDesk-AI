import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AuthContext, type AuthValue } from '../auth/auth'
import { ReviewPage } from './ReviewPage'
import { APPROVAL_COPY } from './labels'
import {
  bothMethodsClinicianAuth,
  clinicianAuth,
  keyClinicianAuth,
  mfaClinicianAuth,
} from './testing/authStub'
import {
  ASSERTION_JSON,
  installFakeWebAuthn,
  uninstallFakeWebAuthn,
} from '../auth/testing/fakeWebAuthn'
import {
  createFakeReviewServer,
  FAKE_SHA256,
  type FakeReviewOptions,
} from './testing/fakeReviewServer'
import type { DraftContent } from './types'

function setup(options: FakeReviewOptions = {}, auth: AuthValue = clinicianAuth()) {
  const server = createFakeReviewServer(options)
  const user = userEvent.setup()
  const view = render(
    <AuthContext.Provider value={auth}>
      <MemoryRouter initialEntries={['/review/enc-1']}>
        <Routes>
          <Route path="review/:encounterId" element={<ReviewPage />} />
        </Routes>
      </MemoryRouter>
    </AuthContext.Provider>,
  )
  return { server, user, auth, ...view }
}

const loaded = () => screen.findByRole('heading', { name: 'Review — token GEN-007' })

describe('ReviewPage — reading the draft', () => {
  it('shows original answers and the draft with origin labels, and never looks approved', async () => {
    const { container } = setup()
    await loaded()

    // Left column: Original Answers.
    const answers = screen.getByRole('region', { name: /Original answers/ })
    expect(within(answers).getByText('Paracetamol, Metformin')).toBeInTheDocument()
    expect(within(answers).getByText('Entered by staff: Registration One')).toBeInTheDocument()
    expect(within(answers).getByText('Correction reason: Patient clarified which knee')).toBeInTheDocument()
    expect(within(answers).getByText('Superseded')).toBeInTheDocument()
    expect(within(answers).getByText('Knee pain')).toHaveClass('line-through')
    expect(within(answers).getByText('Void reason: Entered for the wrong patient')).toBeInTheDocument()
    expect(within(answers).getByText('Wrong patient text')).toHaveClass('line-through')
    expect(within(answers).getAllByText('Don’t know').length).toBeGreaterThan(0)

    // Right column: report with distinct origin labels in words.
    expect(screen.getByText('Draft — not approved')).toBeInTheDocument()
    expect(screen.getByText('AI-generated draft — requires clinician review')).toBeInTheDocument()
    const meds = screen.getByRole('region', { name: 'Medicines' })
    expect(within(meds).getAllByText('AI-generated')).toHaveLength(2)
    const concern = screen.getByRole('region', { name: 'Chief concern' })
    expect(within(concern).getByText('Patient-reported')).toBeInTheDocument()
    expect(within(concern).getByText('Patient’s words: “Pain in left knee”')).toBeInTheDocument()

    // Safety alerts panel.
    expect(screen.getByText(/Chest pain now \(placeholder\)/)).toBeInTheDocument()

    // No PDF before approval.
    expect(screen.queryByRole('link', { name: /PDF/ })).not.toBeInTheDocument()
    expect(container.querySelector('a[href*="/pdf"]')).toBeNull()
  })

  it('lists missing answers, contradictions and uncertain items prominently', async () => {
    setup()
    await loaded()
    const attention = screen.getByRole('heading', { name: /Check before approving/ }).closest('section')!
    expect(within(attention).getByText('Missing or not answered')).toBeInTheDocument()
    expect(within(attention).getByText(/How long have you had this problem\?/)).toHaveTextContent('Don’t know')
    expect(within(attention).getByText('Possible contradictions')).toBeInTheDocument()
    expect(within(attention).getByText('Duration is unclear')).toBeInTheDocument()
  })

  it('highlights the source answers of a clicked statement', async () => {
    const { user, container } = setup()
    await loaded()
    const statement = screen.getByRole('button', { name: /Paracetamol/ })
    await user.click(statement)

    expect(statement).toHaveAttribute('aria-pressed', 'true')
    const source = container.querySelector('[data-answer-id="a-meds"]') as HTMLElement
    expect(source).toHaveAttribute('data-highlighted', 'true')
    expect(within(source).getByText('Source')).toBeInTheDocument()
    expect(container.querySelector('[data-answer-id="a-urgent"]')).not.toHaveAttribute('data-highlighted')

    // Contradictions highlight their questions too.
    await user.click(screen.getByRole('button', { name: /tablet is mentioned elsewhere/ }))
    expect(container.querySelector('[data-answer-id="a-meds-any"]')).toHaveAttribute('data-highlighted', 'true')

    await user.click(screen.getByRole('button', { name: /tablet is mentioned elsewhere/ }))
    expect(container.querySelector('[data-highlighted]')).toBeNull()
  })
})

describe('ReviewPage — editing', () => {
  it('saves edits as a new version based on the current one', async () => {
    const { server, user } = setup()
    await loaded()
    await user.click(screen.getByRole('button', { name: 'Edit report' }))

    const concern = screen.getByRole('region', { name: 'Chief concern' })
    const text = within(concern).getByLabelText('Statement text')
    await user.clear(text)
    await user.type(text, 'Pain in left knee for some days')
    expect(within(concern).getByText('Clinician')).toBeInTheDocument()

    const meds = screen.getByRole('region', { name: 'Medicines' })
    await user.click(within(meds).getAllByRole('checkbox', { name: 'Mark incorrect' })[1])
    await user.click(within(meds).getByRole('button', { name: /Add statement to Medicines/ }))
    const medTexts = within(meds).getAllByLabelText('Statement text')
    await user.type(medTexts[2], 'Amlodipine (told in room)')

    await user.type(screen.getByLabelText(/Clinician assessment/), 'Examined knee.')
    // Decisions are blocked while editing.
    expect(screen.getByRole('button', { name: 'Approve this version…' })).toBeDisabled()

    await user.click(screen.getByRole('button', { name: 'Save as new version' }))

    expect(await screen.findByText('Your changes were saved as a new version.')).toBeInTheDocument()
    const call = server.callsTo('/reports/rep-1/versions')[0]
    const body = call.body as { base_version_id: string; content: DraftContent }
    expect(body.base_version_id).toBe('v2')
    expect(body.content.fields.chief_concern).toMatchObject({
      text: 'Pain in left knee for some days',
      origin: 'clinician',
      source_answer_ids: ['a-concern'],
    })
    expect(body.content.fields.medications[1]).toMatchObject({ text: 'Metformin', marked_incorrect: true, origin: 'ai' })
    expect(body.content.fields.medications[2]).toMatchObject({
      text: 'Amlodipine (told in room)',
      origin: 'clinician',
      source_answer_ids: [],
    })
    expect(body.content.clinician_assessment).toBe('Examined knee.')
    expect(await screen.findByText(/— version 3/)).toBeInTheDocument()
  })

  it('reloads and explains when the version is stale (409)', async () => {
    const { server, user } = setup({ staleOnSave: true })
    await loaded()
    await user.click(screen.getByRole('button', { name: 'Edit report' }))
    await user.type(screen.getByLabelText(/Clinician note/), 'x')
    await user.click(screen.getByRole('button', { name: 'Save as new version' }))

    expect(await screen.findByText(/A newer version of this report was saved elsewhere/)).toBeInTheDocument()
    expect(server.callsTo('/encounters/enc-1/review', 'GET')).toHaveLength(2)
    expect(await screen.findByText(/— version 3/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save as new version' })).not.toBeInTheDocument()
  })
})

/** Opens the approve dialog and ticks the required confirmations. */
async function openApproveDialog(user: ReturnType<typeof userEvent.setup>, { alerts = true } = {}) {
  await user.click(screen.getByRole('button', { name: 'Approve this version…' }))
  const dialog = await screen.findByRole('dialog', { name: 'Approve version 2' })
  await user.click(within(dialog).getByRole('checkbox', { name: APPROVAL_COPY.identity }))
  await user.click(within(dialog).getByRole('checkbox', { name: APPROVAL_COPY.checked }))
  if (alerts) await user.click(within(dialog).getByRole('checkbox', { name: APPROVAL_COPY.alerts }))
  return dialog
}

describe('ReviewPage — decisions', () => {
  it('reloads with the latest version when answers changed before approval (409 answers_changed)', async () => {
    const { server, user } = setup({ answersChangedOnApprove: true })
    await loaded()
    const dialog = await openApproveDialog(user)
    await user.click(within(dialog).getByRole('button', { name: 'Approve version 2' }))

    expect(await screen.findByText(/answers changed after this version was made/)).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(server.callsTo('/encounters/enc-1/review', 'GET')).toHaveLength(2)
    expect(await screen.findByText(/— version 3/)).toBeInTheDocument()
    expect(screen.getByText('Draft — not approved')).toBeInTheDocument()
  })

  it('approval needs identity, a medicines/allergies check and the alerts acknowledgement', async () => {
    const { server, user } = setup()
    await loaded()
    await user.click(screen.getByRole('button', { name: 'Approve this version…' }))
    const dialog = await screen.findByRole('dialog', { name: 'Approve version 2' })

    // Medicines and allergies of this version are shown at the moment of approving.
    const meds = within(dialog).getByRole('region', { name: 'Medicines and allergies in this version' })
    expect(within(meds).getByText('Paracetamol')).toBeInTheDocument()
    expect(within(meds).getByText('Metformin')).toBeInTheDocument()
    expect(within(meds).getByText('Patient answered: No')).toBeInTheDocument()
    // The open alerts are summarised.
    const alerts = within(dialog).getByRole('region', { name: 'Open safety alerts' })
    expect(within(alerts).getByText('1 open safety alert for this visit')).toBeInTheDocument()
    expect(within(alerts).getByText(/Chest pain now \(placeholder\)/)).toBeInTheDocument()
    // No code field without two-step sign-in.
    expect(within(dialog).queryByLabelText(/6-digit code/)).not.toBeInTheDocument()

    const confirm = within(dialog).getByRole('button', { name: 'Approve version 2' })
    expect(confirm).toBeDisabled()
    await user.click(within(dialog).getByRole('checkbox', { name: APPROVAL_COPY.identity }))
    expect(confirm).toBeDisabled()
    await user.click(within(dialog).getByRole('checkbox', { name: APPROVAL_COPY.checked }))
    expect(confirm).toBeDisabled()
    await user.click(within(dialog).getByRole('checkbox', { name: APPROVAL_COPY.alerts }))
    expect(confirm).toBeEnabled()
    await user.click(confirm)

    expect(await screen.findByText(/Approved by Dr\. Mehta at/)).toBeInTheDocument()
    expect(server.callsTo('/reports/rep-1/approve')[0].body).toEqual({
      version_id: 'v2',
      identity_confirmed: true,
      content_checked: true,
      alerts_acknowledged: true,
      mfa_code: null,
    })
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.queryByText('Draft — not approved')).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open PDF' })).toHaveAttribute('href', '/api/v1/reports/rep-1/pdf')
    expect(screen.getByRole('link', { name: 'Download PDF' })).toHaveAttribute(
      'href',
      '/api/v1/reports/rep-1/pdf?download=1',
    )
    expect(screen.queryByRole('button', { name: 'Edit report' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve this version…' })).not.toBeInTheDocument()

    // Fingerprint (first 16 hex of content_sha256) and the approval history.
    expect(screen.getByTestId('approval-fingerprint')).toHaveTextContent(FAKE_SHA256.slice(0, 16))
    const history = screen.getByRole('region', { name: 'Approval history' })
    expect(within(history).getByText('Approved')).toBeInTheDocument()
    expect(within(history).getByText(/version 2/)).toBeInTheDocument()
    expect(within(history).getByText('Alerts acknowledged')).toBeInTheDocument()
    expect(within(history).queryByText('MFA-verified')).not.toBeInTheDocument()
    expect(within(history).getByText(FAKE_SHA256.slice(0, 16))).toBeInTheDocument()
    // Never presented as a digital signature.
    expect(document.body.textContent).not.toMatch(/digitally signed/i)
  })

  it('asks again when the server reports alerts that were not acknowledged (422)', async () => {
    const { server, user } = setup({ alertAppearsOnApprove: true })
    await loaded()
    await user.click(screen.getByRole('button', { name: 'Approve this version…' }))
    const dialog = await screen.findByRole('dialog', { name: 'Approve version 2' })
    expect(within(dialog).queryByRole('checkbox', { name: APPROVAL_COPY.alerts })).not.toBeInTheDocument()
    await user.click(within(dialog).getByRole('checkbox', { name: APPROVAL_COPY.identity }))
    await user.click(within(dialog).getByRole('checkbox', { name: APPROVAL_COPY.checked }))
    await user.click(within(dialog).getByRole('button', { name: 'Approve version 2' }))

    expect(await within(dialog).findByText(APPROVAL_COPY.alertsNotAcknowledged)).toBeInTheDocument()
    // The page reloaded the alerts: the new one and its checkbox are now in the dialog.
    const ack = await within(dialog).findByRole('checkbox', { name: APPROVAL_COPY.alerts })
    expect(within(dialog).getByText(/Severe breathlessness \(placeholder\)/)).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: 'Approve version 2' })).toBeDisabled()
    await user.click(ack)
    await user.click(within(dialog).getByRole('button', { name: 'Approve version 2' }))

    expect(await screen.findByText(/Approved by Dr\. Mehta at/)).toBeInTheDocument()
    const calls = server.callsTo('/reports/rep-1/approve')
    expect(calls).toHaveLength(2)
    expect(calls[0].body).toMatchObject({ alerts_acknowledged: false })
    expect(calls[1].body).toMatchObject({ alerts_acknowledged: true })
  })

  it('confirmations start unticked every time the dialog opens', async () => {
    const { user } = setup()
    await loaded()
    const dialog = await openApproveDialog(user)
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Approve this version…' }))
    const again = await screen.findByRole('dialog', { name: 'Approve version 2' })
    expect(within(again).getByRole('checkbox', { name: APPROVAL_COPY.identity })).not.toBeChecked()
    expect(within(again).getByRole('button', { name: 'Approve version 2' })).toBeDisabled()
  })

  it('asks for the password when re-authentication is required, then retries the approval', async () => {
    const { server, user, auth } = setup({ reauthRequired: true })
    await loaded()
    const dialog = await openApproveDialog(user)
    await user.click(within(dialog).getByRole('button', { name: 'Approve version 2' }))

    await screen.findByRole('dialog', { name: 'Confirm your password to approve' })
    const password = within(dialog).getByLabelText('Password')
    expect(password).toHaveFocus()
    await user.type(password, 'wrong')
    await user.click(within(dialog).getByRole('button', { name: 'Confirm and approve' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Wrong password.')

    await user.type(within(dialog).getByLabelText('Password'), 'correct horse')
    await user.click(within(dialog).getByRole('button', { name: 'Confirm and approve' }))

    expect(await screen.findByText(/Approved by Dr\. Mehta at/)).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(server.callsTo('/reports/rep-1/approve')).toHaveLength(2)
    expect(server.callsTo('/auth/reauthenticate')).toHaveLength(2)
    expect(server.callsTo('/auth/reauthenticate')[1].body).toEqual({ password: 'correct horse' })
    expect(auth.setMe).toHaveBeenCalled()
  })

  it('needs a reason to reject', async () => {
    const { server, user } = setup()
    await loaded()
    await user.click(screen.getByRole('button', { name: 'Reject draft…' }))
    const confirm = screen.getByRole('button', { name: 'Reject draft' })
    expect(confirm).toBeDisabled()
    await user.type(screen.getByLabelText('Reason for rejecting this draft'), 'Wrong patient answers')
    expect(confirm).toBeEnabled()
    await user.click(confirm)

    expect(await screen.findByText(/Draft rejected/)).toBeInTheDocument()
    expect(server.callsTo('/reports/rep-1/reject')[0].body).toEqual({ reason: 'Wrong patient answers' })
    expect(await screen.findByText('Rejected — not approved')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /PDF/ })).not.toBeInTheDocument()
    const history = screen.getByRole('region', { name: 'Approval history' })
    expect(within(history).getByText('Rejected')).toBeInTheDocument()
    expect(within(history).getByText('Reason: “Wrong patient answers”')).toBeInTheDocument()
  })

  it('needs a reason to request staff follow-up', async () => {
    const { server, user } = setup()
    await loaded()
    await user.click(screen.getByRole('button', { name: 'Request staff follow-up…' }))
    const confirm = screen.getByRole('button', { name: 'Request follow-up' })
    expect(confirm).toBeDisabled()
    await user.type(screen.getByLabelText('What should staff follow up?'), 'Ask about medicine doses')
    await user.click(confirm)
    expect(await screen.findByText('Staff follow-up requested. The report stays a draft.')).toBeInTheDocument()
    expect(server.callsTo('/reports/rep-1/follow-up')[0].body).toEqual({
      reason: 'Ask about medicine doses',
    })
  })

  it('reports a failed AI retry without changing the draft', async () => {
    const { server, user } = setup()
    await loaded()
    await user.click(screen.getByRole('button', { name: 'Retry AI draft' }))
    expect(await screen.findByText(/The AI draft could not be created \(invalid_output\)/)).toBeInTheDocument()
    await waitFor(() => expect(server.callsTo('/encounters/enc-1/drafts/retry')).toHaveLength(1))
  })
})

describe('ReviewPage — approval with two-step sign-in', () => {
  it('shows a code field and sends the code with the approval', async () => {
    const { server, user } = setup({ mfaStepUp: true }, mfaClinicianAuth())
    await loaded()
    const dialog = await openApproveDialog(user)
    await user.type(within(dialog).getByLabelText('6-digit code from your authenticator app'), '12a3456')
    await user.click(within(dialog).getByRole('button', { name: 'Approve version 2' }))

    expect(await screen.findByText(/Approved by Dr\. Mehta at/)).toBeInTheDocument()
    expect(server.callsTo('/reports/rep-1/approve')[0].body).toMatchObject({ mfa_code: '123456' })
    const history = screen.getByRole('region', { name: 'Approval history' })
    expect(within(history).getByText('MFA-verified')).toBeInTheDocument()
  })

  it('asks for the code on 403 mfa_step_up_required and retries', async () => {
    const { server, user } = setup({ mfaStepUp: true }, mfaClinicianAuth())
    await loaded()
    const dialog = await openApproveDialog(user)
    await user.click(within(dialog).getByRole('button', { name: 'Approve version 2' }))

    await screen.findByRole('dialog', { name: 'Enter your code to approve' })
    expect(within(dialog).getByText(new RegExp(APPROVAL_COPY.stepUp))).toBeInTheDocument()
    const code = within(dialog).getByLabelText('6-digit code from your authenticator app')
    expect(code).toHaveFocus()
    expect(code).toHaveAttribute('autocomplete', 'one-time-code')
    expect(code).toHaveAttribute('inputmode', 'numeric')

    // A wrong code is explained plainly and can be retried.
    await user.type(code, '000000')
    await user.click(within(dialog).getByRole('button', { name: 'Verify and approve' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent(/That code did not work/)

    await user.type(within(dialog).getByLabelText('6-digit code from your authenticator app'), '123456')
    await user.click(within(dialog).getByRole('button', { name: 'Verify and approve' }))

    expect(await screen.findByText(/Approved by Dr\. Mehta at/)).toBeInTheDocument()
    const calls = server.callsTo('/reports/rep-1/approve')
    expect(calls.map((c) => (c.body as { mfa_code: string | null }).mfa_code)).toEqual([
      null,
      '000000',
      '123456',
    ])
  })

  it('re-authentication asks for the password and a code, then retries without reusing the code', async () => {
    const { server, user } = setup({ reauthRequired: true, mfaStepUp: true, mfaReauth: true }, mfaClinicianAuth())
    await loaded()
    const dialog = await openApproveDialog(user)
    await user.click(within(dialog).getByRole('button', { name: 'Approve version 2' }))

    await screen.findByRole('dialog', { name: 'Confirm your password to approve' })
    await user.type(within(dialog).getByLabelText('Password'), 'correct horse')
    await user.type(within(dialog).getByLabelText('6-digit code from your authenticator app'), '654321')
    await user.click(within(dialog).getByRole('button', { name: 'Confirm and approve' }))

    expect(await screen.findByText(/Approved by Dr\. Mehta at/)).toBeInTheDocument()
    expect(server.callsTo('/auth/reauthenticate')[0].body).toEqual({
      password: 'correct horse',
      code: '654321',
    })
    expect(server.callsTo('/reports/rep-1/approve')[1].body).toMatchObject({ mfa_code: null })
  })
})

describe('ReviewPage — approval with a security key or passkey', () => {
  afterEach(() => uninstallFakeWebAuthn())

  it('key-only approver: no code field; step-up uses the key, then approval is retried', async () => {
    const setItem = vi.spyOn(Storage.prototype, 'setItem')
    const webauthn = installFakeWebAuthn()
    const auth = keyClinicianAuth()
    const { server, user } = setup({ mfaStepUp: true }, auth)
    await loaded()
    const dialog = await openApproveDialog(user)
    expect(within(dialog).queryByLabelText(/6-digit code/)).not.toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: 'Approve version 2' }))

    await screen.findByRole('dialog', { name: 'Use your security key to approve' })
    expect(within(dialog).getByText(new RegExp(APPROVAL_COPY.stepUpKey))).toBeInTheDocument()
    expect(within(dialog).queryByLabelText(/6-digit code/)).not.toBeInTheDocument()
    const keyButton = within(dialog).getByRole('button', { name: 'Use security key' })
    expect(keyButton).toHaveFocus()
    await user.click(keyButton)

    expect(await screen.findByText(/Approved by Dr\. Mehta at/)).toBeInTheDocument()
    expect(webauthn.get).toHaveBeenCalledTimes(1)
    expect(server.callsTo('/auth/webauthn/authenticate/verify')[0].body).toEqual({
      credential: ASSERTION_JSON,
    })
    const calls = server.callsTo('/reports/rep-1/approve')
    expect(calls.map((c) => (c.body as { mfa_code: string | null }).mfa_code)).toEqual([null, null])
    expect(auth.setMe).toHaveBeenCalled()
    expect(setItem).not.toHaveBeenCalled()
  })

  it('a cancelled or refused key is explained and can be tried again', async () => {
    const webauthn = installFakeWebAuthn()
    const { server, user } = setup({ mfaStepUp: true, keyRejections: 1 }, keyClinicianAuth())
    await loaded()
    const dialog = await openApproveDialog(user)
    await user.click(within(dialog).getByRole('button', { name: 'Approve version 2' }))
    await screen.findByRole('dialog', { name: 'Use your security key to approve' })

    webauthn.state.getError = 'NotAllowedError'
    await user.click(within(dialog).getByRole('button', { name: 'Use security key' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent(/^No key was used\. Try again\./)
    expect(server.callsTo('/auth/webauthn/authenticate/verify')).toHaveLength(0)

    await user.click(within(dialog).getByRole('button', { name: 'Use security key' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent(/That key was not accepted/)
    expect(server.callsTo('/reports/rep-1/approve')).toHaveLength(1)

    await user.click(within(dialog).getByRole('button', { name: 'Use security key' }))
    expect(await screen.findByText(/Approved by Dr\. Mehta at/)).toBeInTheDocument()
  })

  it('with both methods the code field and the key are offered side by side', async () => {
    installFakeWebAuthn()
    const { server, user } = setup({ mfaStepUp: true }, bothMethodsClinicianAuth())
    await loaded()
    const dialog = await openApproveDialog(user)
    await user.click(within(dialog).getByRole('button', { name: 'Approve version 2' }))
    await screen.findByRole('dialog', { name: 'Confirm it is you to approve' })
    expect(within(dialog).getByLabelText('6-digit code from your authenticator app')).toHaveFocus()
    await user.click(within(dialog).getByRole('button', { name: 'Use security key' }))
    expect(await screen.findByText(/Approved by Dr\. Mehta at/)).toBeInTheDocument()
    expect(server.callsTo('/reports/rep-1/approve')[1].body).toMatchObject({ mfa_code: null })
  })

  it('re-authentication can be done with the key instead of the password', async () => {
    installFakeWebAuthn()
    const { server, user } = setup({ reauthRequired: true, mfaStepUp: true }, keyClinicianAuth())
    await loaded()
    const dialog = await openApproveDialog(user)
    await user.click(within(dialog).getByRole('button', { name: 'Approve version 2' }))
    await screen.findByRole('dialog', { name: 'Confirm your password to approve' })
    await user.click(within(dialog).getByRole('button', { name: 'Use security key instead' }))

    expect(await screen.findByText(/Approved by Dr\. Mehta at/)).toBeInTheDocument()
    expect(server.callsTo('/auth/reauthenticate')).toHaveLength(0)
    expect(server.callsTo('/reports/rep-1/approve')).toHaveLength(2)
  })

  it('explains that HTTPS is needed when the page is not secure', async () => {
    installFakeWebAuthn({ secure: false })
    const { server, user } = setup({ mfaStepUp: true }, keyClinicianAuth())
    await loaded()
    const dialog = await openApproveDialog(user)
    await user.click(within(dialog).getByRole('button', { name: 'Approve version 2' }))
    await screen.findByRole('dialog', { name: 'Use your security key to approve' })
    await user.click(within(dialog).getByRole('button', { name: 'Use security key' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent(/secure \(HTTPS\) connection/)
    expect(server.callsTo('/auth/webauthn/authenticate/options')).toHaveLength(0)
  })
})

describe('ReviewPage — v2 details', () => {
  it('marks spoken answers with a "Spoken" badge and an explanation', async () => {
    const { container } = setup()
    await loaded()
    const meds = container.querySelector('[data-answer-id="a-meds"]') as HTMLElement
    const badge = within(meds).getByText('Spoken')
    expect(badge.closest('[title]')).toHaveAttribute(
      'title',
      'Answered by voice; the patient confirmed the text',
    )
    // Typed answers carry no badge.
    const concern = container.querySelector('[data-answer-id="a-concern"]') as HTMLElement
    expect(within(concern).queryByText('Spoken')).not.toBeInTheDocument()
  })

  it('shows past decisions with MFA and alert badges and the fingerprint', async () => {
    const server = createFakeReviewServer()
    const payload = server.state.payload
    payload.report!.status = 'approved'
    payload.report!.approved_version_id = 'v2'
    payload.approval_history = [
      {
        decision: 'reject',
        clinician_name: 'Dr. Other',
        at: '2026-11-18T05:00:00Z',
        reason: 'Allergy missing',
        version_no: 1,
        content_sha256: null,
        mfa_verified: false,
        alerts_acknowledged: false,
      },
      {
        decision: 'approve',
        clinician_name: 'Dr. Mehta',
        at: '2026-11-18T06:00:00Z',
        reason: null,
        version_no: 2,
        content_sha256: FAKE_SHA256,
        mfa_verified: true,
        alerts_acknowledged: true,
      },
    ]
    render(
      <AuthContext.Provider value={clinicianAuth()}>
        <MemoryRouter initialEntries={['/review/enc-1']}>
          <Routes>
            <Route path="review/:encounterId" element={<ReviewPage />} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>,
    )
    await loaded()
    const history = screen.getByRole('region', { name: 'Approval history' })
    const items = within(history).getAllByRole('listitem')
    expect(items).toHaveLength(2)
    // Newest first.
    expect(items[0]).toHaveTextContent(/Approved by Dr\. Mehta/)
    expect(within(items[0]).getByText('MFA-verified')).toBeInTheDocument()
    expect(within(items[0]).getByText('Alerts acknowledged')).toBeInTheDocument()
    expect(items[1]).toHaveTextContent(/Rejected by Dr\. Other/)
    expect(items[1]).toHaveTextContent('version 1')
    expect(within(items[1]).getByText('Reason: “Allergy missing”')).toBeInTheDocument()
    expect(within(items[1]).queryByText('MFA-verified')).not.toBeInTheDocument()
    expect(screen.getByTestId('approval-fingerprint')).toHaveTextContent('ab12cd34ef56a7b8')
  })
})

describe('ReviewPage — background AI draft', () => {
  afterEach(() => {
    vi.useRealTimers()
  })

  it('polls every 5 s while the AI job runs and stops when it is done', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    const { server } = setup({
      aiJobSequence: ['queued', 'running', 'done'],
      newerDraftWhenDone: true,
    })
    await loaded()
    expect(screen.getByTestId('ai-job-status')).toHaveTextContent(
      'AI draft is being prepared — you can review the answers and the Basic Draft now',
    )
    // The Basic Draft and answers are usable meanwhile.
    expect(screen.getByRole('button', { name: 'Approve this version…' })).toBeEnabled()
    const gets = () => server.callsTo('/encounters/enc-1/review', 'GET').length
    expect(gets()).toBe(1)

    await act(async () => {
      vi.advanceTimersByTime(5000)
    })
    await waitFor(() => expect(gets()).toBe(2))
    expect(screen.getByTestId('ai-job-status')).toBeInTheDocument()

    await act(async () => {
      vi.advanceTimersByTime(5000)
    })
    await waitFor(() => expect(gets()).toBe(3))
    expect(await screen.findByText(/The AI draft is ready/)).toBeInTheDocument()
    expect(screen.queryByTestId('ai-job-status')).not.toBeInTheDocument()
    // The new AI draft is offered, never swapped in silently.
    expect(screen.getByRole('button', { name: 'Use newer draft' })).toBeInTheDocument()
    expect(screen.getByText(/— version 2/)).toBeInTheDocument()

    await act(async () => {
      vi.advanceTimersByTime(20000)
    })
    expect(gets()).toBe(3)
  })

  it('keeps the clinician’s edits while polling', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    const { server, user } = setup({ aiJobSequence: ['running'] })
    await loaded()
    await user.click(screen.getByRole('button', { name: 'Edit report' }))
    await user.type(screen.getByLabelText(/Clinician note/), 'Typed while AI runs')
    await act(async () => {
      vi.advanceTimersByTime(5000)
    })
    await waitFor(() => expect(server.callsTo('/encounters/enc-1/review', 'GET')).toHaveLength(2))
    expect(screen.getByLabelText(/Clinician note/)).toHaveValue('Typed while AI runs')
    expect(screen.getByRole('button', { name: 'Save as new version' })).toBeInTheDocument()
  })

  it('stops polling when the page is closed', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    const { server, unmount } = setup({ aiJobSequence: ['queued'] })
    await loaded()
    unmount()
    await act(async () => {
      vi.advanceTimersByTime(30000)
    })
    expect(server.callsTo('/encounters/enc-1/review', 'GET')).toHaveLength(1)
  })

  it('a failed job explains itself and keeps the retry button', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    setup({ aiJobSequence: ['running', 'failed'] })
    await loaded()
    await act(async () => {
      vi.advanceTimersByTime(5000)
    })
    expect(await screen.findByText(/The AI draft could not be prepared/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry AI draft' })).toBeInTheDocument()
    expect(screen.queryByTestId('ai-job-status')).not.toBeInTheDocument()
  })
})

describe('ReviewPage — approval dialog keyboard access (WCAG 2.1.2, 2.4.3)', () => {
  it('keeps Tab inside the dialog, closes on Escape and returns focus to the opener', async () => {
    const { user } = setup()
    await loaded()
    const opener = screen.getByRole('button', { name: 'Approve this version…' })
    await user.click(opener)
    const dialog = await screen.findByRole('dialog', { name: 'Approve version 2' })

    for (let i = 0; i < 12; i += 1) {
      await user.tab()
      expect(dialog).toContainElement(document.activeElement as HTMLElement)
    }
    await user.tab({ shift: true })
    expect(dialog).toContainElement(document.activeElement as HTMLElement)

    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(opener).toHaveFocus()
  })
})
