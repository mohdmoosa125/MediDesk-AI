import { Link, useParams } from 'react-router'
import { Card, LoadingState, PageHeader } from '../../components/ui'
import { LoadError } from '../dashboard/shared/ErrorView'
import { useResource } from '../dashboard/shared/resource'
import { CareTeamChat } from '../messages/CareTeamChat'
import { encountersApi } from './api'
import { IntakePanel } from './IntakePanel'
import { RaiseAlertForm } from './RaiseAlertForm'
import { StatusActions } from './StatusActions'
import { ConsentAndReport, OpenAlerts, StatusHistory, VisitSummary } from './VisitPanels'

export function EncounterPage() {
  const { encounterId = '' } = useParams()
  const visit = useResource(
    (signal) => encountersApi.get(encounterId, signal),
    `encounter:${encounterId}`,
  )

  if (visit.state.status === 'loading') return <LoadingState label="Loading visit…" />
  if (visit.state.status === 'error') {
    return (
      <div className="space-y-4">
        <PageHeader title="Visit" />
        <LoadError error={visit.state.error} onRetry={visit.retry} action="view visits" />
        <Link to="/queue" className="text-sm font-medium text-brand-700 underline">
          Back to the OPD queue
        </Link>
      </div>
    )
  }

  const encounter = visit.state.data
  return (
    <div className="space-y-6">
      <PageHeader
        title={`Token ${encounter.token_number} · ${encounter.patient.full_name}`}
        // Tab titles end up in browser history: never put the patient's name there.
        documentTitle={`Visit ${encounter.token_number}`}
        description={`${encounter.department.name} · ${encounter.patient.patient_number}`}
        actions={
          <Link
            to="/queue"
            className="rounded-md border border-border bg-surface-raised px-3.5 py-2 text-sm font-medium hover:bg-surface"
          >
            Back to queue
          </Link>
        }
      />
      <div className="grid gap-6 lg:grid-cols-[3fr_2fr]">
        <div className="space-y-6">
          <IntakePanel encounter={encounter} onChanged={visit.setData} />
          <StatusActions
            encounter={encounter}
            onChanged={visit.setData}
            onStale={() => void visit.refresh()}
          />
          <StatusHistory encounter={encounter} />
        </div>
        <div className="space-y-6">
          <VisitSummary encounter={encounter} />
          <Card title="Safety alerts">
            <div className="space-y-4">
              <OpenAlerts encounter={encounter} />
              <RaiseAlertForm encounterId={encounter.id} onRaised={() => void visit.refresh()} />
            </div>
          </Card>
          <ConsentAndReport encounter={encounter} />
          <Card title="Care team">
            <CareTeamChat encounterId={encounter.id} compact />
          </Card>
        </div>
      </div>
    </div>
  )
}
