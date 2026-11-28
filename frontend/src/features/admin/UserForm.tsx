import { useState } from 'react'
import type { FormEvent } from 'react'
import { Button, Field, inputClass } from '../../components/ui'
import { ROLE_LABELS } from '../auth/auth'
import type { Permission, Role } from '../auth/auth'
import { ActionError } from '../dashboard/shared/ErrorView'
import { fieldErrors } from '../dashboard/shared/errors'
import { useAction } from '../dashboard/shared/resource'
import { usersApi } from './api'
import type { Department, UserOut } from './api'
import { passwordProblem, usernameProblem } from './validation'

const ASSIGNABLE_ROLES: Role[] = ['facility_admin', 'registration_staff', 'clinician']

const PERMISSION_INFO: Record<Permission, { label: string; hint: string }> = {
  clinician_approver: {
    label: 'Clinician Approver',
    hint: 'Approves questionnaire versions and safety rules (clinicians only).',
  },
  alert_responder: {
    label: 'Alert Responder',
    hint: 'Receives and responds to safety alerts.',
  },
}

type Errors = Partial<Record<'username' | 'full_name' | 'roles' | 'temporary_password', string>>

/** Create a user (with a temporary password) or edit an existing user's roles and departments. */
export function UserForm({
  user,
  departments,
  onSaved,
  onCancel,
}: {
  user?: UserOut
  departments: Department[]
  onSaved: (user: UserOut) => void
  onCancel: () => void
}) {
  const editing = !!user
  const [username, setUsername] = useState(user?.username ?? '')
  const [fullName, setFullName] = useState(user?.full_name ?? '')
  const [roles, setRoles] = useState<Role[]>(user?.roles ?? [])
  const [permissions, setPermissions] = useState<Permission[]>(user?.permissions ?? [])
  const [departmentIds, setDepartmentIds] = useState<string[]>(user?.department_ids ?? [])
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState<Errors>({})
  const action = useAction()

  const toggle = <T,>(list: T[], value: T, on: boolean) =>
    on ? [...list.filter((v) => v !== value), value] : list.filter((v) => v !== value)

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault()
    const found: Errors = {}
    if (!editing) {
      const u = usernameProblem(username.trim())
      if (u) found.username = u
      const p = passwordProblem(password)
      if (p) found.temporary_password = p
    }
    if (fullName.trim().length < 2) found.full_name = 'Enter the full name.'
    if (roles.length === 0) found.roles = 'Choose at least one role.'
    setErrors(found)
    if (Object.keys(found).length > 0) return

    const result = await action.run(() =>
      user
        ? usersApi.update(user.id, {
            full_name: fullName.trim(),
            roles,
            permissions,
            department_ids: departmentIds,
          })
        : usersApi.create({
            username: username.trim(),
            full_name: fullName.trim(),
            roles,
            permissions,
            department_ids: departmentIds,
            temporary_password: password,
          }),
    )
    if (result.ok) onSaved(result.value)
  }

  const shown = { ...fieldErrors(action.error), ...errors }

  return (
    <form noValidate onSubmit={(e) => void onSubmit(e)} className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2">
        {!editing && (
          <Field label="Username" required error={shown.username} hint="Used to sign in">
            {(props) => (
              <input
                {...props}
                className={inputClass}
                autoComplete="off"
                value={username}
                onChange={(e) => setUsername(e.target.value.toLowerCase())}
              />
            )}
          </Field>
        )}
        <Field label="Full name" required error={shown.full_name}>
          {(props) => (
            <input
              {...props}
              className={inputClass}
              autoComplete="off"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
            />
          )}
        </Field>
        {!editing && (
          <Field
            label="Temporary password"
            required
            error={shown.temporary_password}
            hint="At least 10 characters with upper- and lower-case letters and a number. Give it to the user in person; they must change it when they first sign in."
          >
            {(props) => (
              <input
                {...props}
                type="password"
                className={inputClass}
                autoComplete="new-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            )}
          </Field>
        )}
      </div>

      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">
          Roles <span className="text-danger-fg" aria-hidden="true">*</span>
        </legend>
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          {ASSIGNABLE_ROLES.map((role) => (
            <label key={role} className="inline-flex min-h-6 items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={roles.includes(role)}
                onChange={(e) => setRoles(toggle(roles, role, e.target.checked))}
              />
              {ROLE_LABELS[role]}
            </label>
          ))}
        </div>
        {user?.roles.includes('technical_admin') && (
          <p className="text-xs text-ink-muted">
            This account also has the Technical Admin role, which is managed at installation and
            is kept unchanged.
          </p>
        )}
        {shown.roles && <p className="text-xs font-medium text-danger-fg">{shown.roles}</p>}
      </fieldset>

      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">Extra permissions</legend>
        {(Object.keys(PERMISSION_INFO) as Permission[]).map((permission) => (
          <label key={permission} className="flex min-h-6 items-start gap-2 text-sm">
            <input
              type="checkbox"
              className="mt-1"
              checked={permissions.includes(permission)}
              onChange={(e) => setPermissions(toggle(permissions, permission, e.target.checked))}
            />
            <span>
              {PERMISSION_INFO[permission].label}
              <span className="block text-xs text-ink-muted">{PERMISSION_INFO[permission].hint}</span>
            </span>
          </label>
        ))}
      </fieldset>

      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">Departments</legend>
        {departments.length === 0 ? (
          <p className="text-xs text-ink-muted">No departments set up yet.</p>
        ) : (
          <div className="flex flex-wrap gap-x-6 gap-y-2">
            {departments.map((d) => (
              <label key={d.id} className="inline-flex min-h-6 items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={departmentIds.includes(d.id)}
                  onChange={(e) => setDepartmentIds(toggle(departmentIds, d.id, e.target.checked))}
                />
                {d.name}
              </label>
            ))}
          </div>
        )}
        <p className="text-xs text-ink-muted">Clinicians see review work for these departments only. Leave empty for all.</p>
      </fieldset>

      <ActionError error={action.error} action="manage users" />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" loading={action.pending}>
          {editing ? 'Save changes' : 'Create user'}
        </Button>
        <Button variant="secondary" disabled={action.pending} onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  )
}
