/**
 * Bilingual patient screens (story 9): every scripted text is shown in the session (primary)
 * language, and — when the Facility offers both Hindi and English — also in the other language,
 * smaller and underneath, marked with its own `lang` so screen readers switch voice.
 *
 * Only the second display language is held in context; the primary language stays a prop of
 * each component (as before). With no second language every helper renders exactly the
 * monolingual output.
 */
import { useContext } from 'react'
import type { ReactNode } from 'react'
import { SecondaryLanguageContext, useBilingual, type UiLanguage } from './bilingualText'
import type { UiStrings } from './strings'

export function SecondaryLanguage({
  value,
  children,
}: {
  value: UiLanguage | null
  children: ReactNode
}) {
  return (
    <SecondaryLanguageContext.Provider value={value}>{children}</SecondaryLanguageContext.Provider>
  )
}

/**
 * Primary text with the other-language text underneath (smaller). Renders `children` alone when
 * there is no other text. The space between the halves keeps the accessible name readable
 * ("आगे Next"); flex layout ignores it visually.
 */
export function Bi({
  children,
  other,
  otherLang,
  center = false,
  className = '',
}: {
  children: ReactNode
  other?: string | null
  /** Language of `other`; default: the second display language from context. */
  otherLang?: string | null
  center?: boolean
  className?: string
}) {
  const contextLang = useContext(SecondaryLanguageContext)
  const lang = otherLang ?? contextLang
  if (!other || !lang) return <>{children}</>
  return (
    <span
      className={`inline-flex flex-col leading-snug ${center ? 'items-center text-center' : 'items-start'} ${className}`}
    >
      <span>{children}</span>{' '}
      <span lang={lang} className="mt-0.5 text-[0.75em] font-normal">
        {other}
      </span>
    </span>
  )
}

type StringKey = {
  [K in keyof UiStrings]: UiStrings[K] extends string ? K : never
}[keyof UiStrings]

/** A UI string (`t[k]`) with its other-language version underneath. */
export function UiText({ t, k, center }: { t: UiStrings; k: StringKey; center?: boolean }) {
  const { t2 } = useBilingual()
  return (
    <Bi other={t2 ? t2[k] : null} center={center}>
      {t[k]}
    </Bi>
  )
}
