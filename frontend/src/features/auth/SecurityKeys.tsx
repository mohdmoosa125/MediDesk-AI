/**
 * "Security keys and passkeys" section of My security: list, add (password → browser prompt),
 * remove (password). Passwords and credentials live in this component's state only.
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { StatusBadge } from '../../components/StatusBadge'
import { Button, Card, ErrorBanner, Field, inputClass } from '../../components/ui'
import { ApiError, errorMessage } from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import { useAuth } from './auth'
import { currentUser } from './mfa'
import {
  createKeyCredential,
  keyErrorMessage,
  nextKeyName,
  WEBAUTHN_COPY,
  webauthnApi,
  webauthnSupport,
} from './webauthn'
import type { KeyContext, SecurityKey } from './webauthn'

const MAX_KEYS = 5

async function fetchKeys(): Promise<{ items: SecurityKey[] } | { error: string }> {
  try {
    return { items: (await webauthnApi.list()).items }
  } catch (err) {
    return { error: errorMessage(err) }
  }
}

type Mode ={ kind: 'idle' } | { kind: 'add' } | { kind: 'remove'; key: SecurityKey }

export function SecurityKeysCard({
  onChanged,
  onDone,
}: {
  /** A key was added or removed: refresh the signed-in user (methods, enrolment). */
  onChanged: () => Promise<void>
  onDone: (message: string | null) => void
}) {
  const { me, reload } = useAuth()
  const timeZone = me?.clinic.timezone ?? 'Asia/Kolkata'
  const support = webauthnSupport()
  const [keys, setKeys] = useState<SecurityKey[] | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [mode, setMode] = useState<Mode>({ kind: 'idle' })
  const [password, setPassword] = useState('')
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const firstField = useRef<HTMLInputElement>(null)

  const load = useCallback(async () => {
    const next = await fetchKeys()
    if ('items' in next) {
      setKeys(next.items)
      setLoadError(null)
    } else {
      setLoadError(next.error)
    }
  }, [])

  useEffect(() => {
    let active = true
    void fetchKeys().then((next) => {
      if (!active) return
      if ('items' in next) setKeys(next.items)
      else setLoadError(next.error)
    })
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    if (mode.kind !== 'idle') firstField.current?.focus()
  }, [mode])

  function reset(next: Mode = { kind: 'idle' }) {
    setMode(next)
    setPassword('')
    setName('')
    setError(null)
  }

  /** Show a plain message, unless the session itself has gone (then back to sign-in). */
  async function explain(err: unknown, context: KeyContext) {
    if (err instanceof ApiError && [400, 401, 403, 422].includes(err.status)) {
      const still = await currentUser().catch(() => undefined)
      if (still === null) {
        reset()
        await reload()
        return
      }
    }
    setError(keyErrorMessage(err, context))
  }

  async function add(event: FormEvent) {
    event.preventDefault()
    if (busy || !password || !name.trim()) return
    setBusy(true)
    setError(null)
    let stage: KeyContext = 'register'
    try {
      const credential = await createKeyCredential(password)
      setPassword('')
      stage = 'register_save'
      const saved = await webauthnApi.registerVerify(credential, name.trim())
      reset()
      onDone(
        `“${saved.name || name.trim()}” was added. You can use it the next time you sign in or approve a report.`,
      )
      await Promise.all([load(), onChanged()])
    } catch (err) {
      setPassword('')
      await explain(err, stage)
    } finally {
      setBusy(false)
    }
  }

  async function remove(event: FormEvent) {
    event.preventDefault()
    if (busy || !password || mode.kind !== 'remove') return
    setBusy(true)
    setError(null)
    try {
      await webauthnApi.remove(mode.key.id, password)
      const removedName = mode.key.name
      reset()
      onDone(`“${removedName}” was removed. It can no longer be used to sign in.`)
      await Promise.all([load(), onChanged()])
    } catch (err) {
      setPassword('')
      await explain(err, 'remove')
    } finally {
      setBusy(false)
    }
  }

  const count = keys?.length ?? 0
  const full = count >= MAX_KEYS

  return (
    <Card
      title="Security keys and passkeys"
      actions={
        keys && (
          <StatusBadge tone={count > 0 ? 'ok' : 'neutral'}>
            {count === 0 ? 'None added' : count === 1 ? '1 key' : `${count} keys`}
          </StatusBadge>
        )
      }
    >
      <div className="space-y-3 text-sm">
        <p>
          A security key (a small USB or NFC key) or a passkey (your phone or computer’s screen
          lock) is the safest second step: it cannot be copied by a fake website. You can use it
          instead of the 6-digit code.
        </p>

        {support !== 'supported' && (
          <p className="text-warn-fg">
            {support === 'insecure' ? WEBAUTHN_COPY.insecure : WEBAUTHN_COPY.unsupported}
          </p>
        )}

        {error && <ErrorBanner title="Not completed" message={error} />}
        {loadError && <ErrorBanner title="Could not load your keys" message={loadError} />}

        {keys === null && !loadError && (
          <p role="status" className="text-ink-muted">
            Loading your keys…
          </p>
        )}

        {keys && keys.length > 0 && (
          <ul aria-label="Your security keys" className="divide-y divide-border rounded-md border border-border">
            {keys.map((key) => (
              <li key={key.id} className="space-y-2 p-3">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="font-medium break-words">{key.name}</p>
                    <p className="text-xs text-ink-muted">
                      Added {formatDateTime(key.created_at, timeZone)} ·{' '}
                      {key.last_used_at
                        ? `Last used ${formatDateTime(key.last_used_at, timeZone)}`
                        : 'Not used yet'}
                    </p>
                  </div>
                  {!(mode.kind === 'remove' && mode.key.id === key.id) && (
                    <Button
                      variant="secondary"
                      disabled={busy}
                      onClick={() => {
                        onDone(null)
                        reset({ kind: 'remove', key })
                      }}
                    >
                      <span className="sr-only">{`Remove ${key.name}`}</span>
                      <span aria-hidden="true">Remove…</span>
                    </Button>
                  )}
                </div>
                {mode.kind === 'remove' && mode.key.id === key.id && (
                  <form onSubmit={(e) => void remove(e)} className="space-y-2" noValidate>
                    <Field label={`Your password, to remove “${key.name}”`} required>
                      {(props) => (
                        <input
                          {...props}
                          ref={firstField}
                          type="password"
                          autoComplete="current-password"
                          className={inputClass}
                          value={password}
                          onChange={(e) => setPassword(e.target.value)}
                        />
                      )}
                    </Field>
                    <div className="flex gap-2">
                      <Button type="submit" variant="danger" loading={busy} disabled={!password}>
                        Remove key
                      </Button>
                      <Button variant="ghost" onClick={() => reset()}>
                        Cancel
                      </Button>
                    </div>
                  </form>
                )}
              </li>
            ))}
          </ul>
        )}

        {mode.kind === 'add' ? (
          <form onSubmit={(e) => void add(e)} className="space-y-3" noValidate>
            <Field label="Your password" required hint="Confirms it is you before adding a key.">
              {(props) => (
                <input
                  {...props}
                  ref={firstField}
                  type="password"
                  autoComplete="current-password"
                  className={inputClass}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              )}
            </Field>
            <Field
              label="Name for this key"
              required
              hint="So you can tell your keys apart, for example “Blue USB key” or “My phone”."
            >
              {(props) => (
                <input
                  {...props}
                  className={inputClass}
                  maxLength={64}
                  autoComplete="off"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                />
              )}
            </Field>
            <p className="text-ink-muted">
              After you continue, your browser asks you to touch your key or unlock your phone or
              computer.
            </p>
            <div className="flex gap-2">
              <Button type="submit" loading={busy} disabled={!password || !name.trim()}>
                Continue
              </Button>
              <Button variant="ghost" onClick={() => reset()} disabled={busy}>
                Cancel
              </Button>
            </div>
          </form>
        ) : (
          <div className="space-y-1">
            <Button
              variant="secondary"
              disabled={busy || support !== 'supported' || full || keys === null}
              onClick={() => {
                onDone(null)
                reset({ kind: 'add' })
                setName(nextKeyName(keys ?? []))
              }}
            >
              Add a security key or passkey
            </Button>
            {full && (
              <p className="text-xs text-ink-muted">
                You can have up to {MAX_KEYS} keys. Remove one to add another.
              </p>
            )}
          </div>
        )}
      </div>
    </Card>
  )
}
