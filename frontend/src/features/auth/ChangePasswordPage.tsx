import { useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { Button, ErrorBanner, Field, inputClass, Notice } from '../../components/ui'
import { useDocumentTitle } from '../../components/useDocumentTitle'
import { api, errorMessage } from '../../lib/api'
import { useAuth } from './auth'
import type { Me } from './auth'

export function ChangePasswordPage() {
  useDocumentTitle('Change your password')
  const { me, setMe } = useAuth()
  const navigate = useNavigate()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const mismatch = confirm.length > 0 && next !== confirm

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault()
    if (busy || mismatch) return
    setBusy(true)
    setError(null)
    try {
      const updated = await api.post<Me>('/auth/change-password', {
        current_password: current,
        new_password: next,
      })
      setMe(updated)
      navigate('/', { replace: true })
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mx-auto max-w-md">
      <h1 className="text-2xl font-semibold tracking-tight">Change your password</h1>
      {me?.must_change_password && (
        <div className="mt-3">
          <Notice tone="warn">You are using a temporary password. Choose your own to continue.</Notice>
        </div>
      )}
      <form
        onSubmit={(e) => void onSubmit(e)}
        className="mt-4 space-y-4 rounded-card border border-border bg-surface-raised p-6 shadow-card"
        noValidate
      >
        {error && <ErrorBanner title="Password not changed" message={error} />}
        <Field label="Current password" required>
          {(props) => (
            <input
              {...props}
              type="password"
              autoComplete="current-password"
              className={inputClass}
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
            />
          )}
        </Field>
        <Field
          label="New password"
          required
          hint="At least 10 characters, with upper-case and lower-case letters and a number."
        >
          {(props) => (
            <input
              {...props}
              type="password"
              autoComplete="new-password"
              className={inputClass}
              value={next}
              onChange={(e) => setNext(e.target.value)}
            />
          )}
        </Field>
        <Field
          label="Confirm new password"
          required
          error={mismatch ? 'The two passwords do not match.' : null}
        >
          {(props) => (
            <input
              {...props}
              type="password"
              autoComplete="new-password"
              className={inputClass}
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
            />
          )}
        </Field>
        <Button type="submit" loading={busy} disabled={!current || !next || mismatch || !confirm}>
          Change password
        </Button>
      </form>
    </div>
  )
}
