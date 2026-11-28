/**
 * My security (/account/security): two-step sign-in with an authenticator app (TOTP) and with
 * security keys / passkeys (WebAuthn, see SecurityKeys.tsx).
 * The secret, QR code and recovery codes exist only in this component's state: never in
 * browser storage or URLs, never sent anywhere (the QR is drawn locally), and they are cleared
 * when the user finishes, cancels or leaves the page.
 */
import QRCode from 'qrcode'
import { useEffect, useId, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router'
import { StatusBadge } from '../../components/StatusBadge'
import { Button, Card, ErrorBanner, Field, inputClass, Notice, PageHeader } from '../../components/ui'
import { ApiError, errorMessage } from '../../lib/api'
import { mfaMethodsOf, mfaOf, useAuth } from './auth'
import { currentUser, groupSecret, isTotp, MFA_COPY, mfaApi } from './mfa'
import type { MfaSetup } from './mfa'
import { OneTimeCodeInput } from './OneTimeCodeInput'
import { SecurityKeysCard } from './SecurityKeys'

type Step = 'idle' | 'password' | 'scan' | 'codes' | 'disable'

/** QR image (SVG data URL) drawn in the browser from the otpauth URI. */
function useLocalQr(text: string | null): string | null {
  const [result, setResult] = useState<{ text: string; url: string } | null>(null)
  useEffect(() => {
    if (!text) return
    let active = true
    QRCode.toString(text, { type: 'svg', errorCorrectionLevel: 'M', margin: 1 }).then(
      (svg) =>
        active && setResult({ text, url: `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}` }),
      () => undefined,
    )
    return () => {
      active = false
    }
  }, [text])
  return text && result?.text === text ? result.url : null
}

function printCodes(codes: string[], who: string) {
  const win = typeof window.open === 'function' ? window.open('', '_blank', 'width=480,height=640') : null
  if (!win) {
    window.print()
    return
  }
  const doc = win.document
  doc.title = 'MediDesk AI recovery codes'
  const heading = doc.createElement('h1')
  heading.textContent = 'MediDesk AI — recovery codes'
  const owner = doc.createElement('p')
  owner.textContent = `For ${who}. Each code works once. Keep this paper somewhere safe.`
  const list = doc.createElement('ol')
  for (const code of codes) {
    const item = doc.createElement('li')
    item.textContent = code
    item.style.fontFamily = 'monospace'
    item.style.fontSize = '18px'
    list.appendChild(item)
  }
  doc.body.append(heading, owner, list)
  win.focus()
  win.print()
  win.close()
}

export function SecurityPage() {
  const { me, setMe, reload } = useAuth()
  const mfa = mfaOf(me)
  const methods = mfaMethodsOf(me)
  const totpOn = methods.includes('totp')
  const keysOn = methods.includes('webauthn')
  const [step, setStep] = useState<Step>('idle')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [setup, setSetup] = useState<MfaSetup | null>(null)
  const [recoveryCodes, setRecoveryCodes] = useState<string[] | null>(null)
  const [saved, setSaved] = useState(false)
  const [copyStatus, setCopyStatus] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState<string | null>(null)
  const savedId = useId()
  const qr = useLocalQr(setup?.otpauth_uri ?? null)
  const firstField = useRef<HTMLInputElement>(null)

  useEffect(() => {
    firstField.current?.focus()
  }, [step])

  function reset(next: Step = 'idle') {
    setStep(next)
    setPassword('')
    setCode('')
    setSetup(null)
    setRecoveryCodes(null)
    setSaved(false)
    setCopyStatus(null)
    setError(null)
  }

  /** Wrong password/code vs. a session that has gone: the server decides. */
  async function explain(err: unknown, wrongMessage: string) {
    if (err instanceof ApiError && err.status === 429) {
      setError(err.message || MFA_COPY.tooMany)
      return
    }
    if (err instanceof ApiError && err.status === 403 && err.code === 'mfa_step_up_required') {
      // Adding another method needs a fresh second step; the server says what to do.
      setError(err.message)
      return
    }
    if (err instanceof ApiError && [400, 401, 403, 422].includes(err.status)) {
      const still = await currentUser().catch(() => undefined)
      if (still === null) {
        reset()
        await reload()
        return
      }
      setError(wrongMessage)
      return
    }
    setError(errorMessage(err))
  }

  async function startSetup(event: FormEvent) {
    event.preventDefault()
    if (busy || !password) return
    setBusy(true)
    setError(null)
    try {
      const next = await mfaApi.setup(password)
      setPassword('')
      setSetup(next)
      setStep('scan')
    } catch (err) {
      setPassword('')
      await explain(err, 'Wrong password.')
    } finally {
      setBusy(false)
    }
  }

  async function enable(event: FormEvent) {
    event.preventDefault()
    if (busy || !isTotp(code)) return
    setBusy(true)
    setError(null)
    try {
      const result = await mfaApi.enable(code)
      setCode('')
      // The secret is no longer needed on screen once the app is linked.
      setSetup(null)
      setRecoveryCodes(result.recovery_codes)
      setStep('codes')
    } catch (err) {
      setCode('')
      await explain(err, MFA_COPY.wrongCode)
    } finally {
      setBusy(false)
    }
  }

  /** Reload the signed-in user after a change (methods, enrolment requirement). */
  async function refreshMe() {
    try {
      const fresh = await currentUser()
      if (fresh) setMe(fresh)
      else await reload()
    } catch {
      await reload()
    }
  }

  async function finish() {
    if (!saved) return
    setBusy(true)
    reset()
    try {
      await refreshMe()
    } finally {
      setBusy(false)
      setDone('Two-step sign-in is on. You will be asked for a code from your app each time you sign in.')
    }
  }

  async function disable(event: FormEvent) {
    event.preventDefault()
    if (busy || !password || !isTotp(code)) return
    setBusy(true)
    setError(null)
    try {
      const fresh = await mfaApi.disable(password, code)
      reset()
      if (fresh) setMe(fresh)
      else await reload()
      setDone(
        keysOn
          ? 'The authenticator app is turned off. Your security keys and passkeys still work.'
          : 'Two-step sign-in is off.',
      )
    } catch (err) {
      setPassword('')
      setCode('')
      if (err instanceof ApiError && err.status === 409 && err.code === 'mfa_required_by_facility') {
        setError(MFA_COPY.requiredByFacility)
      } else {
        await explain(err, 'The password or the code is not correct.')
      }
    } finally {
      setBusy(false)
    }
  }

  async function copyCodes() {
    if (!recoveryCodes) return
    try {
      if (!navigator.clipboard?.writeText) throw new Error('unavailable')
      await navigator.clipboard.writeText(recoveryCodes.join('\n'))
      setCopyStatus('Copied. Paste them somewhere safe that only you can open.')
    } catch {
      setCopyStatus('Copying is not available here. Write the codes down or print them.')
    }
  }

  const methodNames = [
    totpOn ? 'an authenticator app (6-digit code)' : null,
    keysOn ? 'a security key or passkey' : null,
  ].filter(Boolean)
  const turnOffLabel = keysOn ? 'Turn off the authenticator app' : 'Turn off two-step sign-in'

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <PageHeader
        title="My security"
        description="Two-step sign-in protects your account: after your password you also use a security key, a passkey, or a code from an authenticator app on your phone."
      />

      <p data-testid="mfa-status-line" className="text-sm">
        {mfa.enabled || methodNames.length > 0 ? (
          <>
            Two-step sign-in is <strong>on</strong>
            {methodNames.length > 0 ? ` with ${methodNames.join(' and ')}` : ''}.
          </>
        ) : (
          <>
            Two-step sign-in is <strong>off</strong>. Set up a security key, a passkey or an
            authenticator app below.
          </>
        )}
      </p>

      {mfa.enrollment_required && (
        <Notice tone="warn">
          <p className="font-semibold">Set up two-step sign-in to continue</p>
          <p className="mt-1">
            Your Facility requires two-step sign-in for your role (Facility Admin or report
            approver). Add a security key or passkey, or set up an authenticator app. The rest of
            MediDesk opens once one of them is set up.
          </p>
        </Notice>
      )}

      {done && (
        <div role="status">
          <Notice tone="ok">
            {done}
            {mfa.enabled && (
              <>
                {' '}
                <Link to="/" className="font-medium underline">
                  Continue to MediDesk
                </Link>
              </>
            )}
          </Notice>
        </div>
      )}

      <SecurityKeysCard onChanged={refreshMe} onDone={setDone} />

      <Card
        title="Authenticator app (6-digit code)"
        actions={<StatusBadge tone={totpOn ? 'ok' : 'warn'}>{totpOn ? 'On' : 'Off'}</StatusBadge>}
      >
        {error && (
          <div className="mb-3">
            <ErrorBanner title="Not completed" message={error} />
          </div>
        )}

        {step === 'idle' && (
          <div className="space-y-3 text-sm">
            {totpOn ? (
              <>
                <p>
                  The authenticator app is <strong>on</strong>. After your password you can enter
                  the 6-digit code from your app. Approving reports may also ask for a code.
                </p>
                <p className="text-ink-muted">
                  Lost your phone? Sign in with one of your recovery codes, or ask your Facility
                  Admin to reset two-step sign-in.
                </p>
                <Button
                  variant="secondary"
                  onClick={() => {
                    setDone(null)
                    reset('disable')
                  }}
                >
                  {turnOffLabel}…
                </Button>
              </>
            ) : (
              <>
                <p>
                  The authenticator app is <strong>off</strong>. You need an authenticator app on
                  your phone (for example Google Authenticator, Microsoft Authenticator or FreeOTP).
                </p>
                <Button
                  variant={keysOn ? 'secondary' : 'primary'}
                  onClick={() => {
                    setDone(null)
                    reset('password')
                  }}
                >
                  {keysOn ? 'Set up an authenticator app too' : 'Set up two-step sign-in'}
                </Button>
              </>
            )}
          </div>
        )}

        {step === 'password' && (
          <form onSubmit={(e) => void startSetup(e)} className="space-y-3" noValidate>
            <p className="text-sm">Step 1 of 3 — confirm it is you.</p>
            <Field label="Your password" required>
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
              <Button type="submit" loading={busy} disabled={!password}>
                Continue
              </Button>
              <Button variant="ghost" onClick={() => reset()}>
                Cancel
              </Button>
            </div>
          </form>
        )}

        {step === 'scan' && setup && (
          <form onSubmit={(e) => void enable(e)} className="space-y-4" noValidate>
            <p className="text-sm">
              Step 2 of 3 — in your authenticator app choose “Add account” and scan this QR code.
            </p>
            <div className="flex flex-wrap items-start gap-4">
              {qr ? (
                <img
                  src={qr}
                  alt="QR code to add MediDesk AI to your authenticator app"
                  width={200}
                  height={200}
                  className="rounded-md border border-border bg-white p-2"
                />
              ) : (
                <p role="status" className="text-sm text-ink-muted">
                  Drawing the QR code…
                </p>
              )}
              <div className="min-w-0 flex-1 text-sm">
                <p className="font-medium">Cannot scan? Type this key instead:</p>
                <p
                  className="mt-1 font-mono text-base tracking-wider break-all"
                  aria-label="Set-up key"
                >
                  {groupSecret(setup.secret)}
                </p>
                <p className="mt-1 text-xs text-ink-muted">
                  Choose “time-based”. Keep this key private — do not photograph or share it.
                </p>
              </div>
            </div>
            <Field
              label="Step 3 of 3 — enter the 6-digit code your app now shows"
              required
            >
              {(props) => (
                <OneTimeCodeInput {...props} value={code} onValueChange={setCode} />
              )}
            </Field>
            <div className="flex gap-2">
              <Button type="submit" loading={busy} disabled={!isTotp(code)}>
                Turn on two-step sign-in
              </Button>
              <Button variant="ghost" onClick={() => reset()}>
                Cancel
              </Button>
            </div>
          </form>
        )}

        {step === 'codes' && recoveryCodes && (
          <div className="space-y-4 text-sm">
            <Notice tone="warn">
              <p className="font-semibold">Save your recovery codes now</p>
              <p className="mt-1">
                Use one if you lose your phone. Each code works once. They are shown only this one
                time.
              </p>
            </Notice>
            <ol
              aria-label="Recovery codes"
              className="grid grid-cols-2 gap-2 rounded-md border border-border bg-surface p-3 font-mono text-base"
            >
              {recoveryCodes.map((recovery) => (
                <li key={recovery}>{recovery}</li>
              ))}
            </ol>
            <div className="flex flex-wrap gap-2">
              <Button variant="secondary" onClick={() => void copyCodes()}>
                Copy
              </Button>
              <Button
                variant="secondary"
                onClick={() => printCodes(recoveryCodes, me?.full_name ?? '')}
              >
                Print
              </Button>
            </div>
            {copyStatus && <p role="status">{copyStatus}</p>}
            <label htmlFor={savedId} className="flex items-start gap-2">
              <input
                id={savedId}
                type="checkbox"
                checked={saved}
                onChange={(e) => setSaved(e.target.checked)}
                className="mt-0.5 h-4 w-4 accent-brand-600"
              />
              <span>I have saved these codes</span>
            </label>
            <Button onClick={() => void finish()} disabled={!saved} loading={busy}>
              Finish
            </Button>
          </div>
        )}

        {step === 'disable' && (
          <form onSubmit={(e) => void disable(e)} className="space-y-3" noValidate>
            <p className="text-sm">
              {keysOn
                ? 'Your security keys and passkeys keep working. Confirm with your password and a code from your app.'
                : 'Turning off two-step sign-in makes your account easier to misuse. Confirm with your password and a code from your app.'}
            </p>
            <Field label="Your password" required>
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
            <Field label="6-digit code from your authenticator app" required>
              {(props) => <OneTimeCodeInput {...props} value={code} onValueChange={setCode} />}
            </Field>
            <div className="flex gap-2">
              <Button
                type="submit"
                variant="danger"
                loading={busy}
                disabled={!password || !isTotp(code)}
              >
                {turnOffLabel}
              </Button>
              <Button variant="ghost" onClick={() => reset()}>
                Cancel
              </Button>
            </div>
          </form>
        )}
      </Card>
    </div>
  )
}
