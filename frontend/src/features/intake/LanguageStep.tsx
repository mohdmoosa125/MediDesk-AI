import { PatientButton, StepHeading } from './PatientUi'
import { EN, HI, LANGUAGE_NAMES } from './strings'

/** Language choice. Shown bilingually because the patient has not chosen a language yet. */
export function LanguageStep({
  languages,
  displayName,
  tokenNumber,
  busy,
  onChoose,
}: {
  languages: string[]
  displayName: string
  tokenNumber: string
  busy: boolean
  onChoose: (language: string) => void
}) {
  const choices = languages.length > 0 ? languages : ['en', 'hi']
  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <p className="font-semibold">{EN.greeting(displayName, tokenNumber)}</p>
        <p className="text-[0.85em] text-ink-muted">{EN.notYou}</p>
        <p lang="hi" className="text-[0.85em] text-ink-muted">
          {HI.notYou}
        </p>
      </div>
      <StepHeading>
        {EN.chooseLanguage} / <span lang="hi">{HI.chooseLanguage}</span>
      </StepHeading>
      <div className="grid gap-3 sm:grid-cols-2">
        {choices.map((code) => (
          <PatientButton
            key={code}
            tone="secondary"
            lang={code}
            disabled={busy}
            className="min-h-16 text-[1.1em]"
            onClick={() => onChoose(code)}
          >
            {LANGUAGE_NAMES[code] ?? code}
          </PatientButton>
        ))}
      </div>
    </div>
  )
}
