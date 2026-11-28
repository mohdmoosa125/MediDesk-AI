import type { ReactNode } from 'react'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { Button, Card, LoadingState, PageHeader } from '../../components/ui'
import { formatDateTime } from '../../lib/format'
import { LanguageLabel } from '../admin/LanguageLabel'
import { useAuth } from '../auth/auth'
import { LoadError } from '../dashboard/shared/ErrorView'
import { useResource, useTimeZone } from '../dashboard/shared/resource'
import { SEX_LABELS, patientsApi } from './api'
import type { PatientOut } from './api'
import { EditPatientForm } from './EditPatientForm'
import { NewVisitForm } from './NewVisitForm'
import { VisitTimeline } from './VisitTimeline'

export function PatientProfilePage() {
  const { patientId = '' } = useParams()
  const { hasRole } = useAuth()
  const canEdit = hasRole('facility_admin', 'registration_staff')
  const patient = useResource((signal) => patientsApi.get(patientId, signal), `patient:${patientId}`)
  const [editing, setEditing] = useState(false)
  const [startingVisit, setStartingVisit] = useState(false)

  if (patient.state.status === 'loading') return <LoadingState label="Loading patient…" />
  if (patient.state.status === 'error') {
    return (
      <div className="space-y-4">
        <PageHeader title="Patient" />
        <LoadError error={patient.state.error} onRetry={patient.retry} action="view patients" />
        <Link to="/patients" className="text-sm font-medium text-brand-700 underline">
          Back to patient search
        </Link>
      </div>
    )
  }

  const data = patient.state.data
  return (
    <div className="space-y-6">
      <PageHeader
        title={data.full_name}
        // Tab titles end up in browser history: never put the patient's name there.
        documentTitle="Patient profile"
        description={`Patient number ${data.patient_number}`}
        actions={
          canEdit && !startingVisit ? (
            <Button onClick={() => setStartingVisit(true)}>New visit</Button>
          ) : undefined
        }
      />
      {startingVisit && (
        <NewVisitForm patientId={data.id} onCancel={() => setStartingVisit(false)} />
      )}
      <Card
        title="Details"
        actions={
          canEdit && !editing ? (
            <Button variant="secondary" onClick={() => setEditing(true)}>
              Edit details
            </Button>
          ) : undefined
        }
      >
        {editing ? (
          <EditPatientForm
            patient={data}
            onCancel={() => setEditing(false)}
            onSaved={(saved) => {
              // Keep the visit list if the update response leaves it out.
              patient.setData({ ...saved, encounters: saved.encounters ?? data.encounters })
              setEditing(false)
            }}
          />
        ) : (
          <PatientDetails patient={data} />
        )}
      </Card>
      <VisitTimeline encounters={data.encounters} />
    </div>
  )
}

function PatientDetails({ patient }: { patient: PatientOut }) {
  const timeZone = useTimeZone()
  const rows: [string, ReactNode][] = [
    ['Patient number', patient.patient_number],
    ['Year of birth', String(patient.birth_year)],
    ['Sex', SEX_LABELS[patient.sex] ?? patient.sex],
    ['Preferred language', <LanguageLabel key="language" code={patient.preferred_language} />],
    ['UHID', patient.uhid ?? '—'],
    ['Mobile', patient.mobile ?? '—'],
    ['Registered', formatDateTime(patient.created_at, timeZone)],
  ]
  return (
    <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
      {rows.map(([label, value]) => (
        <div key={label}>
          <dt className="text-ink-muted">{label}</dt>
          <dd className="font-medium">{value}</dd>
        </div>
      ))}
    </dl>
  )
}
