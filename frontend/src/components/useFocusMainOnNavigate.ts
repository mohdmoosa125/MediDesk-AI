import { useEffect, useRef } from 'react'
import { useLocation } from 'react-router'

/**
 * After an in-app page change, move keyboard focus to the new page's heading (WCAG 2.4.3 focus
 * order, accessibility report A-24). Without it, focus stays on the clicked nav link (or is lost
 * when the link's page unmounts), so keyboard and screen-reader users do not learn that the
 * content changed. Same pattern as the patient steps, which focus each step's heading.
 *
 * - The first render is left alone (normal start-of-page focus).
 * - Changes of only the query string or hash (filters, tabs) do not move focus.
 * - If the new page already put focus inside main (an autofocused field), it is kept.
 * - The heading gets tabIndex=-1 so it can take focus without becoming a Tab stop; when there is
 *   no heading yet (a lazy page still loading) the main region itself is focused.
 */
export function useFocusMainOnNavigate(mainId = 'main-content') {
  const { pathname } = useLocation()
  const previous = useRef(pathname)

  useEffect(() => {
    if (previous.current === pathname) return
    previous.current = pathname
    const main = document.getElementById(mainId)
    if (!main) return
    if (document.activeElement && main.contains(document.activeElement)) return
    const heading = main.querySelector<HTMLElement>('h1')
    if (heading) {
      if (!heading.hasAttribute('tabindex')) heading.setAttribute('tabindex', '-1')
      heading.focus({ preventScroll: true })
    } else {
      main.focus({ preventScroll: true })
    }
    window.scrollTo?.({ top: 0 })
  }, [pathname, mainId])
}
