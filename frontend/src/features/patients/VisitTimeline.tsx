import { Link } from 'react-router'
import { Card, EmptyState } from '../../components/ui'
import { formatDate } from '../../lib/format'
import { reportPdfUrl } from '../encounters/api'
import { EncounterStatusBadge, ReportStatusBadge } from '../encounters/StatusBadges'
import type { PatientEncounter } from './api'

/** Visits, newest first. The PDF link is offered only for approved reports. */
export function VisitTimeline({ encounters }: { encounters: PatientEncounter[] }) {
  return (
    <Card title="Visits">
      {encounters.length === 0 ? (
        <EmptyState title="No visits yet">Start a new visit to issue an intake code.</EmptyState>
      ) : (
        <ol className="space-y-3">
          {encounters.map((visit) => (
            <li
              key={visit.id}
              className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border p-3"
            >
              <div className="space-y-1">
                <p className="text-sm font-medium">
                  {formatDate(visit.visit_date)} · {visit.department_name} · Token{' '}
                  {visit.token_number}
                </p>
                <div className="flex flex-wrap items-center gap-2">
                  <EncounterStatusBadge status={visit.status} />
                  <ReportStatusBadge status={visit.report_status} />
                </div>
              </div>
              <div className="flex flex-wrap gap-2 text-sm">
                <Link
                  to={`/encounters/${visit.id}`}
                  className="rounded-md border border-border px-3 py-1.5 font-medium hover:bg-surface"
                >
                  Open visit
                  <span className="sr-only">
                    {' '}
                    of {formatDate(visit.visit_date)}, token {visit.token_number}
                  </span>
                </Link>
                {visit.report_status === 'approved' && visit.report_id && (
                  <a
                    href={reportPdfUrl(visit.report_id)}
                    target="_blank"
                    rel="noopener"
                    className="rounded-md bg-brand-600 px-3 py-1.5 font-medium text-white hover:bg-brand-700"
                  >
                    Download PDF
                    <span className="sr-only"> of the approved report, token {visit.token_number}</span>
                  </a>
                )}
              </div>
            </li>
          ))}
        </ol>
      )}
    </Card>
  )
}
