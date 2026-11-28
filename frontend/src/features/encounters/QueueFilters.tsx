import { Field, inputClass } from '../../components/ui'
import { ENCOUNTER_STATUS_LABELS } from '../../lib/format'
import type { Department } from '../admin/api'
import { ACTIVE_STATUSES, ENCOUNTER_STATUSES } from './api'

export function QueueFilters({
  date,
  departmentId,
  status,
  departments,
  onChange,
}: {
  date: string
  departmentId: string
  status: string
  departments: Department[] | null
  onChange: (name: 'date' | 'department_id' | 'status', value: string) => void
}) {
  return (
    <div className="grid gap-3 sm:grid-cols-3">
      <Field label="Visit date">
        {(props) => (
          <input
            {...props}
            type="date"
            className={inputClass}
            value={date}
            onChange={(e) => e.target.value && onChange('date', e.target.value)}
          />
        )}
      </Field>
      <Field
        label="Department"
        hint={departments === null ? 'Department list could not be loaded.' : undefined}
      >
        {(props) => (
          <select
            {...props}
            className={inputClass}
            value={departmentId}
            onChange={(e) => onChange('department_id', e.target.value)}
          >
            <option value="">All departments</option>
            {(departments ?? []).map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
                {d.is_active ? '' : ' (inactive)'}
              </option>
            ))}
          </select>
        )}
      </Field>
      <Field label="Status">
        {(props) => (
          <select
            {...props}
            className={inputClass}
            value={status}
            onChange={(e) => onChange('status', e.target.value)}
          >
            <option value="">All statuses</option>
            <option value={ACTIVE_STATUSES}>Not yet reviewed (active)</option>
            {ENCOUNTER_STATUSES.map((s) => (
              <option key={s} value={s}>
                {ENCOUNTER_STATUS_LABELS[s]}
              </option>
            ))}
          </select>
        )}
      </Field>
    </div>
  )
}
