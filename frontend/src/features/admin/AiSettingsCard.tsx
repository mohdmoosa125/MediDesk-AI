import { useState } from 'react'
import type { FormEvent } from 'react'
import { Button, Card, Field, Notice, inputClass } from '../../components/ui'
import { StatusBadge } from '../../components/StatusBadge'
import { formatDateTime } from '../../lib/format'
import { ActionError } from '../dashboard/shared/ErrorView'
import { errorCode } from '../dashboard/shared/errors'
import { useAction, useTimeZone } from '../dashboard/shared/resource'
import { facilityApi } from './api'
import type { Facility } from './api'

/** Hosted AI may only be enabled once a data processing agreement (DPA) reference is recorded. */
export function AiSettingsCard({
  facility,
  onSaved,
}: {
  facility: Facility
  onSaved: (facility: Facility) => void
}) {
  const timeZone = useTimeZone()
  const [reference, setReference] = useState(facility.ai_dpa_reference ?? '')
  const [problem, setProblem] = useState<string | null>(null)
  const [confirmOff, setConfirmOff] = useState(false)
  const action = useAction()

  const enable = async (event: FormEvent) => {
    event.preventDefault()
    if (!reference.trim()) {
      setProblem('Enter the DPA reference before enabling AI.')
      return
    }
    setProblem(null)
    const result = await action.run(() => facilityApi.setAi(true, reference.trim()))
    if (result.ok) onSaved(result.value)
  }

  const disable = async () => {
    const result = await action.run(() => facilityApi.setAi(false))
    if (result.ok) {
      setConfirmOff(false)
      onSaved(result.value)
    }
  }

  return (
    <Card
      title="AI drafting"
      actions={
        facility.ai_enabled ? (
          <StatusBadge tone="info">
            <span aria-hidden="true">●</span>Enabled
          </StatusBadge>
        ) : (
          <StatusBadge tone="neutral">
            <span aria-hidden="true">○</span>Disabled
          </StatusBadge>
        )
      }
    >
      <div className="space-y-4 text-sm">
        <p className="text-ink-muted">
          AI drafts are always labelled and always need clinician review. A hosted AI provider may
          only be used after the hospital records its data processing agreement (DPA). Without it,
          staff see the Basic Draft (answers as given).
        </p>
        <dl className="grid gap-3 sm:grid-cols-3">
          <div>
            <dt className="text-ink-muted">Provider (server setting)</dt>
            <dd className="font-medium">{facility.ai_provider}</dd>
          </div>
          <div>
            <dt className="text-ink-muted">DPA reference</dt>
            <dd className="font-medium">{facility.ai_dpa_reference ?? 'Not recorded'}</dd>
          </div>
          <div>
            <dt className="text-ink-muted">Recorded</dt>
            <dd className="font-medium">{formatDateTime(facility.ai_dpa_recorded_at, timeZone)}</dd>
          </div>
        </dl>
        {facility.demo_mode && (
          <Notice tone="warn">Demo mode is on: only the offline mock provider runs, on synthetic data.</Notice>
        )}

        {facility.ai_enabled ? (
          <div className="space-y-3">
            <ActionError error={action.error} action="change AI settings" />
            {!confirmOff ? (
              <Button variant="secondary" onClick={() => setConfirmOff(true)}>
                Disable AI drafting
              </Button>
            ) : (
              <div className="flex flex-wrap items-center gap-2">
                <span>New drafts will use the Basic Draft only.</span>
                <Button variant="danger" loading={action.pending} onClick={() => void disable()}>
                  Confirm disable
                </Button>
                <Button variant="secondary" disabled={action.pending} onClick={() => setConfirmOff(false)}>
                  Cancel
                </Button>
              </div>
            )}
          </div>
        ) : (
          <form noValidate onSubmit={(e) => void enable(e)} className="space-y-3">
            <Field
              label="DPA reference"
              required
              error={problem}
              hint="Reference of the signed data processing agreement approved by the hospital"
            >
              {(props) => (
                <input
                  {...props}
                  className={inputClass}
                  value={reference}
                  onChange={(e) => setReference(e.target.value)}
                />
              )}
            </Field>
            {errorCode(action.error) === 'quality_suite_required' ? (
              <div role="alert">
                <Notice tone="warn">
                  <p className="font-semibold">Run the AI quality suite first</p>
                  <p className="mt-1">
                    This AI provider and model have not passed the AI quality suite yet, so AI
                    drafting cannot be turned on. Use “Run quality suite” in the AI quality suite
                    section. When the latest run has passed, try again.
                  </p>
                </Notice>
              </div>
            ) : (
              <ActionError error={action.error} action="change AI settings" />
            )}
            <Button type="submit" loading={action.pending}>
              Enable AI drafting
            </Button>
          </form>
        )}
      </div>
    </Card>
  )
}
