import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createFakeTts } from '../interview/testing/fakeTts'
import { TtsContext } from '../interview/tts'
import { KioskPage } from './KioskPage'
import {
  ANSWERED_UP_TO_OTHER,
  createFakeIntakeServer,
  type FakeServerOptions,
} from './testing/fakeIntakeServer'

function renderKiosk() {
  return render(
    <MemoryRouter initialEntries={['/kiosk']}>
      <KioskPage />
    </MemoryRouter>,
  )
}

function makeUser() {
  return userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
}

async function startSession(user: ReturnType<typeof makeUser>, code = 'abc123', year = '1980') {
  await user.type(screen.getByLabelText(/Intake code/), code)
  await user.type(screen.getByLabelText(/Year of birth/), year)
  await user.click(screen.getByRole('button', { name: /^Start/ }))
}

async function advance(ms: number) {
  await act(async () => {
    vi.advanceTimersByTime(ms)
  })
}

const NEAR_END: FakeServerOptions = { consent: 'accepted', answers: ANSWERED_UP_TO_OTHER }

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
})

afterEach(() => {
  vi.useRealTimers()
})

describe('KioskPage — demo visit', () => {
  it('starts a synthetic visit without a reception slip in demo mode', async () => {
    const server = createFakeIntakeServer()
    const user = makeUser()
    renderKiosk()

    await user.click(await screen.findByRole('button', { name: /Try a demo visit/ }))
    expect(await screen.findByText('Hello, Asha. Token GEN-007.')).toBeInTheDocument()
    expect(server.callsTo('/demo/kiosk-visit')).toHaveLength(1)
    expect(server.callsTo('/intake/start')[0].body).toEqual({
      code: 'DEMO01',
      birth_year: 1985,
      channel: 'kiosk',
    })
  })
})

describe('KioskPage — start', () => {
  it('starts a kiosk session with the code in capitals and shows the name only afterwards', async () => {
    const server = createFakeIntakeServer()
    const user = makeUser()
    renderKiosk()

    expect(screen.queryByText(/Asha/)).not.toBeInTheDocument()
    await startSession(user)

    expect(await screen.findByText('Hello, Asha. Token GEN-007.')).toBeInTheDocument()
    expect(server.callsTo('/intake/start')[0].body).toEqual({
      code: 'ABC123',
      birth_year: 1980,
      channel: 'kiosk',
    })
  })

  it('validates the code format before calling the server', async () => {
    const server = createFakeIntakeServer()
    const user = makeUser()
    renderKiosk()
    await startSession(user, 'ab1', '1980')
    expect(screen.getByRole('alert')).toHaveTextContent('Please enter the 6-character code')
    expect(server.callsTo('/intake/start')).toHaveLength(0)
  })

  it.each([
    [400, 'invalid_code', 'This code is not valid. Please ask staff for help.'],
    [403, 'staff_assist_required', 'Please ask a staff member to help you with this form.'],
    [409, 'code_in_use', 'This code is already in use. Please ask staff for a new code.'],
  ])('shows a clear bilingual message for %s %s', async (status, code, message) => {
    createFakeIntakeServer({ startError: { status, code, message: 'server text' } })
    const user = makeUser()
    renderKiosk()
    await startSession(user)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(message)
    expect(alert.querySelector('[lang="hi"]')?.textContent).toBeTruthy()
    expect(screen.queryByText(/Asha/)).not.toBeInTheDocument()
  })

  it('tells the patient where to go when they ask for help before starting', async () => {
    createFakeIntakeServer()
    const user = makeUser()
    renderKiosk()
    await user.click(screen.getByRole('button', { name: /Ask staff for help/ }))
    expect(screen.getByText(/Please go to the registration desk/)).toBeInTheDocument()
  })
})

describe('KioskPage — finishing', () => {
  it('submits, thanks the patient, and returns to the start screen after 15 seconds without using browser storage', async () => {
    const setItem = vi.spyOn(Storage.prototype, 'setItem')
    const server = createFakeIntakeServer(NEAR_END)
    const user = makeUser()
    renderKiosk()
    await startSession(user)

    await screen.findByRole('heading', {
      name: 'Is there anything else you want the doctor to know?',
    })
    await user.click(screen.getByRole('button', { name: 'Not applicable' }))
    await user.click(screen.getByRole('button', { name: /Next/ }))

    await screen.findByRole('heading', { name: 'Please check these answers' })
    await user.click(screen.getByRole('checkbox', { name: 'This answer is correct' }))
    await user.click(screen.getByRole('button', { name: 'Submit my answers' }))

    expect(
      await screen.findByText(
        'Thank you. The doctor will review your information. Please also tell the doctor about any medicines or allergies.',
      ),
    ).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/you are (fine|safe)|no problem/i)
    expect(server.callsTo('/intake/submit')).toHaveLength(1)

    await advance(14_000)
    expect(screen.getByText(/Thank you\. The doctor/)).toBeInTheDocument()
    await advance(1_500)

    expect(await screen.findByRole('heading', { name: /Start your form/ })).toBeInTheDocument()
    // Fresh, empty form for the next patient.
    expect(screen.getByLabelText(/Intake code/)).toHaveValue('')
    expect(screen.queryByText(/Asha/)).not.toBeInTheDocument()
    expect(setItem).not.toHaveBeenCalled()
    expect(window.localStorage.length).toBe(0)
    expect(window.sessionStorage.length).toBe(0)
  })

  it('shows the declined message and resets after 15 seconds', async () => {
    createFakeIntakeServer()
    const user = makeUser()
    renderKiosk()
    await startSession(user)
    await user.click(await screen.findByRole('button', { name: 'English' }))
    await user.click(await screen.findByRole('button', { name: 'No, I do not agree' }))

    expect(
      await screen.findByText('You will be seen by the doctor in the usual way.'),
    ).toBeInTheDocument()
    await advance(15_500)
    expect(await screen.findByRole('heading', { name: /Start your form/ })).toBeInTheDocument()
  })

  it('warns 20 seconds before the inactivity timeout, then ends the session and resets', async () => {
    const server = createFakeIntakeServer({ ...NEAR_END, kioskTimeoutSeconds: 60 })
    const user = makeUser()
    renderKiosk()
    await startSession(user)
    await screen.findByRole('heading', {
      name: 'Is there anything else you want the doctor to know?',
    })
    expect(screen.queryByText(/Are you still there/)).not.toBeInTheDocument()

    await advance(41_000)
    expect(screen.getByRole('alert')).toHaveTextContent(/Are you still there\? This form will close in \d+ seconds\./)

    // "I am still here" restarts the timer.
    await user.click(screen.getByRole('button', { name: 'I am still here' }))
    expect(screen.queryByText(/Are you still there/)).not.toBeInTheDocument()

    await advance(41_000)
    expect(screen.getByRole('alert')).toHaveTextContent(/Are you still there/)
    await advance(20_000)

    await waitFor(() => expect(server.callsTo('/intake/end')).toHaveLength(1))
    expect(server.callsTo('/intake/end')[0].token).toBe('tok-secret-1')
    expect(await screen.findByRole('heading', { name: /Start your form/ })).toBeInTheDocument()
    expect(screen.queryByText(/Asha/)).not.toBeInTheDocument()
  })

  it('returns to the start screen with a message when the session has expired', async () => {
    const server = createFakeIntakeServer(NEAR_END)
    const user = makeUser()
    renderKiosk()
    await startSession(user)
    await screen.findByRole('heading', {
      name: 'Is there anything else you want the doctor to know?',
    })
    server.state.expired = true
    await user.click(screen.getByRole('button', { name: 'Not applicable' }))
    await user.click(screen.getByRole('button', { name: /Next/ }))
    expect(
      await screen.findByText(/This form has timed out\. Please ask staff for a new code\./),
    ).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /Start your form/ })).toBeInTheDocument()
  })

  it('runs the AI follow-ups with spoken questions, then the fixed questions, and resets on idle with speech cancelled', async () => {
    const tts = createFakeTts()
    const server = createFakeIntakeServer({
      consent: 'accepted',
      answers: { q_urgent: ANSWERED_UP_TO_OTHER.q_urgent },
      interview: { enabled: true },
      followups: [{ question: 'Where exactly is the pain?', choices: ['Upper belly', 'Lower belly'] }],
      kioskTimeoutSeconds: 60,
    })
    const user = makeUser()
    render(
      <TtsContext.Provider value={tts}>
        <MemoryRouter initialEntries={['/kiosk']}>
          <KioskPage />
        </MemoryRouter>
      </TtsContext.Provider>,
    )
    await startSession(user)
    const complaint = 'What is the main problem that brought you here today? Please use your own words.'
    await screen.findByRole('heading', { name: complaint })
    await user.type(screen.getByRole('textbox', { name: complaint }), 'Stomach pain')
    await user.click(screen.getByRole('button', { name: /Next/ }))

    await screen.findByRole('heading', { name: 'Where exactly is the pain?' })
    expect(tts.spoken.at(-1)).toEqual({ text: 'Where exactly is the pain? Options: Upper belly, Lower belly.', lang: 'en-IN' })
    await user.click(screen.getByRole('button', { name: 'Upper belly' }))
    await screen.findByRole('heading', { name: 'How long have you had this problem?' })
    expect(server.state.turns[0].answers).toHaveLength(1)

    const cancels = tts.cancels
    await advance(61_000)
    await waitFor(() => expect(server.callsTo('/intake/end')).toHaveLength(1))
    expect(await screen.findByRole('heading', { name: /Start your form/ })).toBeInTheDocument()
    expect(tts.cancels).toBeGreaterThan(cancels)
    expect(screen.queryByText(/Upper belly|Stomach pain|Asha/)).not.toBeInTheDocument()
  })

  it('uses large text on the kiosk', async () => {
    createFakeIntakeServer(NEAR_END)
    const user = makeUser()
    const { container } = renderKiosk()
    expect(container.querySelector('.text-2xl')).not.toBeNull()
    await startSession(user)
    await screen.findByRole('heading', {
      name: 'Is there anything else you want the doctor to know?',
    })
    expect(container.querySelector('.text-2xl')).not.toBeNull()
  })
})
