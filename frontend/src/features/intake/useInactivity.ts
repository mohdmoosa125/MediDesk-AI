import { useCallback, useEffect, useRef, useState } from 'react'

/** Kiosk: warn this many seconds before the form closes. */
export const INACTIVITY_WARNING_SECONDS = 20
/** Patient phone: warn this many seconds before the server's idle limit (WCAG 2.2.1). */
export const PHONE_WARNING_SECONDS = 120

const ACTIVITY_EVENTS = ['pointerdown', 'keydown', 'touchstart', 'input'] as const

/**
 * Inactivity timer (kiosk idle reset; patient phone idle warning). Returns the seconds left
 * (null when disabled). Any touch, click or key press restarts it. `onTimeout` runs once when it
 * reaches zero. `lastActivityAt()` is the time (ms) of the last activity, for keep-alive pings.
 */
export function useInactivity(timeoutSeconds: number | null, onTimeout: () => void) {
  const [secondsLeft, setSecondsLeft] = useState<number | null>(timeoutSeconds)
  const lastActivity = useRef(0)
  const onTimeoutRef = useRef(onTimeout)
  useEffect(() => {
    onTimeoutRef.current = onTimeout
  })

  const reset = useCallback(() => {
    lastActivity.current = Date.now()
    if (timeoutSeconds) setSecondsLeft(timeoutSeconds)
  }, [timeoutSeconds])

  const lastActivityAt = useCallback(() => lastActivity.current, [])

  useEffect(() => {
    if (!timeoutSeconds) return
    lastActivity.current = Date.now()
    let fired = false
    const timer = window.setInterval(() => {
      const left = timeoutSeconds - Math.floor((Date.now() - lastActivity.current) / 1000)
      setSecondsLeft(Math.max(left, 0))
      if (left <= 0 && !fired) {
        fired = true
        window.clearInterval(timer)
        onTimeoutRef.current()
      }
    }, 1000)
    const onActivity = () => {
      lastActivity.current = Date.now()
      setSecondsLeft(timeoutSeconds)
    }
    for (const name of ACTIVITY_EVENTS) window.addEventListener(name, onActivity, true)
    return () => {
      window.clearInterval(timer)
      for (const name of ACTIVITY_EVENTS) window.removeEventListener(name, onActivity, true)
    }
  }, [timeoutSeconds])

  return { secondsLeft: timeoutSeconds ? secondsLeft : null, reset, lastActivityAt }
}

/**
 * What a screen reader is told about a running countdown. Announcing every second would talk over
 * the patient, so the number only changes at a few steps (e.g. 20 → 10 for the kiosk).
 */
export function announcedSeconds(secondsLeft: number, warnAt: number): number {
  const steps = [warnAt, 60, 30, 10].filter((step) => step <= warnAt)
  let announced = warnAt
  for (const step of steps) if (secondsLeft <= step) announced = step
  return announced
}
