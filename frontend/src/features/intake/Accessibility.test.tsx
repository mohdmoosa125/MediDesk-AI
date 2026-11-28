/**
 * Accessibility regressions for the patient screens (A11Y work package, WCAG 2.2 AA):
 * landmarks and headings, language of parts, errors tied to fields, announced timeouts,
 * keyboard-scrollable notice, non-colour pressed state.
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { IntakeFlow, type FlowVariant } from './IntakeFlow'
import { KioskPage } from './KioskPage'
import { PatientButton, StepHeading, StepHeadingLevel } from './PatientUi'
import { createFakeIntakeServer, type FakeServerOptions } from './testing/fakeIntakeServer'
import { announcedSeconds } from './useInactivity'

function renderFlow(
  options: FakeServerOptions = { consent: 'accepted' },
  variant: FlowVariant = 'kiosk',
) {
  const server = createFakeIntakeServer(options)
  const onExpired = vi.fn()
  const onInactive = vi.fn()
  render(
    <IntakeFlow
      token={server.state.token}
      initialSession={server.view()}
      variant={variant}
      onFinished={vi.fn()}
      onExpired={onExpired}
      onInactive={onInactive}
    />,
  )
  return { server, onExpired, onInactive }
}

const FIRST_QUESTION = 'Do you have any of these right now?'

describe('Patient start screen (kiosk)', () => {
  it('has banner and main landmarks, one h1, a tab title and Hindi marked as Hindi', () => {
    createFakeIntakeServer()
    render(
      <MemoryRouter>
        <KioskPage />
      </MemoryRouter>,
    )
    expect(screen.getByRole('banner')).toBeInTheDocument()
    expect(screen.getByRole('main')).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: /Start your form/ })).toBeInTheDocument()
    expect(document.title).toBe('OPD intake form · MediDesk AI')
    // The bilingual help button: the Hindi half carries lang="hi".
    const help = screen.getByRole('button', { name: /Ask staff for help/ })
    expect(within(help).getByText('स्टाफ़ से मदद माँगें')).toHaveAttribute('lang', 'hi')
  })

  it('links a validation error to the field it is about', async () => {
    createFakeIntakeServer()
    const user = userEvent.setup()
    render(
      <MemoryRouter>
        <KioskPage />
      </MemoryRouter>,
    )
    await user.click(screen.getByRole('button', { name: /^Start/ }))
    const code = screen.getByLabelText(/Intake code/)
    expect(code).toHaveAttribute('aria-invalid', 'true')
    expect(code).toHaveAccessibleDescription(/Please enter the 6-character code/)
    expect(screen.getByLabelText(/Year of birth/)).not.toHaveAttribute('aria-describedby')
  })
})

describe('IntakeFlow structure and language', () => {
  it('gives the whole flow the patient language and labels navigation in it', async () => {
    const user = userEvent.setup()
    renderFlow({ consent: null })
    await user.click(screen.getByRole('button', { name: 'हिन्दी' }))
    await user.click(await screen.findByRole('button', { name: 'मैं सहमत हूँ' }))
    const heading = await screen.findByRole('heading', { level: 1 })
    expect(heading.closest('[lang]')).toHaveAttribute('lang', 'hi')
    expect(
      screen.getByRole('navigation', { name: 'प्रश्नों के बीच आगे-पीछे जाएँ' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('main')).toBeInTheDocument()
    expect(screen.getByRole('banner')).toBeInTheDocument()
  })

  it('makes the privacy notice a named, keyboard-focusable region', async () => {
    const user = userEvent.setup()
    renderFlow({ consent: null })
    await user.click(screen.getByRole('button', { name: 'English' }))
    const region = await screen.findByRole('region', { name: 'Before we start' })
    expect(region).toHaveAttribute('tabindex', '0')
  })

  it('shows a missing-answer error next to the answer and links it to the question', async () => {
    const user = userEvent.setup()
    renderFlow()
    await screen.findByRole('heading', { level: 1, name: FIRST_QUESTION })
    await user.click(screen.getByRole('button', { name: /Next/ }))
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent('Please give an answer')
    const group = screen.getByRole('group', { name: FIRST_QUESTION })
    expect(group).toHaveAccessibleDescription(/Please give an answer/)
    // The error comes before the "other options" buttons it refers to ("buttons below").
    const others = screen.getByRole('group', { name: 'Other options' })
    expect(alert.compareDocumentPosition(others) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('uses h2 step headings inside a staff page', async () => {
    const server = createFakeIntakeServer({ consent: 'accepted' })
    render(
      <StepHeadingLevel value={2}>
        <IntakeFlow
          token={server.state.token}
          initialSession={server.view()}
          variant="staff"
          onFinished={vi.fn()}
          onExpired={vi.fn()}
        />
      </StepHeadingLevel>,
    )
    expect(
      await screen.findByRole('heading', { level: 2, name: FIRST_QUESTION }),
    ).toBeInTheDocument()
    expect(screen.queryByRole('main')).not.toBeInTheDocument()
    expect(screen.getByText(/Staff-assisted — read each question/)).toHaveAttribute('lang', 'en')
  })
})

describe('Patient controls', () => {
  it('shows a tick on a chosen toggle, hidden from screen readers', () => {
    render(
      <>
        <PatientButton tone="quiet" aria-pressed={true}>
          Chat view
        </PatientButton>
        <PatientButton tone="quiet" aria-pressed={false}>
          One question per screen
        </PatientButton>
      </>,
    )
    const on = screen.getByRole('button', { name: 'Chat view', pressed: true })
    expect(on).toHaveTextContent('✓')
    expect(within(on).getByText('✓')).toHaveAttribute('aria-hidden', 'true')
    expect(screen.getByRole('button', { name: 'One question per screen' })).not.toHaveTextContent(
      '✓',
    )
  })

  it('step headings default to h1 and receive focus', () => {
    render(<StepHeading>Before we start</StepHeading>)
    expect(screen.getByRole('heading', { level: 1, name: 'Before we start' })).toHaveFocus()
  })
})

describe('Timeouts are announced without talking every second (WCAG 2.2.1, 4.1.3)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  const advance = (ms: number) =>
    act(async () => {
      vi.advanceTimersByTime(ms)
    })

  it('announcement steps', () => {
    expect(announcedSeconds(20, 20)).toBe(20)
    expect(announcedSeconds(11, 20)).toBe(20)
    expect(announcedSeconds(10, 20)).toBe(10)
    expect(announcedSeconds(119, 120)).toBe(120)
    expect(announcedSeconds(45, 120)).toBe(60)
    expect(announcedSeconds(3, 120)).toBe(10)
  })

  it('kiosk: the alert text changes only at 20 and 10 seconds', async () => {
    renderFlow({ consent: 'accepted', kioskTimeoutSeconds: 60 })
    await screen.findByRole('heading', { name: FIRST_QUESTION })
    await advance(41_000)
    expect(screen.getByRole('alert')).toHaveTextContent('This form will close in 20 seconds.')
    await advance(3_000)
    expect(screen.getByRole('alert')).toHaveTextContent('This form will close in 20 seconds.')
    expect(
      screen.getByText(/close in 1[0-9] seconds/, { selector: '[aria-hidden="true"]' }),
    ).toBeInTheDocument()
    await advance(7_000)
    expect(screen.getByRole('alert')).toHaveTextContent('This form will close in 10 seconds.')
  })

  it('phone: warns 2 minutes before the idle limit; "I am still here" keeps the form', async () => {
    const { server, onExpired } = renderFlow({ consent: 'accepted' }, 'phone')
    await screen.findByRole('heading', { name: FIRST_QUESTION })
    // phone_idle_minutes is 10 in the fake session view.
    await advance(470_000)
    expect(screen.queryByRole('button', { name: 'I am still here' })).not.toBeInTheDocument()
    await advance(15_000)
    expect(screen.getByRole('alert')).toHaveTextContent('This form will close in 120 seconds.')
    fireEvent.click(screen.getByRole('button', { name: 'I am still here' }))
    expect(screen.queryByRole('button', { name: 'I am still here' })).not.toBeInTheDocument()

    // Activity on the page is passed to the server once a minute (keep-alive).
    fireEvent.keyDown(window, { key: 'a' })
    await advance(61_000)
    await waitFor(() => expect(server.callsTo('/intake/session').length).toBeGreaterThan(0))

    // No activity at all: the form closes and the parent shows the timed-out message.
    await advance(601_000)
    await waitFor(() => expect(onExpired).toHaveBeenCalled())
    expect(server.callsTo('/intake/end')).toHaveLength(1)
  })
})
