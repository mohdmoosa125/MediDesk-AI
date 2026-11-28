import { useEffect } from 'react'

const APP_NAME = 'MediDesk AI'

/**
 * Sets the browser tab title (WCAG 2.4.2) to "<page> · MediDesk AI" while the page is shown, so
 * screen-reader users hear which page they are on after navigation.
 */
export function useDocumentTitle(title: string | null | undefined) {
  useEffect(() => {
    if (!title) return
    const previous = document.title
    document.title = `${title} · ${APP_NAME}`
    return () => {
      document.title = previous
    }
  }, [title])
}
