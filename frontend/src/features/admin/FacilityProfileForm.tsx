import { useState } from 'react'
import type { FormEvent } from 'react'
import { Button, Card, Field, Notice, inputClass } from '../../components/ui'
import { ActionError } from '../dashboard/shared/ErrorView'
import { fieldErrors } from '../dashboard/shared/errors'
import { useAction } from '../dashboard/shared/resource'
import { LANGUAGE_NAMES, facilityApi } from './api'
import { LanguageLabel } from './LanguageLabel'
import type { Facility, FacilityUpdate } from './api'

const REQUIRED_LANGUAGES = ['en', 'hi']

function isValidTimeZone(zone: string): boolean {
  try {
    new Intl.DateTimeFormat('en', { timeZone: zone })
    return true
  } catch {
    return false
  }
}

export function FacilityProfileForm({
  facility,
  onSaved,
}: {
  facility: Facility
  onSaved: (facility: Facility) => void
}) {
  const [values, setValues] = useState({
    name: facility.name,
    address: facility.address ?? '',
    contact_line: facility.contact_line ?? '',
    report_footer: facility.report_footer ?? '',
    kiosk_timeout_seconds: String(facility.kiosk_timeout_seconds),
    timezone: facility.timezone,
  })
  const [languages, setLanguages] = useState(facility.supported_languages)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [saved, setSaved] = useState(false)
  const action = useAction()

  const set = (name: keyof typeof values) => (value: string) => {
    setSaved(false)
    setValues({ ...values, [name]: value })
  }

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault()
    const found: Record<string, string> = {}
    if (!values.name.trim()) found.name = 'Enter the Facility name.'
    const timeout = Number(values.kiosk_timeout_seconds)
    if (!Number.isInteger(timeout) || timeout < 30 || timeout > 600)
      found.kiosk_timeout_seconds = 'Enter a whole number of seconds between 30 and 600.'
    if (!isValidTimeZone(values.timezone.trim()))
      found.timezone = 'Enter a valid time zone name, for example Asia/Kolkata.'
    setErrors(found)
    if (Object.keys(found).length > 0) return
    const body: FacilityUpdate = {
      name: values.name.trim(),
      address: values.address.trim(),
      contact_line: values.contact_line.trim(),
      report_footer: values.report_footer.trim(),
      kiosk_timeout_seconds: timeout,
      timezone: values.timezone.trim(),
      supported_languages: languages,
    }
    const result = await action.run(() => facilityApi.update(body))
    if (result.ok) {
      setSaved(true)
      onSaved(result.value)
    }
  }

  const shown = { ...fieldErrors(action.error), ...errors }
  const text = (name: keyof typeof values, label: string, hint?: string, required = false) => (
    <Field label={label} hint={hint} required={required} error={shown[name]}>
      {(props) => (
        <input
          {...props}
          className={inputClass}
          value={values[name]}
          onChange={(e) => set(name)(e.target.value)}
        />
      )}
    </Field>
  )

  return (
    <Card title="Facility profile">
      <form noValidate onSubmit={(e) => void onSubmit(e)} className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          {text('name', 'Facility name', undefined, true)}
          {text('timezone', 'Time zone', 'IANA name, for example Asia/Kolkata', true)}
          {text('address', 'Address')}
          {text('contact_line', 'Contact line', 'Shown to patients, e.g. help desk number')}
          {text('report_footer', 'Report footer', 'Printed at the bottom of approved report PDFs')}
          {text('kiosk_timeout_seconds', 'Kiosk idle timeout (seconds)', 'Between 30 and 600', true)}
        </div>
        <fieldset className="space-y-2">
          <legend className="text-sm font-medium">Languages offered to patients</legend>
          <div className="flex flex-wrap gap-x-6 gap-y-2">
            {Object.keys(LANGUAGE_NAMES).map((code) => {
              const required = REQUIRED_LANGUAGES.includes(code)
              return (
                <label key={code} className="inline-flex min-h-6 items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    disabled={required}
                    checked={required || languages.includes(code)}
                    onChange={(e) => {
                      setSaved(false)
                      setLanguages(
                        e.target.checked
                          ? [...languages.filter((l) => l !== code), code]
                          : languages.filter((l) => l !== code),
                      )
                    }}
                  />
                  <LanguageLabel code={code} />
                  {required && <span className="text-xs text-ink-muted">(always)</span>}
                </label>
              )
            })}
          </div>
          <p className="text-xs text-ink-muted">
            Questionnaires and safety instructions need text in every language offered.
          </p>
        </fieldset>
        <ActionError error={action.error} action="change Facility settings" />
        {saved && (
          <div role="status">
            <Notice tone="ok">
              <span aria-hidden="true">✓ </span>Facility profile saved.
            </Notice>
          </div>
        )}
        <Button type="submit" loading={action.pending}>
          Save profile
        </Button>
      </form>
    </Card>
  )
}
