import { useState } from 'react'
import type { FormEvent } from 'react'
import { Button, Notice } from '../../components/ui'
import { useAuth } from '../auth/auth'
import { ActionError } from '../dashboard/shared/ErrorView'
import { errorCode, fieldErrors } from '../dashboard/shared/errors'
import { useAction } from '../dashboard/shared/resource'
import { patientsApi } from './api'
import type { PatientInput, PatientOut } from './api'
import { PatientFields } from './PatientFields'
import { toPatientInput, validatePatient } from './validation'
import type { PatientFormErrors, PatientFormValues } from './validation'

function toValues(patient: PatientOut): PatientFormValues {
  return {
    full_name: patient.full_name,
    birth_year: String(patient.birth_year),
    sex: patient.sex,
    preferred_language: patient.preferred_language,
    uhid: patient.uhid ?? '',
    mobile: patient.mobile ?? '',
  }
}

export function EditPatientForm({
  patient,
  onSaved,
  onCancel,
}: {
  patient: PatientOut
  onSaved: (patient: PatientOut) => void
  onCancel: () => void
}) {
  const { me } = useAuth()
  const [values, setValues] = useState(() => toValues(patient))
  const [errors, setErrors] = useState<PatientFormErrors>({})
  const action = useAction()

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault()
    const found = validatePatient(values)
    setErrors(found)
    if (Object.keys(found).length > 0) return
    const next = toPatientInput(values)
    const original = toPatientInput(toValues(patient))
    const changed: Partial<PatientInput> = {}
    for (const key of Object.keys(next) as (keyof PatientInput)[]) {
      if (next[key] !== original[key]) Object.assign(changed, { [key]: next[key] })
    }
    if (Object.keys(changed).length === 0) {
      onCancel()
      return
    }
    const result = await action.run(() => patientsApi.update(patient.id, changed))
    if (result.ok) onSaved(result.value)
  }

  const code = errorCode(action.error)
  const languages = Array.from(
    new Set([...(me?.clinic.supported_languages ?? ['en', 'hi']), patient.preferred_language]),
  )

  return (
    <form noValidate onSubmit={(e) => void onSubmit(e)} className="space-y-4" aria-label="Edit patient details">
      <PatientFields
        values={values}
        languages={languages}
        errors={{
          ...fieldErrors(action.error),
          ...errors,
          ...(code === 'uhid_in_use' ? { uhid: 'This UHID is already used by another patient.' } : {}),
        }}
        onChange={setValues}
      />
      {code === 'uhid_in_use' ? (
        <Notice tone="warn">
          <span aria-hidden="true">⚠ </span>This UHID already belongs to another patient in this
          Facility. Check it with the patient.
        </Notice>
      ) : (
        <ActionError error={action.error} action="edit patient details" />
      )}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" loading={action.pending}>
          Save changes
        </Button>
        <Button variant="secondary" onClick={onCancel} disabled={action.pending}>
          Cancel
        </Button>
      </div>
    </form>
  )
}
