import { useState } from 'react'
import type { FormEvent } from 'react'
import { Button, Card, Notice } from '../../components/ui'
import { StatusBadge } from '../../components/StatusBadge'
import { ActionError } from '../dashboard/shared/ErrorView'
import { useAction } from '../dashboard/shared/resource'
import { facilityApi } from './api'
import type { Facility } from './api'

/**
 * Kiosk AI interview: after the main complaint the kiosk asks a few AI-written follow-up
 * questions. When the interviewer cannot run (AI off, quality test missing, ...) the kiosk uses
 * the fixed questions only, so a switch that is on but cannot run is shown with the reason.
 */
export function KioskInterviewCard({
  facility,
  onSaved,
}: {
  facility: Facility
  onSaved: (facility: Facility) => void
}) {
  const [enabled, setEnabled] = useState(!!facility.kiosk_interview_enabled)
  const [saved, setSaved] = useState(false)
  const action = useAction()
  const status = facility.kiosk_interview_status
  const changed = enabled !== !!facility.kiosk_interview_enabled
  const blocked = !!facility.kiosk_interview_enabled && status != null && !status.can_run

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault()
    setSaved(false)
    const result = await action.run(() =>
      facilityApi.update({ kiosk_interview_enabled: enabled }),
    )
    if (result.ok) {
      setSaved(true)
      onSaved(result.value)
    }
  }

  return (
    <Card
      title="Kiosk interview"
      actions={
        facility.kiosk_interview_enabled ? (
          <StatusBadge tone="info">
            <span aria-hidden="true">●</span>On
          </StatusBadge>
        ) : (
          <StatusBadge tone="neutral">
            <span aria-hidden="true">○</span>Off
          </StatusBadge>
        )
      }
    >
      <form noValidate onSubmit={(e) => void onSubmit(e)} className="space-y-4 text-sm">
        <p className="text-ink-muted">
          After the main complaint, the kiosk asks a few follow-up questions written by AI under
          safety rules. If the AI cannot be used, the kiosk asks the fixed questions instead.
        </p>
        {blocked && (
          <Notice tone="warn">
            The kiosk will use the fixed questions only:{' '}
            {status?.message ?? 'the AI interviewer cannot run right now.'}
          </Notice>
        )}
        <label className="flex items-start gap-2">
          <input
            type="checkbox"
            className="mt-0.5"
            checked={enabled}
            onChange={(e) => {
              setSaved(false)
              setEnabled(e.target.checked)
            }}
          />
          <span>
            <span className="font-medium">Ask AI follow-up questions on the kiosk</span>
            <span className="block text-xs text-ink-muted">
              Kiosk only. The answers go on the printed patient sheet for the doctor.
            </span>
          </span>
        </label>
        <ActionError error={action.error} action="change kiosk interview settings" />
        {saved && (
          <p role="status" className="text-sm font-medium text-ok-fg">
            <span aria-hidden="true">✓ </span>Kiosk interview settings saved.
          </p>
        )}
        <Button type="submit" loading={action.pending} disabled={!changed}>
          Save kiosk interview settings
        </Button>
      </form>
    </Card>
  )
}
