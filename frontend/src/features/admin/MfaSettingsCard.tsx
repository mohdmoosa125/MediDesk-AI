import { useState } from 'react'
import { Link } from 'react-router'
import { Button, Card, Notice } from '../../components/ui'
import { StatusBadge } from '../../components/StatusBadge'
import { ActionError } from '../dashboard/shared/ErrorView'
import { useAction } from '../dashboard/shared/resource'
import { facilityApi } from './api'
import type { Facility } from './api'

/** Facility policy: two-step sign-in (authenticator app code) for admins and approving clinicians. */
export function MfaSettingsCard({
  facility,
  onSaved,
}: {
  facility: Facility
  onSaved: (facility: Facility) => void
}) {
  const required = !!facility.mfa_required
  const [confirming, setConfirming] = useState(false)
  const [saved, setSaved] = useState<string | null>(null)
  const action = useAction()

  const save = async (next: boolean) => {
    setSaved(null)
    const result = await action.run(() => facilityApi.update({ mfa_required: next }))
    if (result.ok) {
      setConfirming(false)
      setSaved(next ? 'Two-step sign-in is now required.' : 'Two-step sign-in is no longer required.')
      onSaved(result.value)
    }
  }

  return (
    <Card
      title="Two-step sign-in"
      actions={
        required ? (
          <StatusBadge tone="ok">
            <span aria-hidden="true">●</span>Required
          </StatusBadge>
        ) : (
          <StatusBadge tone="neutral">
            <span aria-hidden="true">○</span>Optional
          </StatusBadge>
        )
      }
    >
      <div className="space-y-4 text-sm">
        <p className="text-ink-muted">
          Two-step sign-in asks for a 6-digit code from an authenticator app on the person's phone
          after the password. It protects accounts that can change settings or approve reports.
          Anyone can turn it on for themselves under My security.
        </p>
        <p>
          <span className="font-medium">Require it for Facility Admins and all clinicians (anyone who can approve reports).</span>{' '}
          Those users who have not set it up yet must set it up at their next sign-in and cannot use
          MediDesk until they do.
        </p>
        <ActionError error={action.error} action="change sign-in settings" />
        {saved && (
          <p role="status" className="font-medium text-ok-fg">
            <span aria-hidden="true">✓ </span>
            {saved}
          </p>
        )}
        {required ? (
          <Button variant="secondary" loading={action.pending} onClick={() => void save(false)}>
            Stop requiring two-step sign-in
          </Button>
        ) : !confirming ? (
          <Button
            onClick={() => {
              setSaved(null)
              setConfirming(true)
            }}
          >
            Require two-step sign-in
          </Button>
        ) : (
          <div className="space-y-3">
            <Notice tone="warn">
              This includes you. If you have not set up two-step sign-in yet, do it first in{' '}
              <Link to="/account/security" className="font-medium underline">
                My security
              </Link>
              , or you will be asked to set it up before you can continue. Make sure every Facility
              Admin and clinician has a phone with an authenticator app.
            </Notice>
            <div className="flex flex-wrap gap-2">
              <Button loading={action.pending} onClick={() => void save(true)}>
                Confirm: require two-step sign-in
              </Button>
              <Button variant="secondary" disabled={action.pending} onClick={() => setConfirming(false)}>
                Cancel
              </Button>
            </div>
          </div>
        )}
      </div>
    </Card>
  )
}
