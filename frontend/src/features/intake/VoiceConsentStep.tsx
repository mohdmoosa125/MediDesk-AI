import { Bi } from './Bilingual'
import { useBilingual } from './bilingualText'
import { PatientButton, StepHeading } from './PatientUi'
import type { UiStrings } from './strings'

/**
 * Asks for agreement to voice answers (separate from the privacy consent). Shown only when the
 * Facility has voice switched on and this session has not decided yet. Says honestly whether
 * the recording is deleted or kept. Typing is always offered and is the safe default.
 * Staff-assisted intake addresses the staff member, who asks the patient.
 */
export function VoiceConsentStep({
  t,
  retainAudio,
  staffAssisted,
  busy,
  onDecide,
}: {
  t: UiStrings
  retainAudio: boolean
  staffAssisted: boolean
  busy: 'accepted' | 'declined' | null
  onDecide: (decision: 'accepted' | 'declined') => void
}) {
  const { t2 } = useBilingual()
  const pick = (s: UiStrings) =>
    staffAssisted
      ? {
          title: s.voiceConsentStaffTitle,
          lines: [
            s.voiceConsentStaffIntro,
            s.voiceConsentStaffHow,
            retainAudio ? s.voiceAudioKeptStaff : s.voiceAudioDeletedStaff,
          ],
          accept: s.voiceAcceptStaff,
          decline: s.voiceDeclineStaff,
        }
      : {
          title: s.voiceConsentTitle,
          lines: [
            s.voiceConsentIntro,
            s.voiceConsentHow,
            retainAudio ? s.voiceAudioKept : s.voiceAudioDeleted,
            s.voiceConsentTypeInstead,
          ],
          accept: s.voiceAccept,
          decline: s.voiceDecline,
        }
  const text = pick(t)
  const other = t2 ? pick(t2) : null
  return (
    <div className="space-y-5">
      <StepHeading>
        <Bi other={other?.title}>{text.title}</Bi>
      </StepHeading>
      <div className="space-y-3 rounded-lg border border-border bg-surface-raised p-4 text-[0.9em]">
        {text.lines.map((line, index) => (
          <p key={line}>
            <Bi other={other?.lines[index]}>{line}</Bi>
          </p>
        ))}
      </div>
      {staffAssisted && (
        <p className="rounded-lg border-2 border-warn-fg/50 bg-warn-bg px-4 py-2 font-semibold text-warn-fg">
          {t.voiceConsentStaffAsk}
        </p>
      )}
      <div className="flex flex-col gap-3 sm:flex-row">
        <PatientButton
          busy={busy === 'accepted'}
          disabled={busy !== null}
          className="flex-1"
          onClick={() => onDecide('accepted')}
        >
          <Bi other={other?.accept} center>
            {text.accept}
          </Bi>
        </PatientButton>
        <PatientButton
          tone="secondary"
          busy={busy === 'declined'}
          disabled={busy !== null}
          className="flex-1"
          onClick={() => onDecide('declined')}
        >
          <Bi other={other?.decline} center>
            {text.decline}
          </Bi>
        </PatientButton>
      </div>
    </div>
  )
}
