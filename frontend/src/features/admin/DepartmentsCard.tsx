import { useState } from 'react'
import type { FormEvent } from 'react'
import { Button, Card, EmptyState, Field, LoadingState, inputClass } from '../../components/ui'
import { StatusBadge } from '../../components/StatusBadge'
import { Dialog } from '../dashboard/shared/Dialog'
import { ActionError, LoadError } from '../dashboard/shared/ErrorView'
import { fieldErrors } from '../dashboard/shared/errors'
import { useAction, useResource } from '../dashboard/shared/resource'
import { facilityApi, questionnairesApi } from './api'
import type { Department, QuestionnaireSummary } from './api'

async function loadDepartments(signal: AbortSignal) {
  const [departments, questionnaires] = await Promise.all([
    facilityApi.departments(signal),
    questionnairesApi.list(signal),
  ])
  return { departments: departments.items, questionnaires: questionnaires.items }
}

export function DepartmentsCard() {
  const data = useResource(loadDepartments, 'departments-admin')
  const [adding, setAdding] = useState(false)
  const [editing, setEditing] = useState<Department | null>(null)

  return (
    <Card
      title="Departments"
      actions={
        !adding ? (
          <Button variant="secondary" onClick={() => setAdding(true)}>
            Add department
          </Button>
        ) : undefined
      }
    >
      {adding && (
        <div className="mb-4">
          <AddDepartmentForm
            onCancel={() => setAdding(false)}
            onSaved={() => {
              setAdding(false)
              void data.refresh()
            }}
          />
        </div>
      )}
      {data.state.status === 'loading' && <LoadingState label="Loading departments…" />}
      {data.state.status === 'error' && (
        <LoadError error={data.state.error} onRetry={data.retry} action="manage departments" />
      )}
      {data.state.status === 'ready' &&
        (data.state.data.departments.length === 0 ? (
          <EmptyState title="No departments yet">Add a department, then link a questionnaire to it.</EmptyState>
        ) : (
          <ul className="divide-y divide-border">
            {data.state.data.departments.map((d) => (
              <DepartmentRow
                key={d.id}
                department={d}
                questionnaires={data.state.status === 'ready' ? data.state.data.questionnaires : []}
                onEdit={() => setEditing(d)}
              />
            ))}
          </ul>
        ))}
      {editing && data.state.status === 'ready' && (
        <EditDepartmentDialog
          department={editing}
          questionnaires={data.state.data.questionnaires}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null)
            void data.refresh()
          }}
        />
      )}
    </Card>
  )
}

function DepartmentRow({
  department,
  questionnaires,
  onEdit,
}: {
  department: Department
  questionnaires: QuestionnaireSummary[]
  onEdit: () => void
}) {
  const questionnaire = questionnaires.find((q) => q.id === department.questionnaire_id)
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
      <div>
        <p className="font-medium">
          {department.name} <span className="text-ink-muted">({department.code})</span>
        </p>
        <p className="text-xs text-ink-muted">
          Questionnaire: {questionnaire?.name ?? 'None linked'} ·{' '}
          {department.published_version_id ? 'published version available' : 'no published version — visits cannot start'}
        </p>
      </div>
      <div className="flex items-center gap-2">
        {department.is_active ? (
          <StatusBadge tone="ok"><span aria-hidden="true">●</span>Active</StatusBadge>
        ) : (
          <StatusBadge tone="neutral"><span aria-hidden="true">○</span>Inactive</StatusBadge>
        )}
        <Button variant="secondary" onClick={onEdit} aria-label={`Edit department ${department.name}`}>
          Edit
        </Button>
      </div>
    </li>
  )
}

function AddDepartmentForm({ onCancel, onSaved }: { onCancel: () => void; onSaved: () => void }) {
  const [name, setName] = useState('')
  const [code, setCode] = useState('')
  const [errors, setErrors] = useState<Record<string, string>>({})
  const action = useAction()

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault()
    const found: Record<string, string> = {}
    if (!name.trim()) found.name = 'Enter a name.'
    if (!/^[A-Z]{1,4}$/.test(code)) found.code = 'Use 1–4 capital letters, e.g. GEN.'
    setErrors(found)
    if (Object.keys(found).length > 0) return
    const result = await action.run(() => facilityApi.createDepartment({ name: name.trim(), code }))
    if (result.ok) onSaved()
  }

  const shown = { ...fieldErrors(action.error), ...errors }
  return (
    <form noValidate onSubmit={(e) => void onSubmit(e)} className="space-y-3 rounded-md border border-border p-3" aria-label="Add department">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Department name" required error={shown.name}>
          {(props) => (
            <input {...props} className={inputClass} value={name} onChange={(e) => setName(e.target.value)} />
          )}
        </Field>
        <Field label="Code" required error={shown.code} hint="Used in token numbers, e.g. GEN-001">
          {(props) => (
            <input
              {...props}
              className={inputClass}
              maxLength={4}
              value={code}
              onChange={(e) => setCode(e.target.value.toUpperCase())}
            />
          )}
        </Field>
      </div>
      <ActionError error={action.error} action="manage departments" />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" loading={action.pending}>Add department</Button>
        <Button variant="secondary" disabled={action.pending} onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  )
}

function EditDepartmentDialog({
  department,
  questionnaires,
  onClose,
  onSaved,
}: {
  department: Department
  questionnaires: QuestionnaireSummary[]
  onClose: () => void
  onSaved: () => void
}) {
  const [name, setName] = useState(department.name)
  const [active, setActive] = useState(department.is_active)
  const [questionnaireId, setQuestionnaireId] = useState(department.questionnaire_id ?? '')
  const [nameError, setNameError] = useState<string | null>(null)
  const action = useAction()

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault()
    if (!name.trim()) {
      setNameError('Enter a name.')
      return
    }
    setNameError(null)
    const result = await action.run(() =>
      facilityApi.updateDepartment(department.id, {
        name: name.trim(),
        is_active: active,
        questionnaire_id: questionnaireId || null,
      }),
    )
    if (result.ok) onSaved()
  }

  return (
    <Dialog title={`Edit ${department.name}`} onClose={onClose}>
      <form noValidate onSubmit={(e) => void onSubmit(e)} className="space-y-4">
        <Field label="Department name" required error={nameError}>
          {(props) => (
            <input {...props} className={inputClass} value={name} onChange={(e) => setName(e.target.value)} />
          )}
        </Field>
        <Field label="Questionnaire" hint="New visits use the latest published version of this questionnaire.">
          {(props) => (
            <select
              {...props}
              className={inputClass}
              value={questionnaireId}
              onChange={(e) => setQuestionnaireId(e.target.value)}
            >
              <option value="">None</option>
              {questionnaires.map((q) => (
                <option key={q.id} value={q.id}>
                  {q.name}
                  {q.versions.some((v) => v.status === 'published') ? '' : ' (nothing published yet)'}
                </option>
              ))}
            </select>
          )}
        </Field>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} />
          Active (new visits can be started)
        </label>
        <ActionError error={action.error} action="manage departments" />
        <div className="flex flex-wrap gap-2">
          <Button type="submit" loading={action.pending}>Save department</Button>
          <Button variant="secondary" disabled={action.pending} onClick={onClose}>Cancel</Button>
        </div>
      </form>
    </Dialog>
  )
}
