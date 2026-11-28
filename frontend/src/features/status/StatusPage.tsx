import { useCallback, useContext, useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { StatusBadge } from '../../components/StatusBadge'
import { useDocumentTitle } from '../../components/useDocumentTitle'
import type { Tone } from '../../components/StatusBadge'
import { ApiError, healthApi, type HealthResponse, type ReadinessResponse, inBackground } from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import { AuthContext } from '../auth/auth'
import { MANUAL_PROCEDURE_TEXT, STATUS_REFRESH_MS, statusApi } from './api'
import type { SystemStatus } from './api'

type State =
  | { kind: 'loading' }
  | { kind: 'error'; message: string; requestId?: string }
  | { kind: 'loaded'; health: HealthResponse; readiness: ReadinessResponse }

type DetailState =
  | { kind: 'off' }
  | { kind: 'loading' }
  | { kind: 'error'; message: string; requestId?: string }
  | { kind: 'loaded'; status: SystemStatus; refreshFailed: boolean }

async function fetchStatus(): Promise<State> {
  try {
    const health = await healthApi.liveness()
    let readiness: ReadinessResponse
    try {
      readiness = await healthApi.readiness()
    } catch (error) {
      // 503 is a valid readiness answer, not a failure of the page.
      if (error instanceof ApiError && error.status === 503) {
        readiness = { status: 'not_ready', checks: { database: 'unavailable' } }
      } else {
        throw error
      }
    }
    return { kind: 'loaded', health, readiness }
  } catch (error) {
    return {
      kind: 'error',
      message: error instanceof Error ? error.message : 'Something went wrong.',
      requestId: error instanceof ApiError ? error.requestId : undefined,
    }
  }
}

async function fetchDetail(): Promise<SystemStatus | { error: unknown }> {
  try {
    return await statusApi.detailed()
  } catch (error) {
    return { error }
  }
}

function nextDetail(previous: DetailState, result: SystemStatus | { error: unknown }): DetailState {
  if (!('error' in result)) return { kind: 'loaded', status: result, refreshFailed: false }
  // A failed background refresh keeps the last result on screen, flagged as out of date.
  if (previous.kind === 'loaded') return { ...previous, refreshFailed: true }
  const error = result.error
  return {
    kind: 'error',
    message: error instanceof Error ? error.message : 'Something went wrong.',
    requestId: error instanceof ApiError ? error.requestId : undefined,
  }
}

export function StatusPage() {
  useDocumentTitle('System status')
  // Read the session directly (not useAuth) so the page also renders outside the provider.
  const auth = useContext(AuthContext)
  const me = auth?.me ?? null
  const timeZone = me?.clinic.timezone ?? 'Asia/Kolkata'
  // The detailed status endpoint is limited to Facility and Technical Admins.
  const canSeeDetails =
    !!me && me.roles.some((role) => role === 'facility_admin' || role === 'technical_admin')

  const [state, setState] = useState<State>({ kind: 'loading' })
  const [detail, setDetail] = useState<DetailState>(
    canSeeDetails ? { kind: 'loading' } : { kind: 'off' },
  )

  useEffect(() => {
    let active = true
    const load = () => {
      void fetchStatus().then((next) => {
        if (active) setState(next)
      })
      if (canSeeDetails) {
        void fetchDetail().then((result) => {
          if (active) setDetail((previous) => nextDetail(previous, result))
        })
      }
    }
    load()
    // Refresh quietly every 30 s; the last result stays on screen meanwhile.
    const timer = window.setInterval(() => inBackground(load), STATUS_REFRESH_MS)
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [canSeeDetails])

  const recheck = useCallback(() => {
    setState({ kind: 'loading' })
    void fetchStatus().then(setState)
    if (canSeeDetails) {
      setDetail({ kind: 'loading' })
      void fetchDetail().then((result) => setDetail((previous) => nextDetail(previous, result)))
    }
  }, [canSeeDetails])

  const databaseDown =
    (state.kind === 'loaded' && state.readiness.checks.database !== 'ok') ||
    (detail.kind === 'loaded' && detail.status.database !== 'ok')
  const degraded =
    databaseDown || (detail.kind === 'loaded' && detail.status.overall !== 'ok')

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">System status</h1>
          <p className="mt-1 text-sm text-ink-muted">
            Live checks against the API, its database and background services. Refreshes every 30
            seconds. Nothing here is patient data.
          </p>
        </div>
        <button
          type="button"
          onClick={recheck}
          disabled={state.kind === 'loading'}
          className="rounded-md border border-border bg-surface-raised px-3 py-1.5 text-sm font-medium hover:bg-surface disabled:opacity-60"
        >
          {state.kind === 'loading' ? 'Checking…' : 'Re-check'}
        </button>
      </div>

      {degraded && (
        <section
          aria-label="Overall status"
          className="rounded-card border-2 border-danger-fg/40 bg-danger-bg p-4 text-sm text-danger-fg"
        >
          <p className="text-base font-semibold">
            <span aria-hidden="true">⚠ </span>Some services are not working normally
          </p>
          <p className="mt-1 font-medium">{MANUAL_PROCEDURE_TEXT}</p>
        </section>
      )}
      {!degraded && detail.kind === 'loaded' && state.kind === 'loaded' && (
        <section
          aria-label="Overall status"
          className="rounded-card border border-ok-fg/30 bg-ok-bg p-4 text-sm text-ok-fg"
        >
          <p className="font-semibold">
            <span aria-hidden="true">✓ </span>All services are working normally
          </p>
          <p className="mt-1 text-xs">Checked {formatDateTime(detail.status.checked_at, timeZone)}</p>
        </section>
      )}

      {state.kind === 'loading' && (
        <p role="status" className="text-sm text-ink-muted">
          Checking the API and database…
        </p>
      )}

      {state.kind === 'error' && (
        <div
          role="alert"
          className="rounded-card border border-danger-fg/30 bg-danger-bg p-4 text-sm text-danger-fg"
        >
          <p className="font-semibold">Status check failed</p>
          <p className="mt-1">{state.message}</p>
          {state.requestId && (
            <p className="mt-1 text-xs opacity-80">Reference: {state.requestId}</p>
          )}
          <p className="mt-1">{MANUAL_PROCEDURE_TEXT}</p>
          <button
            type="button"
            onClick={recheck}
            className="mt-3 rounded-md bg-danger-fg px-3 py-1.5 text-sm font-medium text-white"
          >
            Try again
          </button>
        </div>
      )}

      {state.kind === 'loaded' && (
        <dl className="grid gap-4 sm:grid-cols-2">
          <Check
            label="API"
            tone="ok"
            status="Running"
            detail={`${state.health.service} v${state.health.version}`}
          />
          <Check
            label="Database"
            tone={databaseDown ? 'danger' : 'ok'}
            status={databaseDown ? 'Unavailable' : 'Connected'}
            detail={
              databaseDown
                ? 'The API is up but cannot reach PostgreSQL. Start the database and re-check.'
                : 'PostgreSQL answered the readiness check.'
            }
          />
          <Check
            label="Mode"
            tone={state.health.demo_mode ? 'warn' : 'info'}
            status={state.health.demo_mode ? 'Demo' : 'Live'}
            detail={
              state.health.demo_mode
                ? 'Synthetic data only. Not for clinical use.'
                : 'Demo mode is off.'
            }
          />
        </dl>
      )}

      {detail.kind === 'loading' && (
        <p role="status" className="text-sm text-ink-muted">
          Checking AI drafting, speech-to-text and alert delivery…
        </p>
      )}
      {detail.kind === 'error' && (
        <div
          role="alert"
          className="rounded-card border border-danger-fg/30 bg-danger-bg p-4 text-sm text-danger-fg"
        >
          <p className="font-semibold">Could not load the detailed status</p>
          <p className="mt-1">{detail.message}</p>
          {detail.requestId && (
            <p className="mt-1 text-xs opacity-80">Reference: {detail.requestId}</p>
          )}
        </div>
      )}
      {detail.kind === 'loaded' && (
        <DetailSections status={detail.status} timeZone={timeZone} stale={detail.refreshFailed} />
      )}
    </div>
  )
}

function DetailSections({
  status,
  timeZone,
  stale,
}: {
  status: SystemStatus
  timeZone: string
  stale: boolean
}) {
  const { ai, stt, alerts, kiosk_interview: interview } = status
  const when = (iso: string | null | undefined, none = 'Never') =>
    iso ? formatDateTime(iso, timeZone) : none

  let aiTone: Tone = 'ok'
  let aiStatus = 'Working'
  if (ai.provider === 'disabled') {
    aiTone = 'neutral'
    aiStatus = 'Disabled'
  } else if (ai.worker.enabled && !ai.worker.healthy) {
    aiTone = 'danger'
    aiStatus = 'Worker not responding'
  } else if (ai.worker.failed_24h > 0) {
    aiTone = 'warn'
    aiStatus = 'Recent failures'
  }

  let sttTone: Tone = 'ok'
  let sttStatus = 'Available'
  if (stt.provider === 'disabled') {
    sttTone = 'neutral'
    sttStatus = 'Disabled'
  } else if (!stt.voice_enabled) {
    sttTone = 'neutral'
    sttStatus = 'Voice answers off'
  }

  const deliveryOk = alerts.delivery === 'ok'

  return (
    <div className="space-y-4">
      <p className="text-xs text-ink-muted">
        Detailed check at {formatDateTime(status.checked_at, timeZone)}
        {stale && ' — could not refresh, this may be out of date. Retrying automatically.'}
      </p>
      <div className="grid gap-4 lg:grid-cols-3">
        <Section
          title="AI drafting"
          tone={aiTone}
          status={aiStatus}
          note={
            ai.worker.enabled && !ai.worker.healthy
              ? 'New AI drafts are waiting. Clinicians still see the Basic Draft (answers as given).'
              : 'If AI drafting fails, clinicians see the Basic Draft (answers as given).'
          }
          rows={[
            ['Provider', ai.provider],
            ['Enabled for this Facility', ai.enabled_for_facility ? 'Yes' : 'No'],
            ['Last run', ai.last_run ? `${ai.last_run.outcome} · ${when(ai.last_run.at)}` : 'None yet'],
            ['Last failure', when(ai.last_failure_at)],
            [
              'Background worker',
              !ai.worker.enabled ? 'Off (AI runs during submit)' : ai.worker.healthy ? 'Healthy' : 'Not responding',
            ],
            ['Worker last seen', when(ai.worker.last_seen_at)],
            ['Drafts queued', String(ai.worker.queued)],
            ['Failed in last 24 hours', String(ai.worker.failed_24h)],
          ]}
        />
        <Section
          title="Speech-to-text"
          tone={sttTone}
          status={sttStatus}
          note="If speech-to-text fails, patients and staff type their answers instead."
          rows={[
            ['Provider', stt.provider],
            ['Voice answers for this Facility', stt.voice_enabled ? 'On' : 'Off'],
            ['Last failure', when(stt.last_failure_at)],
          ]}
        />
        <Section
          title="Alert delivery"
          tone={deliveryOk ? 'ok' : 'danger'}
          status={deliveryOk ? 'Delivering' : 'Degraded'}
          note={
            deliveryOk
              ? 'Safety alerts reach a signed-in Alert Responder.'
              : alerts.responders_online === 0
                ? 'No Alert Responder is signed in. Safety alerts will not reach anyone on duty.'
                : 'Some open alerts have waited more than 5 minutes without acknowledgement.'
          }
          rows={[
            ['Alert Responders signed in', String(alerts.responders_online)],
            ['Open alerts', String(alerts.open)],
            ['Unacknowledged over 5 minutes', String(alerts.unacknowledged_over_5min)],
          ]}
        />
        {interview && (
          <Section
            title="Kiosk interview"
            tone={interview.check === 'attention' ? 'warn' : interview.enabled ? 'ok' : 'neutral'}
            status={
              interview.check === 'attention'
                ? 'Fixed questions only'
                : interview.enabled
                  ? 'Working'
                  : 'Off'
            }
            note={
              interview.check === 'attention'
                ? `The kiosk will use the fixed questions only: ${interview.message ?? 'the AI interviewer cannot run.'}`
                : 'If the AI interviewer fails, the kiosk asks the fixed questions instead.'
            }
            rows={[
              ['Switched on for this Facility', interview.enabled ? 'Yes' : 'No'],
              ['Can run now', interview.can_run ? 'Yes' : 'No'],
            ]}
          />
        )}
      </div>
    </div>
  )
}

function Section({
  title,
  tone,
  status,
  note,
  rows,
}: {
  title: string
  tone: Tone
  status: string
  note: ReactNode
  rows: [string, string][]
}) {
  return (
    <section
      aria-label={title}
      className="rounded-card border border-border bg-surface-raised p-4 shadow-card"
    >
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold">{title}</h2>
        <StatusBadge tone={tone}>{status}</StatusBadge>
      </div>
      <p className="mt-2 text-xs text-ink-muted">{note}</p>
      <dl className="mt-3 space-y-1.5 text-sm">
        {rows.map(([label, value]) => (
          <div key={label} className="flex justify-between gap-3">
            <dt className="text-ink-muted">{label}</dt>
            <dd className="text-right font-medium">{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

function Check({
  label,
  tone,
  status,
  detail,
}: {
  label: string
  tone: 'ok' | 'warn' | 'danger' | 'info'
  status: string
  detail: string
}) {
  return (
    <div className="rounded-card border border-border bg-surface-raised p-4 shadow-card">
      <dt className="flex items-center justify-between text-sm font-semibold">
        {label}
        <StatusBadge tone={tone}>{status}</StatusBadge>
      </dt>
      <dd className="mt-2 text-sm text-ink-muted">{detail}</dd>
    </div>
  )
}
