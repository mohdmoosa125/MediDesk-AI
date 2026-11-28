import { ErrorBanner } from '../../../components/ui'
import { describeError } from './errors'

/** Load failure for a screen or section: friendly 403, otherwise message + reference + Try again. */
export function LoadError({
  error,
  onRetry,
  action = 'view this',
}: {
  error: unknown
  onRetry?: () => void
  action?: string
}) {
  const view = describeError(error, action)
  return (
    <ErrorBanner
      title={view.title}
      message={view.message}
      requestId={view.requestId}
      onRetry={view.forbidden || view.status === 404 ? undefined : onRetry}
    />
  )
}

/** Failure of a button or form action, shown next to it. The user can simply try again. */
export function ActionError({ error, action = 'do this' }: { error: unknown; action?: string }) {
  if (!error) return null
  const view = describeError(error, action)
  return <ErrorBanner title={view.title} message={view.message} requestId={view.requestId} />
}

/** "Could not refresh" line shown above data that may be out of date. */
export function StaleNotice({
  error,
  updatedAt,
  timeZone,
}: {
  error: unknown
  updatedAt: Date
  timeZone: string
}) {
  if (!error) return null
  const time = new Intl.DateTimeFormat('en-IN', { timeStyle: 'medium', timeZone }).format(
    updatedAt,
  )
  return (
    <p role="alert" className="rounded-md bg-warn-bg px-3 py-2 text-sm text-warn-fg">
      <span aria-hidden="true">⚠ </span>
      Could not refresh. Showing information from {time}; it may be out of date. Retrying
      automatically.
    </p>
  )
}
