import { Bi, UiText } from './Bilingual'
import { useBilingual } from './bilingualText'
import { PatientButton } from './PatientUi'
import { localized, type UiStrings } from './strings'
import type { SafetyInstructionItem } from './types'

/**
 * A deterministic safety-rule instruction. Shown prominently and kept on screen until the
 * patient taps "I understand". It tells the patient what to do; it never reassures.
 */
export function SafetyInstruction({
  items,
  language,
  t,
  onAcknowledge,
}: {
  items: SafetyInstructionItem[]
  language: string
  t: UiStrings
  onAcknowledge: () => void
}) {
  const { other } = useBilingual()
  // Several rules can share one instruction; show each distinct text once. The other language
  // comes from the same approved rule text (never an AI translation).
  const texts = Array.from(
    new Map(
      items.map((item) => [localized(item.text, language), other(item.text, language)] as const),
    ),
  )
  const placeholder = items.some((item) => item.is_placeholder)
  return (
    <section
      role="alert"
      aria-labelledby="safety-instruction-title"
      className="rounded-card border-4 border-danger-fg bg-danger-bg p-5 text-danger-fg"
    >
      <h2 id="safety-instruction-title" className="text-[1.2em] font-bold">
        <UiText t={t} k="safetyTitle" />
      </h2>
      {texts.map(([text, otherText]) => (
        <p key={text} className="mt-2 text-[1.1em] font-semibold">
          <Bi other={otherText}>{text}</Bi>
        </p>
      ))}
      {placeholder && (
        <p className="mt-2 text-[0.75em] font-medium">
          <UiText t={t} k="safetyPlaceholder" />
        </p>
      )}
      <PatientButton className="mt-4 w-full sm:w-auto" onClick={onAcknowledge}>
        <UiText t={t} k="understand" center />
      </PatientButton>
    </section>
  )
}
