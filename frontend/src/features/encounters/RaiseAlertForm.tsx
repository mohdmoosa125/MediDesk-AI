import { useState } from 'react'
import type { FormEvent } from 'react'
import { Button, Field, Notice, inputClass } from '../../components/ui'
import { ActionError } from '../dashboard/shared/ErrorView'
import { useAction } from '../dashboard/shared/resource'
import { encountersApi } from './api'

/** Manual safety alert for this visit. Any staff role may raise one. */
export function RaiseAlertForm({ encounterId, onRaised }: { encounterId: string; onRaised: () => void }) {
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState('')
  const [reasonError, setReasonError] = useState<string | null>(null)
  const [raised, setRaised] = useState(false)
  const action = useAction()

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault()
    const text = reason.trim()
    if (text.length < 3) {
      setReasonError('Describe what you saw (at least 3 characters).')
      return
    }
    setReasonError(null)
    const result = await action.run(() => encountersApi.raiseAlert(encounterId, text))
    if (result.ok) {
      setRaised(true)
      setOpen(false)
      setReason('')
      onRaised()
    }
  }

  if (!open) {
    return (
      <div className="space-y-2">
        {raised && (
          <Notice tone="info">
            <span aria-hidden="true">▲ </span>Alert raised. It now shows on the Alerts page for
            responders. Follow the hospital&apos;s escalation procedure as well.
          </Notice>
        )}
        <Button
          variant="danger"
          onClick={() => {
            setRaised(false)
            setOpen(true)
          }}
        >
          Raise alert
        </Button>
      </div>
    )
  }

  return (
    <form noValidate onSubmit={(e) => void onSubmit(e)} className="space-y-3" aria-label="Raise a safety alert">
      <Field label="What is the concern?" required error={reasonError}>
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
      <ActionError error={action.error} action="raise alerts" />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="danger" loading={action.pending}>
          Send alert
        </Button>
        <Button variant="secondary" disabled={action.pending} onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
    </form>
  )
}
