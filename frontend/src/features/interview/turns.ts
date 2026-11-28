/** Small helpers for kiosk interview turns (shared by the screen and IntakeFlow). */

/** UI language code for a turn language ('hi', 'hi-IN' → 'hi'; otherwise 'en'). */
export function turnUiLanguage(language: string | null | undefined): 'hi' | 'en' {
  return language?.toLowerCase().startsWith('hi') ? 'hi' : 'en'
}

/** Answer choices without empty or repeated entries (AI output is not trusted to be clean). */
export function cleanChoices(choices: readonly string[] | null | undefined): string[] {
  const seen = new Set<string>()
  const result: string[] = []
  for (const raw of choices ?? []) {
    const choice = typeof raw === 'string' ? raw.trim() : ''
    if (!choice || seen.has(choice)) continue
    seen.add(choice)
    result.push(choice)
  }
  return result
}

/** One answer option of a follow-up, paired across both languages by its index. */
export interface TurnChoice {
  /** Index in the turn's own `choices` (sent as `choice_index`). */
  index: number
  /** The option in the turn's original language (sent as `value.choice`). */
  value: string
  /** Shown as the primary label. */
  label: string
  /** Shown underneath in the other language (null = none). */
  other: string | null
}

/** What a follow-up shows: the primary text (session language when stored) and the other one. */
export interface TurnDisplay {
  question: string
  lang: 'hi' | 'en'
  otherQuestion: string | null
  otherLang: 'hi' | 'en' | null
  choices: TurnChoice[]
}

interface TurnTexts {
  question: string
  choices: readonly string[] | null | undefined
  language: string | null | undefined
  translation?: {
    language: string
    question: string
    choices: readonly string[] | null | undefined
  } | null
}

/**
 * Which stored text of a follow-up to show (story 9). The text in the session language is the
 * primary one: the original question when it was asked in that language, otherwise the
 * translation when there is one. The other text is shown underneath only when `showOther`.
 * A translation that does not pair up with the original (same language, empty question, other
 * number of choices) is never shown.
 */
export function turnDisplay(turn: TurnTexts, primary: string, showOther: boolean): TurnDisplay {
  const originalLang = turnUiLanguage(turn.language)
  const originalChoices = turn.choices ?? []
  const raw = turn.translation
  const translation =
    raw &&
    typeof raw.question === 'string' &&
    raw.question.trim() !== '' &&
    turnUiLanguage(raw.language) !== originalLang &&
    (raw.choices ?? []).length === originalChoices.length
      ? { lang: turnUiLanguage(raw.language), question: raw.question.trim(), choices: raw.choices ?? [] }
      : null
  const swap = !!translation && translation.lang === turnUiLanguage(primary)
  const original = { lang: originalLang, question: turn.question, choices: originalChoices }
  const shown = swap && translation ? translation : original
  const other = swap ? original : translation
  const otherShown = showOther ? other : null

  const seen = new Set<string>()
  const choices: TurnChoice[] = []
  originalChoices.forEach((rawChoice, index) => {
    const value = typeof rawChoice === 'string' ? rawChoice.trim() : ''
    if (!value || seen.has(value)) return
    seen.add(value)
    const label = String(shown.choices[index] ?? '').trim() || value
    const otherLabel = otherShown ? String(otherShown.choices[index] ?? '').trim() : ''
    choices.push({ index, value, label, other: otherLabel && otherLabel !== label ? otherLabel : null })
  })
  return {
    question: shown.question,
    lang: shown.lang,
    otherQuestion: otherShown ? otherShown.question : null,
    otherLang: otherShown ? otherShown.lang : null,
    choices,
  }
}
