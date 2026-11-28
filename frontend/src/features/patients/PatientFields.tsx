import { Field, inputClass } from '../../components/ui'
import { LANGUAGE_NAMES } from '../admin/api'
import { SEX_LABELS } from './api'
import type { PatientFormErrors, PatientFormValues } from './validation'

/** The patient detail inputs, shared by the register and edit forms. */
export function PatientFields({
  values,
  errors,
  languages,
  onChange,
}: {
  values: PatientFormValues
  errors: PatientFormErrors
  languages: string[]
  onChange: (next: PatientFormValues) => void
}) {
  const set = (name: keyof PatientFormValues) => (value: string) =>
    onChange({ ...values, [name]: value })

  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <div className="sm:col-span-2">
        <Field label="Full name" required error={errors.full_name}>
          {(props) => (
            <input
              {...props}
              className={inputClass}
              autoComplete="off"
              value={values.full_name}
              onChange={(e) => set('full_name')(e.target.value)}
            />
          )}
        </Field>
      </div>
      <Field label="Year of birth" required error={errors.birth_year} hint="For example 1985">
        {(props) => (
          <input
            {...props}
            className={inputClass}
            inputMode="numeric"
            maxLength={4}
            autoComplete="off"
            value={values.birth_year}
            onChange={(e) => set('birth_year')(e.target.value)}
          />
        )}
      </Field>
      <Field label="Sex" required error={errors.sex}>
        {(props) => (
          <select
            {...props}
            className={inputClass}
            value={values.sex}
            onChange={(e) => set('sex')(e.target.value)}
          >
            <option value="">Choose…</option>
            {Object.entries(SEX_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        )}
      </Field>
      <Field label="Preferred language" required error={errors.preferred_language}>
        {(props) => (
          <select
            {...props}
            className={inputClass}
            value={values.preferred_language}
            onChange={(e) => set('preferred_language')(e.target.value)}
          >
            {languages.map((code) => (
              <option key={code} value={code}>
                {LANGUAGE_NAMES[code] ?? code}
              </option>
            ))}
          </select>
        )}
      </Field>
      <Field label="UHID (optional)" error={errors.uhid} hint="Hospital ID, if the patient has one">
        {(props) => (
          <input
            {...props}
            className={inputClass}
            autoComplete="off"
            value={values.uhid}
            onChange={(e) => set('uhid')(e.target.value)}
          />
        )}
      </Field>
      <Field label="Mobile (optional)" error={errors.mobile} hint="10 digits">
        {(props) => (
          <input
            {...props}
            className={inputClass}
            inputMode="numeric"
            maxLength={10}
            autoComplete="off"
            value={values.mobile}
            onChange={(e) => set('mobile')(e.target.value)}
          />
        )}
      </Field>
    </div>
  )
}
