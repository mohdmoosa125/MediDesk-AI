import { useId, useState } from 'react'
import type { FormEvent } from 'react'
import { Button, Card, Notice } from '../../components/ui'
import { StatusBadge } from '../../components/StatusBadge'
import { ActionError } from '../dashboard/shared/ErrorView'
import { useAction } from '../dashboard/shared/resource'
import { facilityApi } from './api'
import type { Facility, FacilityUpdate } from './api'

/**
 * Voice answers: speech is turned into text that the speaker checks and confirms. Recordings are
 * deleted after transcription unless the Facility keeps them (needs a server folder, a retention
 * policy and the patient's voice consent).
 */
export function VoiceSettingsCard({
  facility,
  onSaved,
}: {
  facility: Facility
  onSaved: (facility: Facility) => void
}) {
  const [enabled, setEnabled] = useState(!!facility.voice_enabled)
  const [retain, setRetain] = useState(!!facility.voice_retain_audio)
  const [saved, setSaved] = useState(false)
  const action = useAction()
  const retainHelpId = useId()
  const provider = facility.stt_provider ?? 'disabled'
  const dirConfigured = !!facility.voice_audio_dir_configured
  const changed = enabled !== !!facility.voice_enabled || retain !== !!facility.voice_retain_audio

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault()
    setSaved(false)
    const body: FacilityUpdate = { voice_enabled: enabled }
    // Retention can only be changed when the server has somewhere to keep recordings.
    if (dirConfigured) body.voice_retain_audio = retain
    const result = await action.run(() => facilityApi.update(body))
    if (result.ok) {
      setSaved(true)
      onSaved(result.value)
    }
  }

  return (
    <Card
      title="Voice answers"
      actions={
        facility.voice_enabled ? (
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
          Patients (and clinicians dictating notes) can speak an answer instead of typing it. The
          spoken text is shown as an editable draft; only the text the person confirms is saved.
          Patients must agree to voice use separately.
        </p>
        <dl>
          <dt className="text-ink-muted">Speech-to-text provider (server setting)</dt>
          <dd className="font-medium">{provider}</dd>
        </dl>
        {provider === 'disabled' && (
          <Notice tone="warn">
            Speech-to-text is disabled on the server. Even when voice answers are on, nobody will be
            offered the microphone until the technical team configures a provider.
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
            <span className="font-medium">Offer voice answers</span>
            <span className="block text-xs text-ink-muted">
              Only for free-text questions. Patients can always type instead.
            </span>
          </span>
        </label>

        <div className="space-y-1">
          <label className="flex items-start gap-2">
            <input
              type="checkbox"
              className="mt-0.5"
              checked={retain}
              disabled={!dirConfigured}
              aria-describedby={retainHelpId}
              onChange={(e) => {
                setSaved(false)
                setRetain(e.target.checked)
              }}
            />
            <span>
              <span className="font-medium">Keep audio recordings</span>
              <span id={retainHelpId} className="block text-xs text-ink-muted">
                {dirConfigured
                  ? 'Off by default: recordings are deleted as soon as they are turned into text.'
                  : 'Not available: the server has no folder for recordings (VOICE_AUDIO_DIR). Recordings are deleted as soon as they are turned into text.'}
              </span>
            </span>
          </label>
          <Notice tone="warn">
            Keep recordings only if the hospital has an approved retention policy for them and the
            patient has given voice consent. Recordings are patient data.
          </Notice>
        </div>

        <ActionError error={action.error} action="change voice settings" />
        {saved && (
          <p role="status" className="text-sm font-medium text-ok-fg">
            <span aria-hidden="true">✓ </span>Voice settings saved.
          </p>
        )}
        <Button type="submit" loading={action.pending} disabled={!changed}>
          Save voice settings
        </Button>
      </form>
    </Card>
  )
}
