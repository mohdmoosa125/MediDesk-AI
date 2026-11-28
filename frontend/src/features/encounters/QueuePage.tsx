import { Link, useSearchParams } from 'react-router'
import { EmptyState, LoadingState, PageHeader, TableScroll } from '../../components/ui'
import { formatDate, formatTime } from '../../lib/format'
import { facilityApi } from '../admin/api'
import { LoadError, StaleNotice } from '../dashboard/shared/ErrorView'
import { Pager } from '../dashboard/shared/Pager'
import { todayIn, useResource, useTimeZone } from '../dashboard/shared/resource'
import { encountersApi } from './api'
import type { QueueItem } from './api'
import { QueueFilters } from './QueueFilters'
import { EncounterStatusBadge, ReportStatusBadge } from './StatusBadges'

const REFRESH_MS = 15_000

export function QueuePage() {
  const timeZone = useTimeZone()
  const [params, setParams] = useSearchParams()
  const date = params.get('date') || todayIn(timeZone)
  const departmentId = params.get('department_id') ?? ''
  const status = params.get('status') ?? ''
  const page = Number(params.get('page') || '1')

  const departments = useResource((signal) => facilityApi.departments(signal), 'departments')
  const queue = useResource(
    (signal) =>
      encountersApi.queue(
        { visit_date: date, department_id: departmentId, status, page },
        signal,
      ),
    `queue:${date}:${departmentId}:${status}:${page}`,
    { refreshMs: REFRESH_MS },
  )

  const setFilter = (name: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(name, value)
    else next.delete(name)
    if (name !== 'page') next.delete('page')
    setParams(next, { replace: true })
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="OPD Queue"
        description={`Visits for ${formatDate(date)}. Refreshes every 15 seconds.`}
      />
      <QueueFilters
        date={date}
        departmentId={departmentId}
        status={status}
        departments={
          departments.state.status === 'ready'
            ? departments.state.data.items
            : departments.state.status === 'error'
              ? null
              : []
        }
        onChange={setFilter}
      />
      {queue.state.status === 'loading' && <LoadingState label="Loading the queue…" />}
      {queue.state.status === 'error' && (
        <LoadError error={queue.state.error} onRetry={queue.retry} action="view the OPD queue" />
      )}
      {queue.state.status === 'ready' && (
        <div className="space-y-3">
          <StaleNotice
            error={queue.state.refreshError}
            updatedAt={queue.state.updatedAt}
            timeZone={timeZone}
          />
          {queue.state.data.items.length === 0 ? (
            <EmptyState title="No visits match these filters">
              Change the date, department or status, or start a visit from a patient's profile.
            </EmptyState>
          ) : (
            <>
              <QueueTable items={queue.state.data.items} timeZone={timeZone} />
              <Pager
                page={queue.state.data.page}
                pageSize={queue.state.data.page_size}
                total={queue.state.data.total}
                label="Queue pages"
                onPage={(next) => setFilter('page', String(next))}
              />
            </>
          )}
          <p className="text-xs text-ink-muted" aria-live="polite">
            {queue.state.data.total} visit{queue.state.data.total === 1 ? '' : 's'} · updated{' '}
            {formatTime(queue.state.updatedAt.toISOString(), timeZone)}
          </p>
        </div>
      )}
    </div>
  )
}

function QueueTable({ items, timeZone }: { items: QueueItem[]; timeZone: string }) {
  return (
    <TableScroll label="OPD visits" className="rounded-card border border-border bg-surface-raised shadow-card">
      <table className="w-full min-w-[48rem] text-left text-sm">
        <caption className="sr-only">OPD visits</caption>
        <thead className="border-b border-border bg-surface text-xs text-ink-muted uppercase">
          <tr>
            <th scope="col" className="px-3 py-2">Token</th>
            <th scope="col" className="px-3 py-2">Patient</th>
            <th scope="col" className="px-3 py-2">Department</th>
            <th scope="col" className="px-3 py-2">Status</th>
            <th scope="col" className="px-3 py-2">Flags</th>
            <th scope="col" className="px-3 py-2">Report</th>
            <th scope="col" className="px-3 py-2">Updated</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr key={item.id} className="border-b border-border last:border-0 hover:bg-surface">
              <td className="px-3 py-2">
                <Link
                  to={`/encounters/${item.id}`}
                  className="inline-flex min-h-6 items-center font-semibold text-brand-700 underline"
                  aria-label={`Open visit ${item.token_number}`}
                >
                  {item.token_number}
                </Link>
              </td>
              <td className="px-3 py-2">
                <p className="font-medium">{item.patient.full_name}</p>
                <p className="text-xs text-ink-muted">
                  {item.patient.patient_number} · Born {item.patient.birth_year}
                  {item.patient.uhid ? ` · UHID ${item.patient.uhid}` : ''}
                </p>
              </td>
              <td className="px-3 py-2">
                {item.department.name}
                {item.assigned_clinician && (
                  <p className="text-xs text-ink-muted">{item.assigned_clinician.full_name}</p>
                )}
              </td>
              <td className="px-3 py-2">
                <EncounterStatusBadge status={item.status} />
              </td>
              <td className="px-3 py-2">
                <QueueFlags item={item} />
              </td>
              <td className="px-3 py-2">
                <ReportStatusBadge status={item.report_status} />
              </td>
              <td className="px-3 py-2 text-xs text-ink-muted">
                {formatTime(item.updated_at, timeZone)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableScroll>
  )
}

function QueueFlags({ item }: { item: QueueItem }) {
  const help = item.intake?.help_requested_at
  if (!help && item.open_alert_count === 0) return <span className="text-ink-muted">—</span>
  return (
    <ul className="space-y-1 text-xs font-medium">
      {item.open_alert_count > 0 && (
        <li className="inline-flex items-center gap-1 rounded-full bg-danger-bg px-2 py-0.5 text-danger-fg">
          <span aria-hidden="true">▲</span>
          {item.open_alert_count} open alert{item.open_alert_count === 1 ? '' : 's'}
        </li>
      )}
      {help && (
        <li className="inline-flex items-center gap-1 rounded-full bg-warn-bg px-2 py-0.5 text-warn-fg">
          <span aria-hidden="true">✋</span>
          Help requested
        </li>
      )}
    </ul>
  )
}
