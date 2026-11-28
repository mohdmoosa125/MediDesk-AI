import { LANGUAGE_NAMES } from './api'

/**
 * A language's name, e.g. "हिन्दी (Hindi)". The name in its own script carries its own `lang`
 * (WCAG 3.1.2), so a screen reader reads हिन्दी with a Hindi voice instead of spelling it out.
 */
export function LanguageLabel({ code }: { code: string }) {
  const full = LANGUAGE_NAMES[code] ?? code
  const match = /^(.*?) \((.*)\)$/.exec(full)
  if (!match || code === 'en') return <>{full}</>
  return (
    <>
      <span lang={code}>{match[1]}</span> ({match[2]})
    </>
  )
}
