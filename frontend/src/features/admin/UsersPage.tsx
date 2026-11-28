import { useState } from 'react'
import type { FormEvent } from 'react'
import { Button, Card, EmptyState, Field, inputClass, LoadingState, Notice, PageHeader, TableScroll } from '../../components/ui'
import { StatusBadge } from '../../components/StatusBadge'
import { ROLE_LABELS, useAuth } from '../auth/auth'
import { Dialog } from '../dashboard/shared/Dialog'
import { Pager } from '../dashboard/shared/Pager'
import { ActionError, LoadError } from '../dashboard/shared/ErrorView'
import { useAction, useResource } from '../dashboard/shared/resource'
import { facilityApi, usersApi } from './api'
import type { Department, UserOut } from './api'
import { UserForm } from './UserForm'
import { passwordProblem } from './validation'

async function loadUsers(page: number, signal: AbortSignal) {
  const [users, departments] = await Promise.all([
    usersApi.list(page, signal),
    facilityApi.departments(signal),
  ])
  return {
    users: users.items,
    total: users.total,
    page: users.page,
    pageSize: users.page_size,
    departments: departments.items,
  }
}

type Mode = { kind: 'none' } | { kind: 'create' } | { kind: 'edit'; user: UserOut } | { kind: 'reset'; user: UserOut } | { kind: 'active'; user: UserOut } | { kind: 'mfa'; user: UserOut } | { kind: 'unlock'; user: UserOut }

export function UsersPage() {
  const [page, setPage] = useState(1)
  const data = useResource((signal) => loadUsers(page, signal), `users:${page}`)
  const [mode, setMode] = useState<Mode>({ kind: 'none' })
  const [notice, setNotice] = useState<string | null>(null)

  const done = (message: string) => {
    setMode({ kind: 'none' })
    setNotice(message)
    void data.refresh()
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Users"
        description="Staff accounts for this Facility. Each person needs their own account."
        actions={
          mode.kind !== 'create' ? (
            <Button
              onClick={() => {
                setNotice(null)
                setMode({ kind: 'create' })
              }}
            >
              Add user
            </Button>
          ) : undefined
        }
      />
      {notice && (
        <div role="status">
          <Notice tone="ok">
            <span aria-hidden="true">✓ </span>
            {notice}
          </Notice>
        </div>
      )}
      {data.state.status === 'loading' && <LoadingState label="Loading users…" />}
      {data.state.status === 'error' && (
        <LoadError error={data.state.error} onRetry={data.retry} action="manage users" />
      )}
      {data.state.status === 'ready' && (
        <>
          {mode.kind === 'create' && (
            <Card title="Add user">
              <UserForm
                departments={data.state.data.departments}
                onCancel={() => setMode({ kind: 'none' })}
                onSaved={(user) => done(`Account ${user.username} created. They must change the temporary password at first sign-in.`)}
              />
            </Card>
          )}
          {data.state.data.users.length === 0 ? (
            <EmptyState title="No users yet">Add the first staff account.</EmptyState>
          ) : (
            <UsersTable
              users={data.state.data.users}
              departments={data.state.data.departments}
              onEdit={(user) => setMode({ kind: 'edit', user })}
              onReset={(user) => setMode({ kind: 'reset', user })}
              onToggleActive={(user) => setMode({ kind: 'active', user })}
              onResetMfa={(user) => setMode({ kind: 'mfa', user })}
              onUnlock={(user) => setMode({ kind: 'unlock', user })}
            />
          )}
          <Pager
            page={data.state.data.page}
            pageSize={data.state.data.pageSize}
            total={data.state.data.total}
            label="User pages"
            onPage={setPage}
          />
          {mode.kind === 'edit' && (
            <Dialog title={`Edit ${mode.user.full_name}`} onClose={() => setMode({ kind: 'none' })} wide>
              <UserForm
                user={mode.user}
                departments={data.state.data.departments}
                onCancel={() => setMode({ kind: 'none' })}
                onSaved={(user) => done(`Changes to ${user.username} saved.`)}
              />
            </Dialog>
          )}
          {mode.kind === 'reset' && (
            <ResetPasswordDialog
              user={mode.user}
              onClose={() => setMode({ kind: 'none' })}
              onDone={(user) => done(`Password for ${user.username} reset. Their sessions were signed out.`)}
            />
          )}
          {mode.kind === 'mfa' && (
            <ResetMfaDialog
              user={mode.user}
              onClose={() => setMode({ kind: 'none' })}
              onDone={(user) =>
                done(`Two-step sign-in for ${user.username} was reset and they were signed out everywhere.`)
              }
            />
          )}
          {mode.kind === 'unlock' && (
            <UnlockDialog
              user={mode.user}
              onClose={() => setMode({ kind: 'none' })}
              onDone={(user) => done(`${user.username} can sign in again.`)}
            />
          )}
          {mode.kind === 'active' && (
            <ActiveDialog
              user={mode.user}
              onClose={() => setMode({ kind: 'none' })}
              onDone={(user) =>
                done(user.is_active ? `${user.username} reactivated.` : `${user.username} deactivated and signed out.`)
              }
            />
          )}
        </>
      )}
    </div>
  )
}

function UsersTable({
  users,
  departments,
  onEdit,
  onReset,
  onToggleActive,
  onResetMfa,
  onUnlock,
}: {
  users: UserOut[]
  departments: Department[]
  onEdit: (user: UserOut) => void
  onReset: (user: UserOut) => void
  onToggleActive: (user: UserOut) => void
  onResetMfa: (user: UserOut) => void
  onUnlock: (user: UserOut) => void
}) {
  const { me } = useAuth()
  const departmentName = (id: string) => departments.find((d) => d.id === id)?.name ?? 'Unknown'
  return (
    <TableScroll label="Staff accounts" className="rounded-card border border-border bg-surface-raised shadow-card">
      <table className="w-full min-w-[60rem] text-left text-sm">
        <caption className="sr-only">Staff accounts</caption>
        <thead className="border-b border-border bg-surface text-xs text-ink-muted uppercase">
          <tr>
            <th scope="col" className="px-3 py-2">Name</th>
            <th scope="col" className="px-3 py-2">Roles and permissions</th>
            <th scope="col" className="px-3 py-2">Departments</th>
            <th scope="col" className="px-3 py-2">Status</th>
            <th scope="col" className="px-3 py-2">Two-step sign-in</th>
            <th scope="col" className="px-3 py-2">Actions</th>
          </tr>
        </thead>
        <tbody>
          {users.map((user) => {
            const self = user.id === me?.id
            return (
              <tr key={user.id} className="border-b border-border align-top last:border-0">
                <td className="px-3 py-2">
                  <p className="font-medium">{user.full_name}</p>
                  <p className="text-xs text-ink-muted">{user.username}{self ? ' (you)' : ''}</p>
                </td>
                <td className="px-3 py-2">
                  <p>{user.roles.map((r) => ROLE_LABELS[r] ?? r).join(', ')}</p>
                  {user.permissions.length > 0 && (
                    <p className="text-xs text-ink-muted">
                      {user.permissions.map((p) => (p === 'alert_responder' ? 'Alert Responder' : 'Clinician Approver')).join(', ')}
                    </p>
                  )}
                </td>
                <td className="px-3 py-2">
                  {user.department_ids.length ? user.department_ids.map(departmentName).join(', ') : 'All'}
                </td>
                <td className="px-3 py-2">
                  <div className="flex flex-col items-start gap-1">
                    {user.is_active ? (
                      <StatusBadge tone="ok"><span aria-hidden="true">●</span>Active</StatusBadge>
                    ) : (
                      <StatusBadge tone="neutral"><span aria-hidden="true">○</span>Deactivated</StatusBadge>
                    )}
                    {user.must_change_password && (
                      <StatusBadge tone="warn"><span aria-hidden="true">!</span>Must change password</StatusBadge>
                    )}
                  </div>
                </td>
                <td className="px-3 py-2">
                  {user.mfa_enabled ? (
                    <StatusBadge tone="ok"><span aria-hidden="true">●</span>On</StatusBadge>
                  ) : (
                    <StatusBadge tone="neutral"><span aria-hidden="true">○</span>Off</StatusBadge>
                  )}
                </td>
                <td className="px-3 py-2">
                  <div className="flex flex-wrap gap-1">
                    <Button variant="secondary" onClick={() => onEdit(user)} aria-label={`Edit ${user.username}`}>
                      Edit
                    </Button>
                    <Button variant="secondary" onClick={() => onReset(user)} aria-label={`Reset password for ${user.username}`}>
                      Reset password
                    </Button>
                    {!self && user.mfa_enabled && (
                      <Button
                        variant="secondary"
                        onClick={() => onResetMfa(user)}
                        aria-label={`Reset two-step sign-in for ${user.username}`}
                      >
                        Reset two-step sign-in
                      </Button>
                    )}
                    {!self && user.is_active && (
                      <Button
                        variant="secondary"
                        onClick={() => onUnlock(user)}
                        aria-label={`Unlock sign-in for ${user.username}`}
                      >
                        Unlock sign-in
                      </Button>
                    )}
                    {!self && (
                      <Button
                        variant={user.is_active ? 'ghost' : 'secondary'}
                        onClick={() => onToggleActive(user)}
                        aria-label={`${user.is_active ? 'Deactivate' : 'Reactivate'} ${user.username}`}
                      >
                        {user.is_active ? 'Deactivate' : 'Reactivate'}
                      </Button>
                    )}
                  </div>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </TableScroll>
  )
}

function ResetPasswordDialog({
  user,
  onClose,
  onDone,
}: {
  user: UserOut
  onClose: () => void
  onDone: (user: UserOut) => void
}) {
  const [password, setPassword] = useState('')
  const [problem, setProblem] = useState<string | null>(null)
  const action = useAction()

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault()
    const found = passwordProblem(password)
    setProblem(found)
    if (found) return
    const result = await action.run(() => usersApi.resetPassword(user.id, password))
    if (result.ok) onDone(result.value)
  }

  return (
    <Dialog title={`Reset password for ${user.username}`} onClose={onClose}>
      <form noValidate onSubmit={(e) => void onSubmit(e)} className="space-y-4">
        <p className="text-sm text-ink-muted">
          The user is signed out everywhere and must choose a new password at next sign-in.
        </p>
        <Field label="New temporary password" required error={problem} hint="At least 10 characters with upper- and lower-case letters and a number.">
          {(props) => (
            <input
              {...props}
              type="password"
              autoComplete="new-password"
              className={inputClass}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          )}
        </Field>
        <ActionError error={action.error} action="reset passwords" />
        <div className="flex flex-wrap gap-2">
          <Button type="submit" loading={action.pending}>Reset password</Button>
          <Button variant="secondary" disabled={action.pending} onClick={onClose}>Cancel</Button>
        </div>
      </form>
    </Dialog>
  )
}

function ActiveDialog({
  user,
  onClose,
  onDone,
}: {
  user: UserOut
  onClose: () => void
  onDone: (user: UserOut) => void
}) {
  const action = useAction()
  const deactivate = user.is_active
  return (
    <Dialog title={`${deactivate ? 'Deactivate' : 'Reactivate'} ${user.username}?`} onClose={onClose}>
      <p className="text-sm">
        {deactivate
          ? 'They will be signed out at once and cannot sign in until reactivated. Their past work stays in the record.'
          : 'They will be able to sign in again with their current password.'}
      </p>
      <div className="mt-3">
        <ActionError error={action.error} action="manage users" />
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button
          variant={deactivate ? 'danger' : 'primary'}
          loading={action.pending}
          onClick={async () => {
            const result = await action.run(() => usersApi.update(user.id, { is_active: !deactivate }))
            if (result.ok) onDone(result.value)
          }}
        >
          {deactivate ? 'Deactivate' : 'Reactivate'}
        </Button>
        <Button variant="secondary" disabled={action.pending} onClick={onClose}>Cancel</Button>
      </div>
    </Dialog>
  )
}

/** Clears someone's authenticator app and recovery codes (e.g. lost phone). Never for yourself. */
function ResetMfaDialog({
  user,
  onClose,
  onDone,
}: {
  user: UserOut
  onClose: () => void
  onDone: (user: UserOut) => void
}) {
  const action = useAction()
  return (
    <Dialog title={`Reset two-step sign-in for ${user.username}?`} onClose={onClose}>
      <div className="space-y-3 text-sm">
        <p>
          This removes {user.full_name}'s authenticator app, recovery codes and security keys or passkeys, and signs them out
          everywhere. If two-step sign-in is required for them, they must set it up again at their
          next sign-in.
        </p>
        <Notice tone="warn">
          Only do this after confirming the person's identity in person or by a trusted call, for
          example when their phone was lost or replaced.
        </Notice>
        <ActionError error={action.error} action="reset two-step sign-in" />
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button
          variant="danger"
          loading={action.pending}
          onClick={async () => {
            const result = await action.run(() => usersApi.resetMfa(user.id))
            if (result.ok) onDone(user)
          }}
        >
          Reset two-step sign-in
        </Button>
        <Button variant="secondary" disabled={action.pending} onClick={onClose}>Cancel</Button>
      </div>
    </Dialog>
  )
}

/** Ends a sign-in lockout after too many wrong passwords or codes. Never for yourself. */
function UnlockDialog({
  user,
  onClose,
  onDone,
}: {
  user: UserOut
  onClose: () => void
  onDone: (user: UserOut) => void
}) {
  const action = useAction()
  return (
    <Dialog title={`Unlock sign-in for ${user.username}?`} onClose={onClose}>
      <div className="space-y-3 text-sm">
        <p>
          Earlier wrong passwords and codes for {user.full_name} stop counting, so they can sign in
          again straight away. Their password and two-step sign-in do not change.
        </p>
        <Notice tone="warn">
          Only do this after confirming it was really them who was locked out. Repeated lockouts can
          mean someone is guessing the password — tell the technical administrator.
        </Notice>
        <ActionError error={action.error} action="unlock sign-in" />
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button
          loading={action.pending}
          onClick={async () => {
            const result = await action.run(() => usersApi.unlock(user.id))
            if (result.ok) onDone(user)
          }}
        >
          Unlock sign-in
        </Button>
        <Button variant="secondary" disabled={action.pending} onClick={onClose}>Cancel</Button>
      </div>
    </Dialog>
  )
}
