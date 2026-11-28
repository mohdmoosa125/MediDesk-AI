import { bothLabels, type UiLanguage } from './bilingualText'
import { PatientButton } from './PatientUi'
import { LANGUAGE_NAMES, stringsFor } from './strings'

/**
 * Story 9: "हिन्दी | English" switch in the patient header. Each half is named in its own script
 * and marked with its own `lang`; the chosen one is pressed. The caller posts the change and
 * keeps the step and every answer.
 */
export function LanguageSwitch({
  language,
  other,
  disabled,
  onSwitch,
}: {
  language: string
  other: UiLanguage
  disabled: boolean
  onSwitch: (language: UiLanguage) => void
}) {
  const codes = (['hi', 'en'] as const).filter((code) => code === language || code === other)
  const label = bothLabels(stringsFor(language).languageSwitch, stringsFor(other).languageSwitch)
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-2">
      {codes.map((code) => (
        <PatientButton
          key={code}
          tone="quiet"
          lang={code}
          aria-pressed={code === language}
          disabled={disabled}
          onClick={() => {
            if (code !== language) onSwitch(code)
          }}
        >
          {LANGUAGE_NAMES[code]}
        </PatientButton>
      ))}
    </div>
  )
}
