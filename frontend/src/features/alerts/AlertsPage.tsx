import { useEffect, useRef, useState } from 'react'
import { Button, EmptyState, Field, LoadingState, Notice, PageHeader, inputClass } from '../../components/ui'
import { healthApi } from '../../lib/api'
import { formatTime } from '../../lib/format'
import { facilityApi } from '../admin/api'
import { useAuth } from '../auth/auth'
import { LoadError, StaleNotice } from '../dashboard/shared/ErrorView'
import { useResource, useTimeZone } from '../dashboard/shared/resource'
import { AlertCard } from './AlertCard'
import { alertsApi, beep } from './api'
import type { AlertFilter, AlertItem, AlertSummary } from './api'

const REFRESH_MS = 5_000

const FILTERS: Record<AlertFilter, string> = {
  active: 'Active (open, acknowledged, attended)',
  open: 'Open only',
  resolved: 'Resolved',
  all: 'All',
}

async function loadAlerts(
  filters: { status: AlertFilter; department_id: string },
  signal: AbortSignal,
): Promise<{ items: AlertItem[]; total: number; summary: AlertSummary | null }> {
  const [list, summary] = await Promise.all([
    alertsApi.list(filters, signal),
    // The summary is a helpful extra; the list must still show if it fails.
    alertsApi.summary(signal).catch(() => null),
  ])
  return { items: list.items, total: list.total, summary }
}

const FALLBACK = "If MediDesk is unavailable, follow the hospital's standard OPD escalation."

export function AlertsPage() {
  const { me, hasRole, hasPermission } = useAuth()
  const timeZone = useTimeZone()
  const canView = hasRole('facility_admin', 'clinician') || hasPermission('alert_responder')
  const canAct = hasRole('clinician') || hasPermission('alert_responder')
  const [stationView, setStationView] = useState(!!me?.session.alert_station)
  const [status, setStatus] = useState<AlertFilter>('active')
  const [departmentId, setDepartmentId] = useState('')
  const [sound, setSound] = useState(false)

  const alerts = useResource(
    (signal) => loadAlerts({ status, department_id: departmentId }, signal),
    `alerts:${status}:${departmentId}`,
    { refreshMs: REFRESH_MS, enabled: canView },
  )
  const departments = useResource((signal) => facilityApi.departments(signal), 'departments', {
    enabled: canView,
  })
  const health = useResource(() => healthApi.liveness(), 'health', { enabled: stationView })

  useNewAlertBeep(alerts.state.status === 'ready' ? alerts.state.data.items : null, sound)
  const announcement = useNewAlertAnnouncement(
    alerts.state.status === 'ready' ? alerts.state.data.items : null,
  )
  useInertAppChrome(stationView)

  const data = alerts.state.status === 'ready' ? alerts.state.data : null
  const now = alerts.state.status === 'ready' ? alerts.state.updatedAt.getTime() : 0
  // In the full-screen station view the shell's demo banner is covered, so repeat it.
  const showDemo = stationView && !(health.state.status === 'ready' && !health.state.data.demo_mode)

  const content = (
    <div className="space-y-5">
      <PageHeader
        title={stationView ? `Alert Station · ${me?.clinic.name ?? ''}` : 'Safety alerts'}
        documentTitle={stationView ? 'Alert Station' : 'Safety alerts'}
        description={`Refreshes every 5 seconds.${
          alerts.state.status === 'ready'
            ? ` Last updated ${formatTime(alerts.state.updatedAt.toISOString(), timeZone)}.`
            : ''
        }`}
        actions={
          canView ? (
            <>
              <Button variant="secondary" aria-pressed={sound} onClick={() => setSound((on) => !on)}>
                <span aria-hidden="true">{sound ? '🔔' : '🔕'}</span>
                Sound for new alerts: {sound ? 'On' : 'Off'}
              </Button>
              <Button variant="secondary" onClick={() => setStationView((on) => !on)}>
                {stationView ? 'Exit full screen' : 'Full-screen station view'}
              </Button>
            </>
          ) : undefined
        }
      />

      {/* New alerts are spoken by screen readers too, not only beeped (WCAG 4.1.3). */}
      <p role="status" className="sr-only">
        {announcement}
      </p>

      {showDemo && (
        <p role="status" className="rounded-md bg-warn-bg px-3 py-1.5 text-center text-sm font-semibold text-warn-fg">
          DEMO MODE — SYNTHETIC DATA — NOT FOR CLINICAL USE
        </p>
      )}

      <Notice tone="info">{FALLBACK}</Notice>

      {!canView && (
        <div role="alert" className="rounded-card border border-border bg-surface-raised p-4 text-sm">
          <p className="font-semibold">You do not have access to safety alerts</p>
          <p className="mt-1 text-ink-muted">
            Alerts are shown to clinicians, Facility Admins and staff with the Alert Responder
            permission. Ask your Facility Admin if you should respond to alerts.
          </p>
        </div>
      )}

      {canView && (
        <>
          {data?.summary && data.summary.responders_online === 0 && (
            <div role="alert" className="rounded-card bg-danger-bg p-3 text-sm text-danger-fg">
              <span aria-hidden="true">▲ </span>
              <strong>No Alert Responder is signed in.</strong> Safety alerts will not reach anyone
              on duty. Follow the hospital&apos;s manual escalation procedure.
            </div>
          )}
          {!canAct && (
            <p className="text-sm text-ink-muted">
              You can view alerts. Responding needs the clinician role or the Alert Responder
              permission.
            </p>
          )}
          <div className="grid gap-3 sm:grid-cols-2 lg:max-w-2xl">
            <Field label="Show">
              {(props) => (
                <select
                  {...props}
                  className={inputClass}
                  value={status}
                  onChange={(e) => setStatus(e.target.value as AlertFilter)}
                >
                  {Object.entries(FILTERS).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              )}
            </Field>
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

          {alerts.state.status === 'loading' && <LoadingState label="Loading alerts…" />}
          {alerts.state.status === 'error' && (
            <LoadError error={alerts.state.error} onRetry={alerts.retry} action="view safety alerts" />
          )}
          {alerts.state.status === 'ready' && (
            <StaleNotice
              error={alerts.state.refreshError}
              updatedAt={alerts.state.updatedAt}
              timeZone={timeZone}
            />
          )}
          {data && data.items.length === 0 && (
            <EmptyState title={status === 'resolved' ? 'No resolved alerts to show' : 'No active alerts recorded'}>
              Alerts only cover answers given in MediDesk and alerts raised by staff. Keep watching
              the waiting area. {FALLBACK}
            </EmptyState>
          )}
          {data && data.items.length > 0 && (
            <ul className={`grid gap-4 ${stationView ? 'xl:grid-cols-2' : ''}`} aria-label="Alerts">
              {data.items.map((alert) => (
                <li key={alert.id}>
                  <AlertCard
                    alert={alert}
                    canAct={canAct}
                    timeZone={timeZone}
                    large={stationView}
                    now={now}
                    onChanged={() => void alerts.refresh()}
                    showVisitLink={!me?.session.alert_station}
                  />
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  )

  if (!stationView) return content
  return (
    <div className="fixed inset-0 z-40 overflow-y-auto bg-surface px-4 py-6 sm:px-8">{content}</div>
  )
}

/** Text for the screen-reader status line when new open alerts arrive since the last refresh. */
function useNewAlertAnnouncement(items: AlertItem[] | null): string {
  const seen = useRef<Set<string> | null>(null)
  const [message, setMessage] = useState('')
  useEffect(() => {
    if (!items) return
    const open = items.filter((a) => a.status === 'open')
    const previous = seen.current
    seen.current = new Set(open.map((a) => a.id))
    if (!previous) return
    const fresh = open.filter((a) => !previous.has(a.id)).length
    if (fresh > 0) {
      const at = new Date().toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })
      setMessage(`${fresh} new safety ${fresh === 1 ? 'alert' : 'alerts'} at ${at}.`)
    }
  }, [items])
  return message
}

/**
 * The full-screen station view covers the staff header and navigation. Make them inert while it
 * is shown so keyboard focus cannot land on hidden links behind it (WCAG 2.4.11, 2.4.3).
 */
function useInertAppChrome(active: boolean) {
  useEffect(() => {
    if (!active) return
    const chrome = Array.from(document.querySelectorAll<HTMLElement>('[data-app-chrome]'))
    for (const el of chrome) el.inert = true
    return () => {
      for (const el of chrome) el.inert = false
    }
  }, [active])
}

/** Beep once when an alert id appears that was not in the previous list (only if sound is on). */
function useNewAlertBeep(items: AlertItem[] | null, enabled: boolean) {
  const seen = useRef<Set<string> | null>(null)
  useEffect(() => {
    if (!items) return
    const ids = new Set(items.filter((a) => a.status !== 'resolved').map((a) => a.id))
    const previous = seen.current
    seen.current = ids
    if (!previous || !enabled) return
    for (const id of ids) {
      if (!previous.has(id)) {
        beep()
        return
      }
    }
  }, [items, enabled])
}
