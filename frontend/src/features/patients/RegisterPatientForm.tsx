import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { Button, Card, Notice } from '../../components/ui'
import { ApiError } from '../../lib/api'
import { useAuth } from '../auth/auth'
import { Dialog } from '../dashboard/shared/Dialog'
import { ActionError } from '../dashboard/shared/ErrorView'
import { errorCode, fieldErrors } from '../dashboard/shared/errors'
import { useAction } from '../dashboard/shared/resource'
import { patientsApi } from './api'
import type { DuplicateCandidate } from './api'
import { PatientFields } from './PatientFields'
import { EMPTY_PATIENT, toPatientInput, validatePatient } from './validation'
import type { PatientFormErrors, PatientFormValues } from './validation'

function candidatesFrom(error: unknown): DuplicateCandidate[] {
  if (!(error instanceof ApiError) || !error.details) return []
  return error.details
    .filter((d) => typeof d.id === 'string' && typeof d.patient_number === 'string')
    .map((d) => d as unknown as DuplicateCandidate)
}

export function RegisterPatientForm({ onCancel }: { onCancel: () => void }) {
  const { me } = useAuth()
  const navigate = useNavigate()
  const languages = me?.clinic.supported_languages ?? ['en', 'hi']
  const [values, setValues] = useState<PatientFormValues>(EMPTY_PATIENT)
  const [errors, setErrors] = useState<PatientFormErrors>({})
  const action = useAction()
  const confirmAction = useAction()

  const create = async (confirm: boolean) => {
    const target = confirm ? confirmAction : action
    const result = await target.run(() =>
      patientsApi.create({ ...toPatientInput(values), confirm_not_duplicate: confirm }),
    )
    if (result.ok) navigate(`/patients/${result.value.id}`)
  }

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault()
    const found = validatePatient(values)
    setErrors(found)
    if (Object.keys(found).length > 0) return
    await create(false)
  }

  // The latest create error decides what to show: duplicate dialog, UHID in use, field errors.
  const lastError = action.error
  const code = errorCode(lastError)
  const duplicates = code === 'possible_duplicate' ? candidatesFrom(lastError) : []
  const uhidOwner = code === 'uhid_in_use' ? (candidatesFrom(lastError)[0] ?? null) : null
  const shownErrors: PatientFormErrors = {
    ...fieldErrors(lastError),
    ...errors,
    ...(code === 'uhid_in_use' ? { uhid: 'This UHID is already used by another patient.' } : {}),
  }

  const closeDuplicates = () => {
    action.clearError()
    confirmAction.clearError()
  }

  return (
    <Card title="Register patient">
      <form noValidate onSubmit={(e) => void onSubmit(e)} className="space-y-4">
        <PatientFields
          values={values}
          errors={shownErrors}
          languages={languages}
          onChange={setValues}
        />
        {code === 'uhid_in_use' && (
          <Notice tone="warn">
            <span aria-hidden="true">⚠ </span>
            This UHID already belongs to a patient in this Facility
            {uhidOwner ? ` (${uhidOwner.patient_number})` : ''}. Check the UHID, or open the
            existing record.{' '}
            {uhidOwner && (
              <Link className="font-medium underline" to={`/patients/${uhidOwner.id}`}>
                Open patient {uhidOwner.patient_number}
              </Link>
            )}
          </Notice>
        )}
        {!!lastError && code !== 'uhid_in_use' && code !== 'possible_duplicate' && (
          <ActionError error={lastError} action="register patients" />
        )}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" loading={action.pending}>
            Register patient
          </Button>
          <Button variant="secondary" onClick={onCancel} disabled={action.pending}>
            Cancel
          </Button>
        </div>
      </form>

      {duplicates.length > 0 && (
        <Dialog title="Possible duplicate patient" onClose={closeDuplicates} wide>
          <p className="text-sm text-ink-muted">
            These existing records look similar (same mobile, or same name and year of birth).
            Check with the patient before creating a new record. Records are never merged
            automatically.
          </p>
          <ul className="mt-4 space-y-2">
            {duplicates.map((candidate) => (
              <li
                key={candidate.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border p-3"
              >
                <div className="text-sm">
                  <p className="font-medium">{candidate.full_name ?? 'Existing patient'}</p>
                  <p className="text-ink-muted">
                    {candidate.patient_number}
                    {candidate.birth_year ? ` · Born ${candidate.birth_year}` : ''}
                    {candidate.uhid ? ` · UHID ${candidate.uhid}` : ''}
                  </p>
                </div>
                <Button
                  variant="secondary"
                  disabled={confirmAction.pending}
                  onClick={() => navigate(`/patients/${candidate.id}`)}
                  aria-label={`Use existing patient ${candidate.patient_number}`}
                >
                  Use existing
                </Button>
              </li>
            ))}
          </ul>
          <div className="mt-4 space-y-3">
            <ActionError error={confirmAction.error} action="register patients" />
            <div className="flex flex-wrap gap-2">
              <Button loading={confirmAction.pending} onClick={() => void create(true)}>
                Create new — different person
              </Button>
              <Button variant="ghost" disabled={confirmAction.pending} onClick={closeDuplicates}>
                Go back to the form
              </Button>
            </div>
          </div>
        </Dialog>
      )}
    </Card>
  )
}
