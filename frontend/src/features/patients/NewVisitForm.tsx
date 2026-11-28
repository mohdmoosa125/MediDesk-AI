import { useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { Button, Card, Field, LoadingState, Notice, inputClass } from '../../components/ui'
import { facilityApi, usersApi } from '../admin/api'
import type { Clinician, Department } from '../admin/api'
import { ActionError, LoadError } from '../dashboard/shared/ErrorView'
import { errorCode } from '../dashboard/shared/errors'
import { useAction, useResource } from '../dashboard/shared/resource'
import { encountersApi } from '../encounters/api'

async function loadOptions(signal: AbortSignal) {
  const [departments, clinicians] = await Promise.all([
    facilityApi.departments(signal),
    usersApi.clinicians(signal),
  ])
  return { departments: departments.items, clinicians: clinicians.items }
}

/** Start a visit: department + optional clinician + optional manual token → visit page. */
export function NewVisitForm({ patientId, onCancel }: { patientId: string; onCancel: () => void }) {
  const navigate = useNavigate()
  const options = useResource(loadOptions, 'visit-options')
  const [departmentId, setDepartmentId] = useState('')
  const [clinicianId, setClinicianId] = useState('')
  const [token, setToken] = useState('')
  const [departmentError, setDepartmentError] = useState<string | null>(null)
  const action = useAction()

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault()
    if (!departmentId) {
      setDepartmentError('Choose a department.')
      return
    }
    setDepartmentError(null)
    const result = await action.run(() =>
      encountersApi.create({
        patient_id: patientId,
        department_id: departmentId,
        ...(clinicianId ? { assigned_clinician_id: clinicianId } : {}),
        ...(token.trim() ? { token_number: token.trim() } : {}),
      }),
    )
    if (result.ok) navigate(`/encounters/${result.value.id}`)
  }

  return (
    <Card title="New visit">
      {options.state.status === 'loading' && <LoadingState label="Loading departments…" />}
      {options.state.status === 'error' && (
        <LoadError error={options.state.error} onRetry={options.retry} action="start visits" />
      )}
      {options.state.status === 'ready' && (
        <VisitFields
          departments={options.state.data.departments}
          clinicians={options.state.data.clinicians}
          departmentId={departmentId}
          clinicianId={clinicianId}
          token={token}
          departmentError={departmentError}
          onDepartment={(id) => {
            setDepartmentId(id)
            setClinicianId('')
          }}
          onClinician={setClinicianId}
          onToken={setToken}
          onSubmit={onSubmit}
          onCancel={onCancel}
          pending={action.pending}
          error={action.error}
        />
      )}
    </Card>
  )
}

function VisitFields(props: {
  departments: Department[]
  clinicians: Clinician[]
  departmentId: string
  clinicianId: string
  token: string
  departmentError: string | null
  onDepartment: (id: string) => void
  onClinician: (id: string) => void
  onToken: (value: string) => void
  onSubmit: (event: FormEvent) => Promise<void>
  onCancel: () => void
  pending: boolean
  error: unknown
}) {
  const active = props.departments.filter((d) => d.is_active)
  const clinicians = props.clinicians.filter(
    (c) => c.department_ids.length === 0 || c.department_ids.includes(props.departmentId),
  )
  const code = errorCode(props.error)

  if (active.length === 0) {
    return (
      <Notice tone="warn">
        No active departments are set up yet. A Facility Admin can add departments under Facility.
      </Notice>
    )
  }

  return (
    <form noValidate onSubmit={(e) => void props.onSubmit(e)} className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-3">
        <Field
          label="Department"
          required
          error={props.departmentError}
          hint="Departments without a published questionnaire cannot start visits yet."
        >
          {(fieldProps) => (
            <select
              {...fieldProps}
              className={inputClass}
              value={props.departmentId}
              onChange={(e) => props.onDepartment(e.target.value)}
            >
              <option value="">Choose…</option>
              {active.map((d) => (
                <option key={d.id} value={d.id} disabled={!d.published_version_id}>
                  {d.name}
                  {d.published_version_id ? '' : ' (no published questionnaire)'}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Clinician (optional)">
          {(fieldProps) => (
            <select
              {...fieldProps}
              className={inputClass}
              value={props.clinicianId}
              onChange={(e) => props.onClinician(e.target.value)}
            >
              <option value="">Not assigned</option>
              {clinicians.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.full_name}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Token (optional)" hint="Leave empty to number automatically">
          {(fieldProps) => (
            <input
              {...fieldProps}
              className={inputClass}
              autoComplete="off"
              value={props.token}
              onChange={(e) => props.onToken(e.target.value)}
            />
          )}
        </Field>
      </div>
      {code === 'no_published_questionnaire' ? (
        <Notice tone="warn">
          <span aria-hidden="true">⚠ </span>This department has no published questionnaire yet,
          so a visit cannot start. Ask a Facility Admin to publish one.
        </Notice>
      ) : (
        <ActionError error={props.error} action="start visits" />
      )}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" loading={props.pending}>
          Start visit
        </Button>
        <Button variant="secondary" disabled={props.pending} onClick={props.onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  )
}
