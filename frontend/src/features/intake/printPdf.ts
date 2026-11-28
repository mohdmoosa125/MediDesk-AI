/** How long to wait for the browser's `afterprint` before treating the print as handed over. */
const RESOLVE_FALLBACK_MS = 15_000
/** Longest a hidden print frame (and its blob URL) stays in the page without `afterprint`. */
const FRAME_LIFETIME_MS = 60_000

/**
 * Print a PDF without showing it: it is loaded from a blob URL into a hidden iframe and printed
 * with `contentWindow.print()` (silent on a kiosk browser started with --kiosk-printing).
 * Resolves on the browser's `afterprint` (or after a fallback timeout when the browser never
 * sends it); the frame and the blob URL are removed only then (or after 60 s), so nothing about
 * the patient stays in the page and the print job is not cut short. Rejects when the frame
 * cannot load or print.
 */
export function printPdfBlob(blob: Blob): Promise<void> {
  return new Promise<void>((resolve, reject) => {
    const url = URL.createObjectURL(blob)
    const frame = document.createElement('iframe')
    frame.setAttribute('aria-hidden', 'true')
    frame.setAttribute('title', 'Print')
    frame.tabIndex = -1
    frame.style.cssText = 'position:fixed;width:0;height:0;border:0;opacity:0;pointer-events:none;'
    let cleaned = false
    const timers: number[] = []
    const cleanup = () => {
      if (cleaned) return
      cleaned = true
      timers.forEach((timer) => window.clearTimeout(timer))
      frame.remove()
      URL.revokeObjectURL(url)
    }
    const done = () => {
      resolve()
      cleanup()
    }
    const fail = () => {
      cleanup()
      reject(new Error('print_failed'))
    }
    frame.onerror = fail
    frame.onload = () => {
      try {
        const target = frame.contentWindow
        if (!target) throw new Error('no_window')
        target.addEventListener('afterprint', done)
        target.focus()
        target.print()
        timers.push(window.setTimeout(resolve, RESOLVE_FALLBACK_MS))
        timers.push(window.setTimeout(cleanup, FRAME_LIFETIME_MS))
      } catch {
        fail()
      }
    }
    frame.src = url
    document.body.appendChild(frame)
  })
}
