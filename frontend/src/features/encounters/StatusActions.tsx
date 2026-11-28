import { useState } from 'react'
import type { FormEvent } from 'react'
import { Button, Card, Field, Notice, inputClass } from '../../components/ui'
import { Dialog } from '../dashboard/shared/Dialog'
import { ActionError } from '../dashboard/shared/ErrorView'
import { errorCode } from '../dashboard/shared/errors'
import { useAction } from '../dashboard/shared/resource'
import { encountersApi } from './api'
import type { EncounterDetail, EncounterStatus } from './api'

type Pending = { to: EncounterStatus; title: string; reasonRequired: boolean; confirm: string }

const CANCEL: Pending = {
  to: 'cancelled',
  title: 'Cancel this visit?',
  reasonRequired: true,
  confirm: 'Cancel visit',
}
const MANUAL: Pending = {
  to: 'manual_intake',
  title: 'Switch to manual intake?',
  reasonRequired: false,
  confirm: 'Switch to manual intake',
}
const WAITING: Pending = {
  to: 'waiting_for_intake',
  title: 'Return to waiting for intake?',
  reasonRequired: false,
  confirm: 'Return to waiting',
}

/** Visit status changes: cancel (reason required), manual intake, back to waiting. */
export function StatusActions({
  encounter,
  onChanged,
  onStale,
}: {
  encounter: EncounterDetail
  onChanged: (next: EncounterDetail) => void
  onStale: () => void
}) {
  const [pending, setPending] = useState<Pending | null>(null)
  const [stale, setStale] = useState(false)
  const s = encounter.status

  const options: Pending[] = []
  if (['waiting_for_intake', 'intake_in_progress', 'needs_staff_assistance'].includes(s))
    options.push(MANUAL)
  if (['manual_intake', 'needs_staff_assistance'].includes(s)) options.push(WAITING)
  if (s !== 'cancelled' && s !== 'reviewed') options.push(CANCEL)

  if (options.length === 0 && !stale) return null

  return (
    <Card title="Visit actions">
      {stale && (
        <div className="mb-3">
          <Notice tone="warn">
            <span aria-hidden="true">↻ </span>
            Someone else changed this visit. The latest details are now shown; check them and try
            again.
          </Notice>
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {options.map((option) => (
          <Button
            key={option.to}
            variant={option.to === 'cancelled' ? 'danger' : 'secondary'}
            onClick={() => {
              setStale(false)
              setPending(option)
            }}
          >
            {option.confirm}
          </Button>
        ))}
      </div>
      {pending && (
        <StatusDialog
          encounter={encounter}
          option={pending}
          onClose={() => setPending(null)}
          onDone={(next) => {
            setPending(null)
            onChanged(next)
          }}
          onStale={() => {
            setPending(null)
            setStale(true)
            onStale()
          }}
        />
      )}
    </Card>
  )
}

function StatusDialog({
  encounter,
  option,
  onClose,
  onDone,
  onStale,
}: {
  encounter: EncounterDetail
  option: Pending
  onClose: () => void
  onDone: (next: EncounterDetail) => void
  onStale: () => void
}) {
  const [reason, setReason] = useState('')
  const [reasonError, setReasonError] = useState<string | null>(null)
  const action = useAction()

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault()
    const text = reason.trim()
    if (option.reasonRequired && text.length < 3) {
      setReasonError('Enter a reason (at least 3 characters).')
      return
    }
    setReasonError(null)
    const result = await action.run(() =>
      encountersApi.changeStatus(encounter.id, {
        to_status: option.to,
        row_version: encounter.row_version,
        ...(text ? { reason: text } : {}),
      }),
    )
    if (result.ok) onDone(result.value)
    // Stale row_version: the parent reloads the visit and explains what happened.
    else if (errorCode(result.error) === 'stale') onStale()
  }

  return (
    <Dialog title={option.title} onClose={onClose}>
      <form noValidate onSubmit={(e) => void onSubmit(e)} className="space-y-4">
        <Field
          label={option.reasonRequired ? 'Reason' : 'Reason (optional)'}
          required={option.reasonRequired}
          error={reasonError}
        >
          {(props) => (
            <textarea
              {...props}
              rows={3}
              maxLength={500}
              className={inputClass}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          )}
        </Field>
        <ActionError error={action.error} action="change visit status" />
        <div className="flex flex-wrap gap-2">
          <Button
            type="submit"
            variant={option.to === 'cancelled' ? 'danger' : 'primary'}
            loading={action.pending}
          >
            {option.confirm}
          </Button>
          <Button variant="secondary" disabled={action.pending} onClick={onClose}>
            Go back
          </Button>
        </div>
      </form>
    </Dialog>
  )
}
