/** Story 9: helpers for the bilingual patient screens (components live in Bilingual.tsx). */
import { createContext, useContext } from 'react'
import { localized, stringsFor, type UiStrings } from './strings'
import type { LocalizedText } from './types'

export type UiLanguage = 'en' | 'hi'

export const SecondaryLanguageContext = createContext<UiLanguage | null>(null)

/** The second display language for `primary`, or null (monolingual). Only Hindi/English pair. */
export function secondaryLanguageFor(
  primary: string | null | undefined,
  other: string | null | undefined,
): UiLanguage | null {
  if (other !== 'en' && other !== 'hi') return null
  if (primary !== 'en' && primary !== 'hi') return null
  return other === primary ? null : other
}

export interface BilingualHelpers {
  /** The second display language (null = monolingual). */
  lang2: UiLanguage | null
  /** UI strings in the second language (null = monolingual). */
  t2: UiStrings | null
  /**
   * The second-language text of a questionnaire/rule text, or null when there is none (no
   * second language, text missing in it, or identical to what is shown as primary).
   */
  other: (text: LocalizedText | null | undefined, primary: string) => string | null
}

export function useBilingual(): BilingualHelpers {
  const lang2 = useContext(SecondaryLanguageContext)
  return {
    lang2,
    t2: lang2 ? stringsFor(lang2) : null,
    other: (text, primary) => {
      if (!lang2 || !text) return null
      const value = text[lang2]
      return value && value !== localized(text, primary) ? value : null
    },
  }
}

/** Accessible name in both languages ("Change बदलें: …"), for aria-labels. */
export function bothLabels(primary: string, other: string | null | undefined): string {
  return other && other !== primary ? `${primary} ${other}` : primary
}
