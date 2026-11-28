import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router'
import { StatusBadge } from '../../components/StatusBadge'
import { EmptyState, ErrorBanner, LoadingState, PageHeader, TableScroll } from '../../components/ui'
import { useAuth } from '../auth/auth'
import { api, ApiError, type Page, inBackground } from '../../lib/api'
import { formatTime, REPORT_STATUS_LABELS } from '../../lib/format'
import type { ReviewQueueItem } from './types'

export const REVIEW_QUEUE_REFRESH_MS = 30_000

type State =
  | { kind: 'loading' }
  | { kind: 'error'; message: string; requestId?: string }
  | { kind: 'loaded'; page: Page<ReviewQueueItem>; loadedAt: Date }

async function fetchQueue(): Promise<State> {
  try {
    const page = await api.get<Page<ReviewQueueItem>>('/reviews?page=1&page_size=100')
    return { kind: 'loaded', page, loadedAt: new Date() }
  } catch (error) {
    return {
      kind: 'error',
      message: error instanceof Error ? error.message : 'Something went wrong.',
      requestId: error instanceof ApiError ? error.requestId : undefined,
    }
  }
}

/** Review queue (/review): submitted intakes waiting for a clinician. Refreshes every 30 s. */
export function ReviewQueuePage() {
  const { me } = useAuth()
  const timeZone = me?.clinic.timezone ?? 'Asia/Kolkata'
  const [state, setState] = useState<State>({ kind: 'loading' })

  useEffect(() => {
    let active = true
    const load = () =>
      void fetchQueue().then((next) => {
        // Keep showing the last good list if a background refresh fails.
        if (active) setState((prev) => (next.kind === 'error' && prev.kind === 'loaded' ? prev : next))
      })
    load()
    const timer = window.setInterval(() => inBackground(load), REVIEW_QUEUE_REFRESH_MS)
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [])

  const retry = useCallback(() => {
    setState({ kind: 'loading' })
    void fetchQueue().then(setState)
  }, [])

  return (
    <div>
      <PageHeader
        title="Review queue"
        description="Submitted intakes waiting for clinician review. Drafts are not approved until you approve them. Refreshes every 30 seconds."
      />
      {state.kind === 'loading' && <LoadingState />}
      {state.kind === 'error' && (
        <ErrorBanner message={state.message} requestId={state.requestId} onRetry={retry} />
      )}
      {state.kind === 'loaded' && state.page.items.length === 0 && (
        <EmptyState title="Nothing waiting for review">
          New submissions appear here automatically.
        </EmptyState>
      )}
      {state.kind === 'loaded' && state.page.items.length > 0 && (
        <TableScroll label="Reports waiting for review" className="rounded-card border border-border bg-surface-raised shadow-card">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-border bg-surface text-xs text-ink-muted uppercase">
              <tr>
                <th scope="col" className="px-3 py-2">Token</th>
                <th scope="col" className="px-3 py-2">Patient</th>
                <th scope="col" className="px-3 py-2">Department</th>
                <th scope="col" className="px-3 py-2">Submitted</th>
                <th scope="col" className="px-3 py-2">Report</th>
                <th scope="col" className="px-3 py-2">Alerts</th>
                <th scope="col" className="px-3 py-2"><span className="sr-only">Open</span></th>
              </tr>
            </thead>
            <tbody>
              {state.page.items.map((item) => {
                const rereview = item.report.status === 'needs_rereview'
                return (
                  <tr key={item.encounter_id} className="border-b border-border last:border-0">
                    <td className="px-3 py-2 font-mono font-semibold">{item.token_number}</td>
                    <td className="px-3 py-2">
                      <span className="font-medium">{item.patient.full_name}</span>
                      <span className="block text-xs text-ink-muted">
                        {item.patient.patient_number} · born {item.patient.birth_year}
                      </span>
                    </td>
                    <td className="px-3 py-2">
                      {item.department.name}
                      {item.assigned_clinician && (
                        <span className="block text-xs text-ink-muted">
                          {item.assigned_clinician.full_name}
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2">{formatTime(item.submitted_at, timeZone)}</td>
                    <td className="px-3 py-2">
                      <div className="flex flex-wrap gap-1">
                        <StatusBadge tone={rereview ? 'danger' : 'warn'}>
                          {REPORT_STATUS_LABELS[item.report.status] ?? item.report.status}
                        </StatusBadge>
                        <StatusBadge tone="neutral">
                          {item.report.draft_kind === 'ai' ? 'AI draft' : 'Basic draft'}
                        </StatusBadge>
                      </div>
                    </td>
                    <td className="px-3 py-2">
                      {item.open_alert_count > 0 ? (
                        <StatusBadge tone="danger">
                          <span aria-hidden="true">⚠</span>
                          {item.open_alert_count} open {item.open_alert_count === 1 ? 'alert' : 'alerts'}
                        </StatusBadge>
                      ) : (
                        <span className="text-ink-muted">None</span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-right">
                      <Link
                        to={`/review/${item.encounter_id}`}
                        className="inline-flex min-h-6 items-center font-medium text-brand-700 underline"
                        aria-label={`Review ${item.token_number} ${item.patient.full_name}`}
                      >
                        Review
                      </Link>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </TableScroll>
      )}
    </div>
  )
}
