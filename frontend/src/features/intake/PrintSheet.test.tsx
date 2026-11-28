import { render, screen, waitFor } from '@testing-library/react'
import { StrictMode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as intakeApi from './intakeApi'
import { PrintSheet } from './PrintSheet'
import { printPdfBlob } from './printPdf'

const pdf = new Blob(['%PDF-1.4'], { type: 'application/pdf' })

afterEach(() => {
  vi.restoreAllMocks()
})

describe('PrintSheet', () => {
  it('fetches the sheet once, prints it and tells the patient to take it to the doctor', async () => {
    const fetchSheet = vi.spyOn(intakeApi, 'fetchSheetPdf').mockResolvedValue(pdf)
    const printer = vi.fn().mockResolvedValue(undefined)

    render(
      <StrictMode>
        <PrintSheet sheetToken="sheet-tok" language="en" printer={printer} />
      </StrictMode>,
    )

    expect(screen.getByRole('status')).toHaveTextContent('Printing your sheet…')
    expect(
      await screen.findByText('Please take your printed sheet to the doctor.'),
    ).toBeInTheDocument()
    // The token is single-use: StrictMode's second effect run must not fetch again.
    expect(fetchSheet).toHaveBeenCalledTimes(1)
    expect(fetchSheet).toHaveBeenCalledWith('sheet-tok', expect.any(AbortSignal))
    expect(printer).toHaveBeenCalledWith(pdf)
  })

  it('asks the patient to go to reception when the sheet cannot be fetched', async () => {
    vi.spyOn(intakeApi, 'fetchSheetPdf').mockRejectedValue(new Error('sheet_410'))
    const printer = vi.fn()

    render(<PrintSheet sheetToken="sheet-tok" language="en" printer={printer} />)

    expect(
      await screen.findByText('Please ask the reception desk to print your sheet.'),
    ).toBeInTheDocument()
    expect(screen.getByRole('alert')).toBeInTheDocument()
    expect(printer).not.toHaveBeenCalled()
  })

  it('asks the patient to go to reception when printing fails', async () => {
    vi.spyOn(intakeApi, 'fetchSheetPdf').mockResolvedValue(pdf)
    const printer = vi.fn().mockRejectedValue(new Error('print_failed'))

    render(<PrintSheet sheetToken="sheet-tok" language="en" printer={printer} />)

    expect(
      await screen.findByText('Please ask the reception desk to print your sheet.'),
    ).toBeInTheDocument()
  })

  it('shows Hindi messages in a Hindi session', async () => {
    vi.spyOn(intakeApi, 'fetchSheetPdf').mockResolvedValue(pdf)
    render(
      <PrintSheet sheetToken="t" language="hi" printer={vi.fn().mockResolvedValue(undefined)} />,
    )

    expect(await screen.findByText(/प्रिंट की हुई शीट/)).toHaveAttribute('lang', 'hi')
  })
})

describe('PrintSheet — leaving and settling', () => {
  it('tells the kiosk when printing is over', async () => {
    vi.spyOn(intakeApi, 'fetchSheetPdf').mockResolvedValue(pdf)
    const onSettled = vi.fn()
    render(
      <PrintSheet
        sheetToken="t"
        language="en"
        onSettled={onSettled}
        printer={vi.fn().mockResolvedValue(undefined)}
      />,
    )
    await screen.findByText('Please take your printed sheet to the doctor.')
    expect(onSettled).toHaveBeenCalledTimes(1)
  })

  it('aborts the request on unmount and never prints a late response', async () => {
    let release: (blob: Blob) => void = () => undefined
    let signal: AbortSignal | undefined
    vi.spyOn(intakeApi, 'fetchSheetPdf').mockImplementation(
      (_token, abortSignal) =>
        new Promise<Blob>((resolve) => {
          signal = abortSignal
          release = resolve
        }),
    )
    const printer = vi.fn().mockResolvedValue(undefined)
    const onSettled = vi.fn()
    const view = render(
      <PrintSheet sheetToken="t" language="en" onSettled={onSettled} printer={printer} />,
    )

    view.unmount()
    await Promise.resolve()
    expect(signal?.aborted).toBe(true)
    release(pdf) // the server answers after the kiosk has reset
    await new Promise((resolve) => setTimeout(resolve, 0))

    expect(printer).not.toHaveBeenCalled()
    expect(onSettled).not.toHaveBeenCalled()
  })
})

describe('printPdfBlob', () => {
  beforeEach(() => {
    URL.createObjectURL = vi.fn(() => 'blob:sheet')
    URL.revokeObjectURL = vi.fn()
  })

  function frameWith(print: () => void) {
    let afterPrint: (() => void) | undefined
    const frame = document.querySelector('iframe') as HTMLIFrameElement
    Object.defineProperty(frame, 'contentWindow', {
      value: {
        focus: vi.fn(),
        print,
        addEventListener: (_: string, listener: () => void) => {
          afterPrint = listener
        },
      },
    })
    return { frame, fireAfterPrint: () => afterPrint?.() }
  }

  it('resolves on afterprint, then removes the frame and revokes the blob URL', async () => {
    const print = vi.fn()
    let resolved = false
    const done = printPdfBlob(pdf).then(() => {
      resolved = true
    })
    const { frame, fireAfterPrint } = frameWith(print)
    expect(frame.getAttribute('aria-hidden')).toBe('true')

    frame.onload?.(new Event('load'))
    await Promise.resolve()

    expect(print).toHaveBeenCalledTimes(1)
    expect(resolved).toBe(false)
    expect(document.querySelector('iframe')).not.toBeNull()
    expect(URL.revokeObjectURL).not.toHaveBeenCalled()

    fireAfterPrint()
    await done
    expect(document.querySelector('iframe')).toBeNull()
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:sheet')
  })

  it('without afterprint it resolves after a fallback and removes the frame after 60 s', async () => {
    vi.useFakeTimers()
    try {
      let resolved = false
      void printPdfBlob(pdf).then(() => {
        resolved = true
      })
      const { frame } = frameWith(vi.fn())
      frame.onload?.(new Event('load'))

      await vi.advanceTimersByTimeAsync(14_000)
      expect(resolved).toBe(false)
      await vi.advanceTimersByTimeAsync(2_000)
      expect(resolved).toBe(true)
      expect(document.querySelector('iframe')).not.toBeNull()
      await vi.advanceTimersByTimeAsync(45_000)
      expect(document.querySelector('iframe')).toBeNull()
      expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:sheet')
    } finally {
      vi.useRealTimers()
    }
  })

  it('rejects and cleans up when the frame cannot print', async () => {
    const done = printPdfBlob(pdf)
    const { frame } = frameWith(() => {
      throw new Error('blocked')
    })

    frame.onload?.(new Event('load'))

    await expect(done).rejects.toThrow('print_failed')
    await waitFor(() => expect(document.querySelector('iframe')).toBeNull())
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:sheet')
  })
})
