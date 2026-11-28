import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { KioskPage } from './KioskPage'
import {
  ANSWERED_UP_TO_OTHER,
  createFakeIntakeServer,
  type FakeServerOptions,
} from './testing/fakeIntakeServer'

const NEAR_END: FakeServerOptions = { consent: 'accepted', answers: ANSWERED_UP_TO_OTHER }

/** jsdom cannot load or print a blob PDF: capture the hidden print frame instead. */
function stubPrinting() {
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

async function finishInterview(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText(/Intake code/), 'abc123')
  await user.type(screen.getByLabelText(/Year of birth/), '1980')
  await user.click(screen.getByRole('button', { name: /^Start/ }))
  await screen.findByRole('heading', {
    name: 'Is there anything else you want the doctor to know?',
  })
  await user.click(screen.getByRole('button', { name: 'Not applicable' }))
  await user.click(screen.getByRole('button', { name: /Next/ }))
  await screen.findByRole('heading', { name: 'Please check these answers' })
  await user.click(screen.getByRole('checkbox', { name: 'This answer is correct' }))
  await user.click(screen.getByRole('button', { name: 'Submit my answers' }))
}

function renderKiosk() {
  return render(
    <MemoryRouter initialEntries={['/kiosk']}>
      <KioskPage />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
})

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('KioskPage — printed patient sheet', () => {
  it('prints the sheet with the sheet token, then resets without storing anything', async () => {
    const print = stubPrinting()
    const setItem = vi.spyOn(Storage.prototype, 'setItem')
    const server = createFakeIntakeServer({ ...NEAR_END, sheetToken: 'sheet-tok-1' })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    renderKiosk()

    await finishInterview(user)

    expect(
      await screen.findByText('Please take your printed sheet to the doctor.'),
    ).toBeInTheDocument()
    expect(print).toHaveBeenCalledTimes(1)
    const calls = server.callsTo('/intake/sheet')
    expect(calls).toHaveLength(1)
    expect(calls[0].query).toBe('') // the token is never in the URL
    expect(server.state.sheetHeaders).toEqual(['sheet-tok-1'])
    expect(URL.createObjectURL).toHaveBeenCalledTimes(1)

    await act(async () => {
      vi.advanceTimersByTime(15_500)
    })
    expect(await screen.findByRole('heading', { name: /Start your form/ })).toBeInTheDocument()
    expect(screen.queryByText(/printed sheet/)).not.toBeInTheDocument()
    expect(setItem).not.toHaveBeenCalled()
    expect(window.localStorage.length).toBe(0)
    expect(window.sessionStorage.length).toBe(0)
  })

  it('sends the patient to reception when the sheet is unavailable, and still resets', async () => {
    const print = stubPrinting()
    createFakeIntakeServer({ ...NEAR_END, sheetToken: 'sheet-tok-2', sheetFails: true })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    renderKiosk()

    await finishInterview(user)

    expect(
      await screen.findByText('Please ask the reception desk to print your sheet.'),
    ).toBeInTheDocument()
    expect(print).not.toHaveBeenCalled()
    await act(async () => {
      vi.advanceTimersByTime(15_500)
    })
    expect(await screen.findByRole('heading', { name: /Start your form/ })).toBeInTheDocument()
  })

  it('holds the reset while the server waits for the AI, then resets 15 s after printing', async () => {
    const print = stubPrinting()
    createFakeIntakeServer({ ...NEAR_END, sheetToken: 'sheet-tok-3', sheetDelayMs: 20_000 })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    renderKiosk()

    await finishInterview(user)
    expect(await screen.findByText('Printing your sheet…')).toBeInTheDocument()
    expect(screen.queryByRole('timer')).not.toBeInTheDocument()

    // Past the usual 15 s reset: the kiosk is still waiting, the patient's sheet is coming.
    await act(async () => {
      vi.advanceTimersByTime(18_000)
    })
    expect(screen.getByText('Printing your sheet…')).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: /Start your form/ })).not.toBeInTheDocument()

    await act(async () => {
      vi.advanceTimersByTime(3_000)
    })
    expect(
      await screen.findByText('Please take your printed sheet to the doctor.'),
    ).toBeInTheDocument()
    expect(print).toHaveBeenCalledTimes(1)
    expect(screen.getByRole('timer')).toBeInTheDocument()

    await act(async () => {
      vi.advanceTimersByTime(14_000)
    })
    expect(screen.getByText('Please take your printed sheet to the doctor.')).toBeInTheDocument()
    await act(async () => {
      vi.advanceTimersByTime(1_500)
    })
    expect(await screen.findByRole('heading', { name: /Start your form/ })).toBeInTheDocument()
  })

  it('does not print when the server issued no sheet token', async () => {
    const print = stubPrinting()
    const server = createFakeIntakeServer(NEAR_END)
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    renderKiosk()

    await finishInterview(user)

    expect(await screen.findByText(/Thank you\. The doctor/)).toBeInTheDocument()
    expect(server.callsTo('/intake/sheet')).toHaveLength(0)
    expect(print).not.toHaveBeenCalled()
    expect(screen.queryByText('Printing your sheet…')).not.toBeInTheDocument()
  })
})
