/**
 * Small data-loading helpers shared by the staff operations screens (FE-D).
 * Fetching lives in plain async functions; state is only set from promise callbacks.
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { useAuth } from '../../auth/auth'
import { inBackground } from '../../../lib/api'

export type Resource<T> =
  | { status: 'loading' }
  | { status: 'error'; error: unknown }
  | {
      status: 'ready'
      data: T
      /** Set when a background refresh failed; the data shown is from `updatedAt`. */
      refreshError: unknown
      updatedAt: Date
    }

type Settled<T> =
  | { key: string; ok: true; data: T; refreshError: unknown; updatedAt: Date }
  | { key: string; ok: false; error: unknown }

function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

/**
 * Load data for `key` (a string describing the inputs). Changing `key` reloads with a
 * loading state; `refresh()` and the optional `refreshMs` timer reload silently.
 */
export function useResource<T>(
  load: (signal: AbortSignal) => Promise<T>,
  key: string,
  options: { refreshMs?: number; enabled?: boolean } = {},
) {
  const { refreshMs, enabled = true } = options
  const [attempt, setAttempt] = useState(0)
  const [settled, setSettled] = useState<Settled<T> | null>(null)
  const loadRef = useRef(load)
  const fullKey = `${key}#${attempt}`
  const keyRef = useRef(fullKey)

  useEffect(() => {
    loadRef.current = load
    keyRef.current = fullKey
  })

  const apply = useCallback((forKey: string, result: { data: T } | { error: unknown }) => {
    setSettled((previous) => {
      if ('data' in result) {
        return {
          key: forKey,
          ok: true,
          data: result.data,
          refreshError: null,
          updatedAt: new Date(),
        }
      }
      // A failed background refresh keeps the last good data on screen, flagged as stale.
      if (previous && previous.key === forKey && previous.ok) {
        return { ...previous, refreshError: result.error }
      }
      return { key: forKey, ok: false, error: result.error }
    })
  }, [])

  useEffect(() => {
    if (!enabled) return
    const controller = new AbortController()
    let inFlight = false
    const run = () => {
      if (inFlight) return
      inFlight = true
      loadRef.current(controller.signal).then(
        (data) => {
          inFlight = false
          if (!controller.signal.aborted) apply(fullKey, { data })
        },
        (error: unknown) => {
          inFlight = false
          if (!controller.signal.aborted && !isAbort(error)) apply(fullKey, { error })
        },
      )
    }
    run()
    const timer = refreshMs ? window.setInterval(() => inBackground(run), refreshMs) : undefined
    return () => {
      controller.abort()
      if (timer) window.clearInterval(timer)
    }
  }, [fullKey, refreshMs, enabled, apply])

  /** Reload showing the loading state (used by "Try again"). */
  const retry = useCallback(() => setAttempt((n) => n + 1), [])

  /** Reload quietly, keeping the current data on screen. */
  const refresh = useCallback(async () => {
    const forKey = keyRef.current
    try {
      const data = await loadRef.current(new AbortController().signal)
      apply(forKey, { data })
    } catch (error) {
      apply(forKey, { error })
    }
  }, [apply])

  /** Replace the data with a server response (e.g. after a successful update). */
  const setData = useCallback((data: T) => apply(keyRef.current, { data }), [apply])

  let state: Resource<T>
  if (!enabled || !settled || settled.key !== fullKey) state = { status: 'loading' }
  else if (settled.ok)
    state = {
      status: 'ready',
      data: settled.data,
      refreshError: settled.refreshError,
      updatedAt: settled.updatedAt,
    }
  else state = { status: 'error', error: settled.error }

  return { state, retry, refresh, setData }
}

export type ActionResult<R> = { ok: true; value: R } | { ok: false; error: unknown }

/** Run one mutation at a time: blocks double submits and keeps the last error for display. */
export function useAction() {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const busy = useRef(false)

  const run = useCallback(async <R>(fn: () => Promise<R>): Promise<ActionResult<R>> => {
    if (busy.current) return { ok: false, error: null }
    busy.current = true
    setPending(true)
    setError(null)
    try {
      const value = await fn()
      return { ok: true, value }
    } catch (caught) {
      setError(caught)
      return { ok: false, error: caught }
    } finally {
      busy.current = false
      setPending(false)
    }
  }, [])

  const clearError = useCallback(() => setError(null), [])
  return { run, pending, error, clearError }
}

/** The signed-in user's Facility time zone (dates are shown in it). */
export function useTimeZone(): string {
  const { me } = useAuth()
  return me?.clinic.timezone ?? 'Asia/Kolkata'
}

/** Today's date (YYYY-MM-DD) in a time zone. */
export function todayIn(timeZone: string, now = new Date()): string {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(now)
}

/** Build a query string, leaving out empty values. Never put patient names or search terms here. */
export function queryString(params: Record<string, string | number | null | undefined>): string {
  const search = new URLSearchParams()
  for (const [name, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') search.set(name, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}
