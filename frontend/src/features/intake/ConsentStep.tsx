import { useId } from 'react'
import { UiText } from './Bilingual'
import { useBilingual } from './bilingualText'
import { InfoStrip, PatientButton, StepHeading } from './PatientUi'
import { localized, type UiStrings } from './strings'
import type { IntakeSessionView } from './types'

/** Privacy notice with Accept / Decline. Declining never blocks care. */
export function ConsentStep({
  notice,
  language,
  t,
  busy,
  onDecide,
}: {
  notice: IntakeSessionView['consent']['notice']
  language: string
  t: UiStrings
  busy: 'accepted' | 'declined' | null
  onDecide: (decision: 'accepted' | 'declined') => void
}) {
  const { other, lang2 } = useBilingual()
  const text = localized(notice.texts, language)
  // Story 9: the full notice in the session language, then the full notice in the other
  // language below it (same scroll region, separated by a rule). Not interleaved paragraph by
  // paragraph: the two texts need not have the same paragraphs.
  const otherText = other(notice.texts, language)
  const titleId = useId()
  return (
    <div className="space-y-5">
      <StepHeading id={titleId}>
        <UiText t={t} k="consentTitle" />
      </StepHeading>
      {notice.is_sample && (
        <InfoStrip tone="warn">
          <UiText t={t} k="sampleNotice" />
        </InfoStrip>
      )}
      {/* Scrollable notice: focusable so it can be scrolled with the keyboard (WCAG 2.1.1). */}
      <div
        role="region"
        aria-labelledby={titleId}
        tabIndex={0}
        className="max-h-[50vh] space-y-3 overflow-y-auto rounded-lg border-2 border-border-strong bg-surface-raised p-4"
      >
        {text.split(/\n\s*\n/).map((paragraph, index) => (
          <p key={index} className="whitespace-pre-line">
            {paragraph}
          </p>
        ))}
        {otherText && lang2 && (
          <div lang={lang2} className="space-y-3 border-t-2 border-border pt-3 text-[0.9em]">
            {otherText.split(/\n\s*\n/).map((paragraph, index) => (
              <p key={index} className="whitespace-pre-line">
                {paragraph}
              </p>
            ))}
          </div>
        )}
      </div>
      <div className="flex flex-col gap-3 sm:flex-row">
        <PatientButton
          busy={busy === 'accepted'}
          disabled={busy !== null}
          className="flex-1"
          onClick={() => onDecide('accepted')}
        >
          <UiText t={t} k="accept" center />
        </PatientButton>
        <PatientButton
          tone="secondary"
          busy={busy === 'declined'}
          disabled={busy !== null}
          className="flex-1"
          onClick={() => onDecide('declined')}
        >
          <UiText t={t} k="decline" center />
        </PatientButton>
      </div>
    </div>
  )
}
