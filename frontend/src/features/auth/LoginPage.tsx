import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router'
import { Button, ErrorBanner, Field, inputClass } from '../../components/ui'
import { useDocumentTitle } from '../../components/useDocumentTitle'
import { ApiError, errorMessage } from '../../lib/api'
import { mfaMethodsOf, mfaOf, useAuth } from './auth'
import type { Me, MfaMethod } from './auth'
import { DemoAccess } from './DemoAccess'
import { currentUser, isRecoveryCode, isTotp, MFA_COPY, mfaApi } from './mfa'
import { OneTimeCodeInput } from './OneTimeCodeInput'
import { keyErrorMessage, signInWithKey, WEBAUTHN_COPY, webauthnSupport } from './webauthn'

function landingPath(me: Me, from: string | undefined): string {
  if (me.must_change_password) return '/change-password'
  if (mfaOf(me).enrollment_required) return '/account/security'
  if (me.session.alert_station) return '/alerts'
  if (from && from !== '/login') return from
  // A Technical Admin has no patient pages: land on System status, not a "no access" page.
  const staffRole = me.roles.some((role) =>
    ['facility_admin', 'registration_staff', 'clinician'].includes(role),
  )
  return me.roles.includes('technical_admin') && !staffRole ? '/status' : '/'
}

export function LoginPage() {
  const { me, state, signIn, setMe } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const from = (location.state as { from?: string } | null)?.from
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [alertStation, setAlertStation] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  useDocumentTitle('Sign in')

  if (me) return <Navigate to={landingPath(me, from)} replace />

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      const signedIn = await signIn(username.trim(), password, alertStation)
      setPassword('')
      // A pending second step re-renders this page as the code step.
      if (!mfaOf(signedIn).pending) navigate(landingPath(signedIn, from), { replace: true })
    } catch (err) {
      setError(errorMessage(err))
      setPassword('')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mx-auto mt-12 max-w-sm">
      <div className="mb-6 flex items-center gap-2">
        <span
          aria-hidden="true"
          className="grid h-9 w-9 place-items-center rounded-lg bg-brand-600 font-bold text-white"
        >
          M
        </span>
        <h1 className="text-xl font-semibold tracking-tight">Sign in to MediDesk AI</h1>
      </div>
      {state.status !== 'mfa_pending' && (
        <DemoAccess
          onSignedIn={(signedIn) => {
            setMe(signedIn)
            navigate(landingPath(signedIn, from), { replace: true })
          }}
        />
      )}
      {state.status === 'mfa_pending' ? (
        <MfaStep
          username={state.me.full_name}
          methods={mfaMethodsOf(state.me)}
          onVerified={(verified) => navigate(landingPath(verified, from), { replace: true })}
          onExpired={() => setError(MFA_COPY.sessionExpired)}
        />
      ) : (
        <form
          onSubmit={(e) => void onSubmit(e)}
          className="space-y-4 rounded-card border border-border bg-surface-raised p-6 shadow-card"
          noValidate
        >
          {error && <ErrorBanner title="Could not sign in" message={error} />}
          <Field label="Username" required>
            {(props) => (
              <input
                {...props}
                className={inputClass}
                autoComplete="username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
              />
            )}
          </Field>
          <Field label="Password" required>
            {(props) => (
              <input
                {...props}
                type="password"
                className={inputClass}
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            )}
          </Field>
          <label className="flex items-start gap-2 text-sm">
            <input
              type="checkbox"
              checked={alertStation}
              onChange={(e) => setAlertStation(e.target.checked)}
              className="mt-0.5"
            />
            <span>
              Open as <strong>Alert Station</strong>
              <span className="block text-xs text-ink-muted">
                Shared nursing-station screen that shows safety alerts and stays signed in.
              </span>
            </span>
          </label>
          <Button type="submit" loading={busy} className="w-full" disabled={!username || !password}>
            Sign in
          </Button>
        </form>
      )}
      <p className="mt-4 text-center text-xs text-ink-muted">
        Patients: use the kiosk or the QR code on your token slip.
      </p>
    </div>
  )
}


/**
 * Second sign-in step: a security key / passkey, the 6-digit authenticator code, or a single-use
 * recovery code — whichever the user has set up.
 */
function MfaStep({
  username,
  methods,
  onVerified,
  onExpired,
}: {
  username: string
  methods: MfaMethod[]
  onVerified: (me: Me) => void
  onExpired: () => void
}) {
  const { setMe, signOut, reload } = useAuth()
  const hasKey = methods.includes('webauthn')
  // Without any listed method (older API) the code is the only way in.
  const hasCode = methods.includes('totp') || !hasKey
  const support = hasKey ? webauthnSupport() : 'supported'
  const [useRecovery, setUseRecovery] = useState(false)
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState<null | 'code' | 'key'>(null)
  const [error, setError] = useState<{ title: string; message: string } | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const keyBoxRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (hasCode) inputRef.current?.focus()
    else keyBoxRef.current?.querySelector('button')?.focus()
  }, [useRecovery, hasCode])

  const valid = useRecovery ? isRecoveryCode(code) : isTotp(code)

  async function finish(verified: Me | null) {
    if (!verified) {
      onExpired()
      await reload()
      return
    }
    setMe(verified)
    if (!mfaOf(verified).pending) onVerified(verified)
  }

  /** Wrong code / key, or has the pending session itself gone? Ask the server. */
  async function sessionGone(): Promise<boolean> {
    const still = await currentUser().catch(() => undefined)
    if (still !== null) return false
    onExpired()
    await reload()
    return true
  }

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault()
    if (busy) return
    if (!valid) {
      setError({
        title: 'Code not accepted',
        message: useRecovery
          ? 'Enter your recovery code, for example ABCD-1234.'
          : 'Enter the 6 digits shown in your authenticator app.',
      })
      return
    }
    setBusy('code')
    setError(null)
    try {
      const verified = await mfaApi.verify(code)
      setCode('')
      await finish(verified)
    } catch (err) {
      setCode('')
      if (err instanceof ApiError && err.status === 429) {
        setError({ title: 'Code not accepted', message: err.message || MFA_COPY.tooMany })
      } else if (err instanceof ApiError && [400, 401, 403, 422].includes(err.status)) {
        if (await sessionGone()) return
        setError({
          title: 'Code not accepted',
          message: useRecovery ? MFA_COPY.wrongRecovery : MFA_COPY.wrongCode,
        })
      } else {
        setError({ title: 'Code not accepted', message: errorMessage(err) })
      }
      inputRef.current?.focus()
    } finally {
      setBusy(null)
    }
  }

  async function verifyKey() {
    if (busy) return
    setBusy('key')
    setError(null)
    try {
      await finish(await signInWithKey())
    } catch (err) {
      if (
        err instanceof ApiError &&
        [400, 401, 403, 422].includes(err.status) &&
        (await sessionGone())
      ) {
        return
      }
      setError({ title: 'Key not accepted', message: keyErrorMessage(err, 'sign_in', hasCode) })
      keyBoxRef.current?.querySelector('button')?.focus()
    } finally {
      setBusy(null)
    }
  }

  return (
    <section
      className="space-y-4 rounded-card border border-border bg-surface-raised p-6 shadow-card"
      aria-labelledby="mfa-step-title"
    >
      <div>
        <h2 id="mfa-step-title" className="text-base font-semibold">
          Two-step sign-in
        </h2>
        <p className="mt-1 text-sm text-ink-muted">
          Password accepted for <strong className="text-ink">{username}</strong>.
        </p>
      </div>
      {error && <ErrorBanner title={error.title} message={error.message} />}

      {hasKey && (
        <div ref={keyBoxRef} className="space-y-2">
          <Button
            variant={hasCode ? 'secondary' : 'primary'}
            className="w-full"
            loading={busy === 'key'}
            disabled={busy === 'code' || support !== 'supported'}
            onClick={() => void verifyKey()}
          >
            Use security key or passkey
          </Button>
          {support === 'supported' ? (
            <p className="text-xs text-ink-muted">
              When the browser asks, touch your security key or unlock with your phone or
              computer (fingerprint, face or PIN).
            </p>
          ) : (
            <p className="text-xs text-warn-fg">
              {support === 'insecure' ? WEBAUTHN_COPY.insecure : WEBAUTHN_COPY.unsupported}
            </p>
          )}
        </div>
      )}

      {hasKey && hasCode && (
        <p className="flex items-center gap-2 text-xs text-ink-muted" aria-hidden="true">
          <span className="h-px flex-1 bg-border" />
          or
          <span className="h-px flex-1 bg-border" />
        </p>
      )}

      {hasCode && (
        <form onSubmit={(e) => void onSubmit(e)} className="space-y-4" noValidate>
          <Field
            label={
              useRecovery
                ? 'Enter one of your recovery codes'
                : 'Enter the 6-digit code from your authenticator app'
            }
            required
            hint={
              useRecovery
                ? 'Each recovery code works only once.'
                : 'The code changes every 30 seconds. Use the one shown now.'
            }
          >
            {(props) => (
              <OneTimeCodeInput
                {...props}
                kind={useRecovery ? 'recovery' : 'totp'}
                inputRef={inputRef}
                value={code}
                onValueChange={setCode}
              />
            )}
          </Field>
          <Button
            type="submit"
            loading={busy === 'code'}
            className="w-full"
            disabled={!valid || busy === 'key'}
          >
            Verify and continue
          </Button>
        </form>
      )}

      {!hasCode && (
        <p className="text-sm text-ink-muted">
          Lost your key? Ask your Facility Admin to reset two-step sign-in.
        </p>
      )}

      <div className="flex flex-wrap justify-between gap-2 text-sm">
        {hasCode && (
          <button
            type="button"
            className="font-medium text-brand-700 underline"
            onClick={() => {
              setUseRecovery(!useRecovery)
              setCode('')
              setError(null)
            }}
          >
            {useRecovery ? 'Use the authenticator app code instead' : 'Use a recovery code instead'}
          </button>
        )}
        <button type="button" className="text-ink-muted underline" onClick={() => void signOut()}>
          Cancel and sign out
        </button>
      </div>
    </section>
  )
}
