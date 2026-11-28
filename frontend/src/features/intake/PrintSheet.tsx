import { useEffect, useRef, useState } from 'react'
import { fetchSheetPdf } from './intakeApi'
import { printPdfBlob } from './printPdf'
import { stringsFor } from './strings'

type PrintState = 'printing' | 'printed' | 'failed'

/**
 * Kiosk Done step, interview mode: swaps the single-use sheet token for the patient sheet PDF,
 * prints it and tells the patient what to do. A failed fetch or print never blocks anything:
 * the patient is sent to the reception desk (staff can print it) and the kiosk resets as usual.
 *
 * - `onSettled` is called once printing is over (printed or failed): the kiosk holds its
 *   reset countdown until then, because the server may wait for the AI before answering.
 * - The token is used once per mount, even when React runs the effect twice in development.
 * - On unmount the request is aborted and the printer is never called afterwards.
 */
export function PrintSheet({
  sheetToken,
  language,
  onSettled,
  printer = printPdfBlob,
}: {
  sheetToken: string
  language: string
  onSettled?: () => void
  printer?: (blob: Blob) => Promise<void>
}) {
  const t = stringsFor(language)
  const [state, setState] = useState<PrintState>('printing')
  const started = useRef(false)
  const mounted = useRef(true)
  const controller = useRef<AbortController | null>(null)
  const onSettledRef = useRef(onSettled)
  useEffect(() => {
    onSettledRef.current = onSettled
  })

  useEffect(() => {
    mounted.current = true
    if (!started.current) {
      started.current = true
      const abort = new AbortController()
      controller.current = abort
      const settle = (next: PrintState) => {
        if (!mounted.current) return
        setState(next)
        onSettledRef.current?.()
      }
      void fetchSheetPdf(sheetToken, abort.signal)
        .then((blob) => {
          if (!mounted.current) throw new Error('unmounted')
          return printer(blob)
        })
        .then(
          () => settle('printed'),
          () => settle('failed'),
        )
    }
    return () => {
      mounted.current = false
      // React's development re-mount runs this cleanup and the effect again straight away:
      // abort only if the component is still gone after that.
      queueMicrotask(() => {
        if (!mounted.current) controller.current?.abort()
      })
    }
  }, [sheetToken, printer])

  const message =
    state === 'printing' ? t.printing : state === 'printed' ? t.printed : t.printFailed
  return (
    <p
      role={state === 'failed' ? 'alert' : 'status'}
      lang={language}
      className="text-[1.1em] font-semibold"
    >
      {message}
    </p>
  )
}
