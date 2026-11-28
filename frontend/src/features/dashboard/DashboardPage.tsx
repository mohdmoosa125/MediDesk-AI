import { useState } from 'react'
import { Link } from 'react-router'
import { Field, LoadingState, PageHeader, inputClass } from '../../components/ui'
import { api } from '../../lib/api'
import { ENCOUNTER_STATUS_LABELS, formatDate } from '../../lib/format'
import { facilityApi } from '../admin/api'
import { useAuth } from '../auth/auth'
import { ACTIVE_STATUSES } from '../encounters/api'
import { LoadError, StaleNotice } from './shared/ErrorView'
import { queryString, useResource, useTimeZone } from './shared/resource'

interface DashboardToday {
  date: string
  timezone: string
  counts: Record<string, number>
  responders_online: number
}

const STATUS_TILES = [
  'waiting_for_intake',
  'intake_in_progress',
  'needs_staff_assistance',
  'manual_intake',
  'intake_submitted',
  'awaiting_review',
  'review_in_progress',
  'reviewed',
  'cancelled',
]

export function DashboardPage() {
  const { me, hasRole, hasPermission } = useAuth()
  const timeZone = useTimeZone()
  const [departmentId, setDepartmentId] = useState('')
  const departments = useResource((signal) => facilityApi.departments(signal), 'departments')
  const today = useResource(
    (signal) =>
      api.get<DashboardToday>(`/dashboard/today${queryString({ department_id: departmentId })}`, {
        signal,
      }),
    `dashboard:${departmentId}`,
    { refreshMs: 30_000 },
  )
  const seesAlerts = hasRole('facility_admin', 'clinician') || hasPermission('alert_responder')

  const queueLink = (status?: string) =>
    `/queue${queryString({
      date: today.state.status === 'ready' ? today.state.data.date : undefined,
      department_id: departmentId,
      status,
    })}`

  return (
    <div className="space-y-6">
      <PageHeader
        title="Dashboard"
        description={
          today.state.status === 'ready'
            ? `Today, ${formatDate(today.state.data.date)} · ${me?.clinic.name ?? ''}`
            : "Today's OPD activity"
        }
      />
      <div className="max-w-xs">
        <Field label="Department">
          {(props) => (
            <select
              {...props}
              className={inputClass}
              value={departmentId}
              onChange={(e) => setDepartmentId(e.target.value)}
            >
              <option value="">All departments</option>
              {departments.state.status === 'ready' &&
                departments.state.data.items.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
            </select>
          )}
        </Field>
      </div>

      {today.state.status === 'loading' && <LoadingState label="Loading today's numbers…" />}
      {today.state.status === 'error' && (
        <LoadError error={today.state.error} onRetry={today.retry} action="view the dashboard" />
      )}
      {today.state.status === 'ready' && (
        <div className="space-y-6">
          <StaleNotice
            error={today.state.refreshError}
            updatedAt={today.state.updatedAt}
            timeZone={timeZone}
          />
          {today.state.data.responders_online === 0 && (
            <div role="alert" className="rounded-card border border-danger-fg/30 bg-danger-bg p-4 text-sm text-danger-fg">
              <p className="font-semibold">
                <span aria-hidden="true">▲ </span>No Alert Responder is signed in
              </p>
              <p className="mt-1">
                Safety alerts will not reach anyone on duty. Ask a responder to sign in, or follow
                the hospital&apos;s manual escalation procedure.
              </p>
            </div>
          )}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Tile
              label="Visits today"
              value={today.state.data.counts.encounters ?? 0}
              to={queueLink()}
              emphasis
            />
            <Tile
              label="Still in progress"
              value={STATUS_TILES.filter((s) => s !== 'reviewed' && s !== 'cancelled').reduce(
                (sum, s) => sum + (today.state.status === 'ready' ? (today.state.data.counts[s] ?? 0) : 0),
                0,
              )}
              to={queueLink(ACTIVE_STATUSES)}
              emphasis
            />
            <Tile
              label="Open safety alerts"
              value={today.state.data.counts.open_alerts ?? 0}
              to={seesAlerts ? '/alerts' : undefined}
              tone={(today.state.data.counts.open_alerts ?? 0) > 0 ? 'danger' : undefined}
              emphasis
            />
            <Tile
              label="Alert Responders online"
              value={today.state.data.responders_online}
              tone={today.state.data.responders_online === 0 ? 'danger' : undefined}
              emphasis
            />
          </div>
          <section aria-labelledby="by-status">
            <h2 id="by-status" className="mb-2 text-sm font-semibold text-ink-muted uppercase">
              Visits by status
            </h2>
            <ul className="grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
              {STATUS_TILES.map((status) => (
                <li key={status}>
                  <Tile
                    label={ENCOUNTER_STATUS_LABELS[status]}
                    value={today.state.status === 'ready' ? (today.state.data.counts[status] ?? 0) : 0}
                    to={queueLink(status)}
                  />
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}
    </div>
  )
}

function Tile({
  label,
  value,
  to,
  tone,
  emphasis = false,
}: {
  label: string
  value: number
  to?: string
  tone?: 'danger'
  emphasis?: boolean
}) {
  const body = (
    <>
      <span className={`block text-sm ${tone === 'danger' ? 'font-semibold text-danger-fg' : 'text-ink-muted'}`}>
        {tone === 'danger' && <span aria-hidden="true">▲ </span>}
        {label}
      </span>
      <span className={`mt-1 block font-semibold ${emphasis ? 'text-3xl' : 'text-2xl'}`}>{value}</span>
      {to && <span className="mt-1 block text-xs text-brand-700">Open list →</span>}
    </>
  )
  const className = `block h-full rounded-card border bg-surface-raised p-4 shadow-card ${
    tone === 'danger' ? 'border-danger-fg/40' : 'border-border'
  }`
  if (!to) return <div className={className}>{body}</div>
  return (
    <Link to={to} className={`${className} hover:border-brand-600`} aria-label={`${label}: ${value}. Open the list`}>
      {body}
    </Link>
  )
}
