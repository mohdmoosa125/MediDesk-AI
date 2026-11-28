/**
 * Approve / Reject / Request staff follow-up, one report at a time (never in bulk).
 *
 * Approval is deliberately not a one-click stamp: the approve dialog shows the medicines and
 * allergies of this version and the open safety alerts, and requires (1) identity confirmed in
 * the room, (2) medicines / allergies / missing and contradictory items checked against the
 * original answers, (3) open alerts seen (when there are any) and, for approvers with two-step
 * sign-in, a fresh 6-digit code — or their security key / passkey — when the server asks for one.
 */
import { useEffect, useId, useRef, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { Button, ErrorBanner, inputClass } from '../../components/ui'
import { formatDateTime } from '../../lib/format'
import { api, ApiError, errorMessage, UNAUTHORIZED_EVENT } from '../../lib/api'
import { isMe, MFA_ENROLLMENT_EVENT, mfaMethodsOf, useAuth } from '../auth/auth'
import { isTotp, MFA_COPY } from '../auth/mfa'
import { OneTimeCodeInput } from '../auth/OneTimeCodeInput'
import { keyErrorMessage, stepUpWithKey } from '../auth/webauthn'
import { APPROVAL_COPY, ORIGIN_LABELS } from './labels'
import type { DraftContent, ReviewPayload, Statement } from './types'

type Busy = null | 'approve' | 'reauth' | 'key' | 'reject' | 'follow_up'
type ReasonKind = 'reject' | 'follow_up'
type Phase = 'confirm' | 'reauth' | 'step_up'
type Alert = ReviewPayload['alerts'][number]

const REASON_COPY: Record<ReasonKind, { open: string; title: string; confirm: string; done: string }> = {
  reject: {
    open: 'Reject draft…',
    title: 'Reason for rejecting this draft',
    confirm: 'Reject draft',
    done: 'Draft rejected. The visit was sent back to staff.',
  },
  follow_up: {
    open: 'Request staff follow-up…',
    title: 'What should staff follow up?',
    confirm: 'Request follow-up',
    done: 'Staff follow-up requested. The report stays a draft.',
  },
}

export function ReviewActions({
  reportId,
  versionId,
  versionNo,
  content,
  alerts,
  unresolvedAlertsCount,
  disabledReason,
  onDone,
  onStale,
  onRefresh,
}: {
  reportId: string
  versionId: string
  versionNo: number
  content: DraftContent
  alerts: Alert[]
  /** From the server; the dialog lists the unresolved alerts it knows about. */
  unresolvedAlertsCount: number
  /** When set, actions are disabled and this explains why (e.g. unsaved edits). */
  disabledReason: string | null
  onDone: (message: string) => void
  /** 409 stale (newer version saved) or answers_changed (answers changed after this version). */
  onStale: (code: 'stale' | 'answers_changed') => void
  /** Reload the review data without leaving the page (e.g. a new alert appeared). */
  onRefresh: () => void
}) {
  const auth = useAuth()
  const methods = mfaMethodsOf(auth.me)
  // The approver's second-factor methods: a 6-digit code (TOTP) and/or a security key.
  const hasCode = methods.includes('totp')
  const hasKey = methods.includes('webauthn')
  // Step-up offers the code field unless the approver only has a security key.
  const stepUpCode = hasCode || !hasKey
  const reasonId = useId()
  const [busy, setBusy] = useState<Busy>(null)
  const [error, setError] = useState<string | null>(null)
  const [reasonKind, setReasonKind] = useState<ReasonKind | null>(null)
  const [reason, setReason] = useState('')

  // Approve dialog state (cleared whenever the dialog closes).
  const [open, setOpen] = useState(false)
  const [phase, setPhase] = useState<Phase>('confirm')
  const [identity, setIdentity] = useState(false)
  const [checked, setChecked] = useState(false)
  const [alertsSeen, setAlertsSeen] = useState(false)
  const [mfaCode, setMfaCode] = useState('')
  const [password, setPassword] = useState('')
  const [dialogError, setDialogError] = useState<string | null>(null)

  function closeDialog() {
    setOpen(false)
    setPhase('confirm')
    // Every approval starts with fresh, unticked confirmations.
    setIdentity(false)
    setChecked(false)
    setAlertsSeen(false)
    setMfaCode('')
    setPassword('')
    setDialogError(null)
  }

  function handleError(err: unknown, show: (message: string) => void) {
    if (
      err instanceof ApiError &&
      err.status === 409 &&
      (err.code === 'stale' || err.code === 'answers_changed')
    ) {
      closeDialog()
      onStale(err.code)
      return
    }
    if (err instanceof ApiError && err.status === 403 && err.code === 'mfa_enrollment_required') {
      window.dispatchEvent(new Event(MFA_ENROLLMENT_EVENT))
    }
    if (err instanceof ApiError && err.status === 401 && err.code !== 'reauth_required') {
      window.dispatchEvent(new Event(UNAUTHORIZED_EVENT))
    }
    show(errorMessage(err))
  }

  const openAlerts = alerts.filter((alert) => alert.status !== 'resolved')
  const alertsToAck = Math.max(unresolvedAlertsCount, openAlerts.length)
  const needsAlertAck = alertsToAck > 0
  const ready = identity && checked && (!needsAlertAck || alertsSeen)

  /** `afterKey`: retried straight after a security-key check (no code to blame if refused). */
  async function approve(code: string | null, afterKey = false) {
    setBusy('approve')
    setDialogError(null)
    try {
      await api.post(
        `/reports/${reportId}/approve`,
        {
          version_id: versionId,
          identity_confirmed: true,
          // Required by the server: medicines, allergies, missing and contradictions checked.
          content_checked: true,
          alerts_acknowledged: needsAlertAck && alertsSeen,
          mfa_code: code,
        },
        { quietUnauthorized: true },
      )
      closeDialog()
      onDone('Report approved.')
    } catch (err) {
      setMfaCode('')
      if (err instanceof ApiError && err.status === 401 && err.code === 'reauth_required') {
        setPhase('reauth')
      } else if (err instanceof ApiError && err.status === 403 && err.code === 'mfa_step_up_required') {
        setPhase('step_up')
        setDialogError(code ? MFA_COPY.wrongCode : afterKey ? APPROVAL_COPY.keyStillNeeded : null)
      } else if (
        err instanceof ApiError &&
        err.status === 422 &&
        err.code === 'alerts_not_acknowledged'
      ) {
        setPhase('confirm')
        setAlertsSeen(false)
        setDialogError(APPROVAL_COPY.alertsNotAcknowledged)
        onRefresh()
      } else {
        setPhase('confirm')
        handleError(err, setDialogError)
      }
    } finally {
      setBusy(null)
    }
  }

  function submitConfirm(event: FormEvent) {
    event.preventDefault()
    if (!ready || busy) return
    if (mfaCode && !isTotp(mfaCode)) {
      setDialogError('The code has 6 digits. Leave it empty if you are not asked for one.')
      return
    }
    void approve(mfaCode || null)
  }

  function submitStepUp(event: FormEvent) {
    event.preventDefault()
    if (!isTotp(mfaCode) || busy) return
    void approve(mfaCode)
  }

  async function submitReauth(event: FormEvent) {
    event.preventDefault()
    if (busy) return
    if (!password || (hasCode && !isTotp(mfaCode))) {
      setDialogError(hasCode ? 'Enter your password and the 6-digit code.' : 'Enter your password.')
      return
    }
    setBusy('reauth')
    setDialogError(null)
    try {
      const me = await api.post<unknown>(
        '/auth/reauthenticate',
        hasCode ? { password, code: mfaCode } : { password },
        { quietUnauthorized: true },
      )
      setPassword('')
      setMfaCode('')
      if (isMe(me)) auth.setMe(me)
      setBusy(null)
      // Re-authentication also refreshed the two-step check: retry without a code (a code
      // cannot be used twice).
      await approve(null)
    } catch (err) {
      setPassword('')
      setMfaCode('')
      if (err instanceof ApiError && err.status === 401) {
        setDialogError(hasCode ? 'Wrong password or code.' : 'Wrong password.')
      } else {
        handleError(err, setDialogError)
      }
      setBusy(null)
    }
  }

  /**
   * Fresh two-step check with a security key / passkey (also counts as a recent sign-in, like
   * /auth/reauthenticate), then retry the approval without a code.
   */
  async function confirmWithKey() {
    if (busy) return
    setBusy('key')
    setDialogError(null)
    try {
      const me = await stepUpWithKey()
      setPassword('')
      setMfaCode('')
      if (!me) {
        // The session has gone: back to sign-in.
        setBusy(null)
        closeDialog()
        window.dispatchEvent(new Event(UNAUTHORIZED_EVENT))
        return
      }
      auth.setMe(me)
      setBusy(null)
      await approve(null, true)
    } catch (err) {
      setPassword('')
      setMfaCode('')
      setBusy(null)
      if (err instanceof ApiError && err.status === 403 && err.code === 'mfa_enrollment_required') {
        handleError(err, setDialogError)
        return
      }
      setDialogError(keyErrorMessage(err, 'step_up', hasCode))
    }
  }

  async function submitReason(event: FormEvent) {
    event.preventDefault()
    if (!reasonKind) return
    const text = reason.trim()
    if (text.length < 3) {
      setError('Please give a reason (at least 3 characters).')
      return
    }
    setBusy(reasonKind)
    setError(null)
    try {
      const path = reasonKind === 'reject' ? 'reject' : 'follow-up'
      await api.post(`/reports/${reportId}/${path}`, { reason: text })
      onDone(REASON_COPY[reasonKind].done)
      setReasonKind(null)
      setReason('')
    } catch (err) {
      handleError(err, setError)
    } finally {
      setBusy(null)
    }
  }

  const disabled = disabledReason !== null || busy !== null

  return (
    <section
      aria-labelledby="review-actions-title"
      className="space-y-4 rounded-card border border-border bg-surface-raised p-4 shadow-card"
    >
      <h2 id="review-actions-title" className="text-base font-semibold">
        Decision
      </h2>
      {disabledReason && <p className="text-sm text-ink-muted">{disabledReason}</p>}

      <div className="space-y-2">
        <p className="text-sm text-ink-muted">
          Approving makes version {versionNo} the record for this visit and allows the PDF. You will
          confirm the patient’s identity and your checks first.
        </p>
        <Button
          onClick={() => {
            setReasonKind(null)
            setError(null)
            setOpen(true)
          }}
          disabled={disabled}
        >
          Approve this version…
        </Button>
      </div>

      <div className="flex flex-wrap gap-2 border-t border-border pt-3">
        {(['reject', 'follow_up'] as const).map((kind) => (
          <Button
            key={kind}
            variant={kind === 'reject' ? 'danger' : 'secondary'}
            disabled={disabled}
            aria-expanded={reasonKind === kind}
            onClick={() => {
              setReasonKind(reasonKind === kind ? null : kind)
              setReason('')
              setError(null)
            }}
          >
            {REASON_COPY[kind].open}
          </Button>
        ))}
      </div>

      {reasonKind && (
        <form onSubmit={(event) => void submitReason(event)} className="space-y-2">
          <label htmlFor={reasonId} className="block text-sm font-medium">
            {REASON_COPY[reasonKind].title}
          </label>
          <textarea
            id={reasonId}
            rows={3}
            maxLength={1000}
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            className={inputClass}
          />
          <div className="flex gap-2">
            <Button
              type="submit"
              variant={reasonKind === 'reject' ? 'danger' : 'primary'}
              loading={busy === reasonKind}
              disabled={disabled || reason.trim().length < 3}
            >
              {REASON_COPY[reasonKind].confirm}
            </Button>
            <Button variant="ghost" onClick={() => setReasonKind(null)}>
              Cancel
            </Button>
          </div>
        </form>
      )}

      {error && <ErrorBanner title="Action not completed" message={error} />}

      {open && (
        <Dialog
          title={
            phase === 'reauth'
              ? 'Confirm your password to approve'
              : phase === 'step_up'
                ? stepUpCode && hasKey
                  ? 'Confirm it is you to approve'
                  : stepUpCode
                    ? 'Enter your code to approve'
                    : 'Use your security key to approve'
                : `Approve version ${versionNo}`
          }
          onCancel={() => busy === null && closeDialog()}
        >
          {phase === 'confirm' && (
            <ConfirmStep
              content={content}
              openAlerts={openAlerts}
              alertsToAck={alertsToAck}
              hasCode={hasCode}
              hasKey={hasKey}
              identity={identity}
              setIdentity={setIdentity}
              checked={checked}
              setChecked={setChecked}
              alertsSeen={alertsSeen}
              setAlertsSeen={setAlertsSeen}
              mfaCode={mfaCode}
              setMfaCode={setMfaCode}
              error={dialogError}
              busy={busy === 'approve'}
              ready={ready}
              versionNo={versionNo}
              onSubmit={submitConfirm}
              onCancel={closeDialog}
            />
          )}
          {phase === 'step_up' && (
            <div className="mt-3 space-y-3">
              {hasKey && (
                <KeyOption
                  onUse={() => void confirmWithKey()}
                  primary={!stepUpCode}
                  busy={busy === 'key'}
                  disabled={busy !== null}
                  label="Use security key"
                  autoFocus={!stepUpCode}
                  text={`${APPROVAL_COPY.stepUpKey} Your approval will be retried after it.`}
                  error={stepUpCode ? null : dialogError}
                />
              )}
              {stepUpCode && (
                <form onSubmit={submitStepUp} className="space-y-3" noValidate>
                  <p className="text-sm text-ink-muted">
                    {hasKey ? 'Or: ' : ''}
                    {APPROVAL_COPY.stepUp} Your approval will be retried with it.
                  </p>
                  <CodeField value={mfaCode} onChange={setMfaCode} error={dialogError} autoFocus />
                  <DialogButtons
                    onCancel={closeDialog}
                    busy={busy === 'approve'}
                    disabled={!isTotp(mfaCode) || busy !== null}
                    label="Verify and approve"
                  />
                </form>
              )}
              {!stepUpCode && (
                <div className="flex justify-end">
                  <Button variant="ghost" onClick={closeDialog} disabled={busy !== null}>
                    Cancel
                  </Button>
                </div>
              )}
            </div>
          )}
          {phase === 'reauth' && (
            <ReauthStep
              hasCode={hasCode}
              password={password}
              setPassword={setPassword}
              code={mfaCode}
              setCode={setMfaCode}
              error={dialogError}
              busy={busy !== null}
              onSubmit={(event) => void submitReauth(event)}
              onCancel={closeDialog}
            >
              {hasKey && (
                <KeyOption
                  onUse={() => void confirmWithKey()}
                  primary={false}
                  busy={busy === 'key'}
                  disabled={busy !== null}
                  label="Use security key instead"
                  text="Or confirm it is you with your security key or passkey — no password needed."
                  error={null}
                />
              )}
            </ReauthStep>
          )}
        </Dialog>
      )}
    </section>
  )
}

const DIALOG_FOCUSABLE =
  'a[href], button, input, select, textarea, [tabindex]:not([tabindex="-1"])'

function Dialog({
  title,
  onCancel,
  children,
}: {
  title: string
  onCancel: () => void
  children: ReactNode
}) {
  const titleId = useId()
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    // Move focus into the dialog unless a field inside already took it.
    if (ref.current && !ref.current.contains(document.activeElement)) ref.current.focus()
  }, [title])
  // WCAG 2.4.3: when the dialog closes, focus goes back to the button that opened it. Read during
  // the first render, before autoFocus fields or the effect above move focus into the dialog.
  const [opener] = useState(() => document.activeElement as HTMLElement | null)
  useEffect(
    () => () => {
      if (opener && opener.isConnected) opener.focus()
    },
    [opener],
  )
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4">
      <div
        ref={ref}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        onKeyDown={(event) => {
          if (event.key === 'Escape') {
            event.stopPropagation()
            onCancel()
            return
          }
          // Keep Tab inside the modal dialog (aria-modal): wrap from last to first and back.
          if (event.key !== 'Tab' || !ref.current) return
          const focusable = Array.from(
            ref.current.querySelectorAll<HTMLElement>(DIALOG_FOCUSABLE),
          ).filter((el) => !el.hasAttribute('disabled'))
          if (focusable.length === 0) return
          const first = focusable[0]
          const last = focusable[focusable.length - 1]
          const active = document.activeElement
          if (event.shiftKey && (active === first || active === ref.current)) {
            event.preventDefault()
            last.focus()
          } else if (!event.shiftKey && active === last) {
            event.preventDefault()
            first.focus()
          }
        }}
        className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-card border border-border bg-surface-raised p-5 shadow-card"
      >
        <h2 id={titleId} className="text-base font-semibold">
          {title}
        </h2>
        {children}
      </div>
    </div>
  )
}

function DialogButtons({
  onCancel,
  busy,
  disabled,
  label,
}: {
  onCancel: () => void
  busy: boolean
  disabled?: boolean
  label: string
}) {
  return (
    <div className="flex justify-end gap-2">
      <Button variant="ghost" onClick={onCancel} disabled={busy}>
        Cancel
      </Button>
      <Button type="submit" loading={busy} disabled={disabled}>
        {label}
      </Button>
    </div>
  )
}

function CodeField({
  value,
  onChange,
  error,
  label = '6-digit code from your authenticator app',
  hint,
  autoFocus = false,
}: {
  value: string
  onChange: (value: string) => void
  error?: string | null
  label?: string
  hint?: string
  autoFocus?: boolean
}) {
  const id = useId()
  const ref = useRef<HTMLInputElement>(null)
  useEffect(() => {
    if (autoFocus) ref.current?.focus()
  }, [autoFocus])
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="block text-sm font-medium">
        {label}
      </label>
      <OneTimeCodeInput
        id={id}
        inputRef={ref}
        value={value}
        onValueChange={onChange}
        aria-invalid={error ? true : undefined}
      />
      {hint && <p className="text-xs text-ink-muted">{hint}</p>}
      {error && (
        <p role="alert" className="text-xs font-medium text-danger-fg">
          {error}
        </p>
      )}
    </div>
  )
}

function Check({
  checked,
  onChange,
  children,
}: {
  checked: boolean
  onChange: (value: boolean) => void
  children: ReactNode
}) {
  const id = useId()
  return (
    <label htmlFor={id} className="flex min-h-6 items-start gap-2 text-sm">
      <input
        id={id}
        type="checkbox"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
        className="mt-0.5 h-4 w-4 shrink-0 accent-brand-600"
      />
      <span>{children}</span>
    </label>
  )
}

function StatementList({ title, items }: { title: string; items: Statement[] }) {
  return (
    <div>
      <h3 className="text-xs font-semibold text-ink-muted uppercase">{title}</h3>
      {items.length === 0 ? (
        <p className="text-sm text-ink-muted">None listed in this version.</p>
      ) : (
        <ul className="mt-0.5 list-disc space-y-0.5 pl-5 text-sm">
          {items.map((statement) => (
            <li key={statement.id} className={statement.marked_incorrect ? 'text-ink-muted' : ''}>
              <span className={statement.marked_incorrect ? 'line-through' : ''}>
                {statement.text}
              </span>{' '}
              <span className="text-xs text-ink-muted">
                ({ORIGIN_LABELS[statement.origin]}
                {statement.marked_incorrect ? ', marked incorrect' : ''})
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function ConfirmStep({
  content,
  openAlerts,
  alertsToAck,
  hasCode,
  hasKey,
  identity,
  setIdentity,
  checked,
  setChecked,
  alertsSeen,
  setAlertsSeen,
  mfaCode,
  setMfaCode,
  error,
  busy,
  ready,
  versionNo,
  onSubmit,
  onCancel,
}: {
  content: DraftContent
  openAlerts: Alert[]
  alertsToAck: number
  hasCode: boolean
  hasKey: boolean
  identity: boolean
  setIdentity: (value: boolean) => void
  checked: boolean
  setChecked: (value: boolean) => void
  alertsSeen: boolean
  setAlertsSeen: (value: boolean) => void
  mfaCode: string
  setMfaCode: (value: string) => void
  error: string | null
  busy: boolean
  ready: boolean
  versionNo: number
  onSubmit: (event: FormEvent) => void
  onCancel: () => void
}) {
  const { me } = useAuth()
  const timeZone = me?.clinic.timezone ?? 'Asia/Kolkata'
  const meds = content.fields.medications
  const allergies = content.fields.allergies
  const attention = content.missing.length + content.contradictions.length + content.uncertain.length
  return (
    <form onSubmit={onSubmit} className="mt-3 space-y-4" noValidate>
      <p className="text-sm text-ink-muted">
        {content.draft_kind === 'ai'
          ? 'This version was built from an AI-generated draft — check it against the original answers.'
          : 'This version was built from a basic draft (no AI).'}{' '}
        Approval is recorded with your name and time.
      </p>

      <section
        aria-label="Medicines and allergies in this version"
        className="space-y-2 rounded-md border border-border bg-surface p-3"
      >
        <StatementList title="Medicines" items={meds} />
        <StatementList title="Allergies" items={allergies} />
        {attention > 0 && (
          <p className="text-xs text-warn-fg">
            {content.missing.length} missing, {content.contradictions.length} possible
            contradiction(s), {content.uncertain.length} uncertain — listed under “Check before
            approving”.
          </p>
        )}
      </section>

      {alertsToAck > 0 && (
        <section
          aria-label="Open safety alerts"
          className="rounded-md border-2 border-danger-fg/40 bg-danger-bg p-3 text-sm text-danger-fg"
        >
          <p className="font-semibold">
            {alertsToAck === 1
              ? '1 open safety alert for this visit'
              : `${alertsToAck} open safety alerts for this visit`}
          </p>
          {openAlerts.length > 0 && (
            <ul className="mt-1 space-y-0.5">
              {openAlerts.map((alert) => (
                <li key={alert.id}>
                  {alert.rule_name ?? (alert.kind === 'manual' ? 'Manual alert' : alert.kind)} —{' '}
                  <strong>{alert.status}</strong> · {formatDateTime(alert.created_at, timeZone)}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      <div className="space-y-2">
        <Check checked={identity} onChange={setIdentity}>
          {APPROVAL_COPY.identity}
        </Check>
        <Check checked={checked} onChange={setChecked}>
          {APPROVAL_COPY.checked}
        </Check>
        {alertsToAck > 0 && (
          <Check checked={alertsSeen} onChange={setAlertsSeen}>
            {APPROVAL_COPY.alerts}
          </Check>
        )}
      </div>

      {hasCode && (
        <CodeField
          value={mfaCode}
          onChange={setMfaCode}
          hint="Needed if you signed in more than 10 minutes ago. You will be asked if it is needed."
        />
      )}
      {hasKey && !hasCode && (
        <p className="text-xs text-ink-muted">
          If you signed in more than 10 minutes ago you will be asked to use your security key or
          passkey.
        </p>
      )}

      {error && (
        <p role="alert" className="text-sm font-medium text-danger-fg">
          {error}
        </p>
      )}

      <DialogButtons
        onCancel={onCancel}
        busy={busy}
        disabled={!ready}
        label={`Approve version ${versionNo}`}
      />
    </form>
  )
}

/** "Use security key" button with its explanation (approval step-up / re-authentication). */
function KeyOption({
  onUse,
  primary,
  busy,
  disabled,
  label,
  text,
  error,
  autoFocus = false,
}: {
  onUse: () => void
  primary: boolean
  busy: boolean
  disabled: boolean
  label: string
  text: string
  error: string | null
  autoFocus?: boolean
}) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (autoFocus) ref.current?.querySelector('button')?.focus()
  }, [autoFocus])
  return (
    <div ref={ref} className="space-y-2">
      <p className="text-sm text-ink-muted">{text}</p>
      <Button variant={primary ? 'primary' : 'secondary'} loading={busy} disabled={disabled} onClick={onUse}>
        {label}
      </Button>
      {error && (
        <p role="alert" className="text-xs font-medium text-danger-fg">
          {error}
        </p>
      )}
    </div>
  )
}

/** Password (and code, with two-step sign-in) when approval needs a recent sign-in. */
function ReauthStep({
  hasCode,
  password,
  setPassword,
  code,
  setCode,
  error,
  busy,
  onSubmit,
  onCancel,
  children,
}: {
  hasCode: boolean
  password: string
  setPassword: (value: string) => void
  code: string
  setCode: (value: string) => void
  error: string | null
  busy: boolean
  onSubmit: (event: FormEvent) => void
  onCancel: () => void
  /** Optional alternative (security key) shown under the password form. */
  children?: ReactNode
}) {
  const passwordId = useId()
  const inputRef = useRef<HTMLInputElement>(null)
  useEffect(() => {
    inputRef.current?.focus()
  }, [])
  return (
    <>
      <form onSubmit={onSubmit} className="mt-3 space-y-3" noValidate>
        <p className="text-sm text-ink-muted">
          Approving a report needs a recent sign-in. Your approval will be retried after this.
        </p>
        <div className="space-y-1">
          <label htmlFor={passwordId} className="block text-sm font-medium">
            Password
          </label>
          <input
            ref={inputRef}
            id={passwordId}
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            aria-invalid={error ? true : undefined}
            className={inputClass}
          />
        </div>
        {hasCode && <CodeField value={code} onChange={setCode} />}
        {error && (
          <p role="alert" className="text-xs font-medium text-danger-fg">
            {error}
          </p>
        )}
        <DialogButtons onCancel={onCancel} busy={busy} label="Confirm and approve" />
      </form>
      {children && <div className="mt-4 border-t border-border pt-3">{children}</div>}
    </>
  )
}
