import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { Card } from '../../components/ui'
import { StatusBadge } from '../../components/StatusBadge'
import { ENCOUNTER_STATUS_LABELS, formatDate, formatDateTime } from '../../lib/format'
import { LanguageLabel } from '../admin/LanguageLabel'
import { useAuth } from '../auth/auth'
import { useTimeZone } from '../dashboard/shared/resource'
import { SEX_LABELS } from '../patients/api'
import { reportPdfUrl } from './api'
import type { EncounterDetail } from './api'
import { EncounterStatusBadge, ReportStatusBadge } from './StatusBadges'

export function VisitSummary({ encounter }: { encounter: EncounterDetail }) {
  const p = encounter.patient
  const rows: [string, ReactNode][] = [
    ['Patient number', p.patient_number],
    ['Year of birth', String(p.birth_year)],
    ['Sex', SEX_LABELS[p.sex as keyof typeof SEX_LABELS] ?? p.sex],
    ['UHID', p.uhid ?? '—'],
    ['Language', <LanguageLabel key="language" code={p.preferred_language} />],
    ['Visit date', formatDate(encounter.visit_date)],
    ['Department', encounter.department.name],
    ['Clinician', encounter.assigned_clinician?.full_name ?? 'Not assigned'],
  ]
  return (
    <Card
      title="Visit"
      actions={<EncounterStatusBadge status={encounter.status} />}
    >
      <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
        {rows.map(([label, value]) => (
          <div key={label}>
            <dt className="text-ink-muted">{label}</dt>
            <dd className="font-medium">{value}</dd>
          </div>
        ))}
      </dl>
      <Link
        to={`/patients/${p.id}`}
        className="mt-4 inline-flex min-h-6 items-center text-sm font-medium text-brand-700 underline"
      >
        Open patient profile
      </Link>
    </Card>
  )
}

/** Consent and report status. PDF links only for approved reports; review link for clinicians. */
export function ConsentAndReport({ encounter }: { encounter: EncounterDetail }) {
  const { hasRole } = useAuth()
  const timeZone = useTimeZone()
  const consent = encounter.consent
  const report = encounter.report
  return (
    <Card title="Consent and report">
      <dl className="space-y-4 text-sm">
        <div>
          <dt className="text-ink-muted">Privacy consent</dt>
          <dd className="mt-1 flex flex-wrap items-center gap-2">
            {!consent && <span className="font-medium">Not recorded yet</span>}
            {consent?.decision === 'accepted' && (
              <StatusBadge tone="ok">
                <span aria-hidden="true">✓</span>Accepted
              </StatusBadge>
            )}
            {consent?.decision === 'declined' && (
              <StatusBadge tone="neutral">
                <span aria-hidden="true">✕</span>Declined — use manual intake
              </StatusBadge>
            )}
            {consent && (
              <span className="text-xs text-ink-muted">
                {formatDateTime(consent.created_at, timeZone)}
              </span>
            )}
          </dd>
        </div>
        <div>
          <dt className="text-ink-muted">Intake report</dt>
          <dd className="mt-1 flex flex-wrap items-center gap-2">
            <ReportStatusBadge status={report?.status} />
            {report && hasRole('clinician') && (
              <Link
                to={`/review/${encounter.id}`}
                className="rounded-md border border-border px-3 py-1.5 font-medium hover:bg-surface"
              >
                Open review
              </Link>
            )}
            {report?.status === 'approved' && (
              <>
                <a
                  href={reportPdfUrl(report.id)}
                  target="_blank"
                  rel="noopener"
                  className="rounded-md bg-brand-600 px-3 py-1.5 font-medium text-white hover:bg-brand-700"
                >
                  Open PDF
                </a>
                <a
                  href={reportPdfUrl(report.id, true)}
                  className="rounded-md border border-border px-3 py-1.5 font-medium hover:bg-surface"
                >
                  Download PDF
                </a>
              </>
            )}
          </dd>
        </div>
      </dl>
    </Card>
  )
}

export function StatusHistory({ encounter }: { encounter: EncounterDetail }) {
  const timeZone = useTimeZone()
  const items = encounter.status_history
  return (
    <Card title="Status history">
      {items.length === 0 ? (
        <p className="text-sm text-ink-muted">No changes recorded.</p>
      ) : (
        <ol className="space-y-3 border-l-2 border-border pl-4 text-sm">
          {items.map((item, index) => (
            <li key={`${item.created_at}-${index}`}>
              <p className="font-medium">
                {item.from_status
                  ? `${ENCOUNTER_STATUS_LABELS[item.from_status] ?? item.from_status} → `
                  : ''}
                {ENCOUNTER_STATUS_LABELS[item.to_status] ?? item.to_status}
              </p>
              <p className="text-xs text-ink-muted">
                {formatDateTime(item.created_at, timeZone)} ·{' '}
                {item.actor_name ??
                  (item.actor_type === 'patient'
                    ? 'Patient'
                    : item.actor_type === 'system'
                      ? 'System'
                      : 'Staff')}
              </p>
              {item.reason && <p className="mt-0.5 text-ink-muted">Reason: {item.reason}</p>}
            </li>
          ))}
        </ol>
      )}
    </Card>
  )
}

export function OpenAlerts({ encounter }: { encounter: EncounterDetail }) {
  const timeZone = useTimeZone()
  if (encounter.open_alerts.length === 0) {
    return <p className="text-sm text-ink-muted">No open safety alerts for this visit.</p>
  }
  return (
    <ul className="space-y-2">
      {encounter.open_alerts.map((alert) => (
        <li
          key={alert.id}
          className="rounded-md border border-danger-fg/30 bg-danger-bg p-3 text-sm text-danger-fg"
        >
          <p className="font-semibold">
            <span aria-hidden="true">▲ </span>
            {alert.kind === 'manual' ? 'Manual alert' : (alert.rule_name ?? 'Safety rule alert')} —{' '}
            <span className="capitalize">{alert.status}</span>
          </p>
          {alert.reason && <p className="mt-0.5">{alert.reason}</p>}
          <p className="mt-0.5 text-xs">Raised {formatDateTime(alert.created_at, timeZone)}</p>
        </li>
      ))}
      <li>
        <Link to="/alerts" className="text-sm font-medium text-brand-700 underline">
          Go to the Alerts page
        </Link>
      </li>
    </ul>
  )
}
