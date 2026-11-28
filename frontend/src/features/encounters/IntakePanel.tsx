import { useState } from 'react'
import { Link } from 'react-router'
import { Button, Card, Notice } from '../../components/ui'
import { formatDateTime } from '../../lib/format'
import { useAuth } from '../auth/auth'
import { Dialog } from '../dashboard/shared/Dialog'
import { ActionError } from '../dashboard/shared/ErrorView'
import { useAction, useTimeZone } from '../dashboard/shared/resource'
import { printPdfBlob } from '../intake/printPdf'
import { ApiError } from '../../lib/api'
import { encountersApi, reprintSheetPdf } from './api'
import type { EncounterDetail, EncounterStatus } from './api'
import { IntakeSlip } from './IntakeSlip'
import { intakeLink, isLocalOnly, usePublicBaseUrl, useQrDataUrl } from './qr'

const SESSION_LABELS: Record<string, string> = {
  issued: 'Code issued — waiting for the patient to start',
  active: 'Form in progress',
  submitted: 'Answers submitted',
  expired: 'Code or session expired',
  cancelled: 'Session stopped',
}

const CHANNEL_LABELS: Record<string, string> = {
  kiosk: 'Kiosk',
  patient_phone: "Patient's own phone",
  staff_assisted: 'With staff',
}

const CODE_STATUSES: EncounterStatus[] = [
  'waiting_for_intake',
  'needs_staff_assistance',
  'intake_in_progress',
]
const ASSIST_STATUSES: EncounterStatus[] = [...CODE_STATUSES, 'manual_intake']

export function IntakePanel({
  encounter,
  onChanged,
}: {
  encounter: EncounterDetail
  onChanged: (next: EncounterDetail) => void
}) {
  const { me, hasRole } = useAuth()
  const timeZone = useTimeZone()
  const intake = encounter.intake
  const code = intake?.code ?? null
  const publicBase = usePublicBaseUrl()
  const link = intake?.link_path ? intakeLink(intake.link_path, publicBase) : null
  const qrUrl = useQrDataUrl(code ? link : null)
  const action = useAction()
  const [confirming, setConfirming] = useState(false)
  const [reprinting, setReprinting] = useState(false)
  const [reprintError, setReprintError] = useState<string | null>(null)

  const canIssue =
    hasRole('facility_admin', 'registration_staff') && CODE_STATUSES.includes(encounter.status)
  const canAssist =
    hasRole('registration_staff', 'clinician') && ASSIST_STATUSES.includes(encounter.status)
  const sessionLive = intake?.status === 'active'

  const canReprint =
    hasRole('facility_admin', 'registration_staff', 'clinician') && Boolean(encounter.report)
  const sheetPrinted = Boolean(encounter.sheet?.printed_at)

  const reprintSheet = async () => {
    setReprinting(true)
    setReprintError(null)
    try {
      await printPdfBlob(await reprintSheetPdf(encounter.id))
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        // Signed out: the session handling takes over, no message here.
      } else if (error instanceof ApiError && error.status === 409) {
        setReprintError('There is no report to print for this visit yet.')
      } else {
        setReprintError('The sheet could not be printed. Please try again.')
      }
    } finally {
      setReprinting(false)
    }
  }

  const issueCode = async () => {
    const result = await action.run(() => encountersApi.newCode(encounter.id))
    if (result.ok) {
      setConfirming(false)
      onChanged(result.value)
    }
  }

  return (
    <Card title="Intake">
      <div className="space-y-4">
        {intake ? (
          <dl className="grid gap-3 text-sm sm:grid-cols-3">
            <div>
              <dt className="text-ink-muted">Session</dt>
              <dd className="font-medium">{SESSION_LABELS[intake.status] ?? intake.status}</dd>
            </div>
            <div>
              <dt className="text-ink-muted">Channel</dt>
              <dd className="font-medium">{CHANNEL_LABELS[intake.channel] ?? intake.channel}</dd>
            </div>
            <div>
              <dt className="text-ink-muted">Respondent</dt>
              <dd className="font-medium capitalize">{intake.respondent ?? '—'}</dd>
            </div>
          </dl>
        ) : (
          <p className="text-sm text-ink-muted">No intake code has been issued for this visit.</p>
        )}

        {intake?.help_requested_at && (
          <Notice tone="warn">
            <span aria-hidden="true">✋ </span>
            <strong>Help requested</strong> at {formatDateTime(intake.help_requested_at, timeZone)}.
            Go to the patient.
          </Notice>
        )}

        {code && (
          <div className="flex flex-col items-center gap-4 rounded-card border border-border bg-surface p-4 sm:flex-row sm:items-start">
            <div className="text-center sm:text-left">
              <p className="text-sm text-ink-muted">Intake code</p>
              {/* aria-label is not allowed on a paragraph: screen readers get spaced-out
                  characters from hidden text instead (WCAG 4.1.2). */}
              <p className="font-mono text-5xl font-bold tracking-[0.25em] text-ink">
                <span aria-hidden="true">{code}</span>
                <span className="sr-only">Intake code {code.split('').join(' ')}</span>
              </p>
              {intake?.expires_at && (
                <p className="mt-1 text-sm text-ink-muted">
                  Valid until {formatDateTime(intake.expires_at, timeZone)}
                </p>
              )}
              {link && <p className="mt-2 text-xs break-all text-ink-muted">{link}</p>}
              {link && isLocalOnly(link) && (
                <p className="mt-1 max-w-xs text-xs text-warn-fg">
                  This QR link points to this computer only, so patient phones cannot open it.
                  Ask IT to set PUBLIC_BASE_URL, or use the kiosk code.
                </p>
              )}
            </div>
            <div className="sm:ml-auto">
              {qrUrl === undefined && <p role="status" className="text-sm text-ink-muted">Drawing QR code…</p>}
              {qrUrl === null && (
                <p className="text-sm text-ink-muted">QR code unavailable. Use the code instead.</p>
              )}
              {qrUrl && (
                <img
                  src={qrUrl}
                  alt="QR code that opens this patient's intake form on their phone"
                  className="h-40 w-40 rounded-md border border-border bg-white p-1"
                />
              )}
            </div>
          </div>
        )}

        <ActionError error={action.error} action="issue intake codes" />
        {reprintError && <Notice tone="warn">{reprintError}</Notice>}

        <div className="flex flex-wrap gap-2">
          {code && (
            <Button variant="secondary" onClick={() => window.print()}>
              Print slip
            </Button>
          )}
          {canReprint && (
            <Button variant="secondary" loading={reprinting} onClick={() => void reprintSheet()}>
              {sheetPrinted ? 'Reprint sheet' : 'Print sheet'}
            </Button>
          )}
          {canIssue && (
            <Button
              variant={code ? 'secondary' : 'primary'}
              loading={action.pending && !confirming}
              onClick={() => (sessionLive ? setConfirming(true) : void issueCode())}
            >
              New code
            </Button>
          )}
          {canAssist && (
            <Link
              to={`/encounters/${encounter.id}/assist`}
              className="inline-flex items-center rounded-md border border-border bg-surface-raised px-3.5 py-2 text-sm font-medium hover:bg-surface"
            >
              Start staff-assisted intake
            </Link>
          )}
        </div>
      </div>

      {code && (
        <IntakeSlip
          facilityName={me?.clinic.name ?? ''}
          token={encounter.token_number}
          code={code}
          qrUrl={qrUrl}
          expiresAt={intake?.expires_at ?? null}
          timeZone={timeZone}
        />
      )}

      {confirming && (
        <Dialog title="Issue a new code?" onClose={() => setConfirming(false)}>
          <p className="text-sm">
            The patient is answering right now. A new code stops the current session on that
            device. Answers already saved are kept.
          </p>
          <ActionError error={action.error} action="issue intake codes" />
          <div className="mt-4 flex flex-wrap gap-2">
            <Button loading={action.pending} onClick={() => void issueCode()}>
              Issue new code
            </Button>
            <Button variant="secondary" disabled={action.pending} onClick={() => setConfirming(false)}>
              Keep current session
            </Button>
          </div>
        </Dialog>
      )}
    </Card>
  )
}
