/** Client-side checks that mirror the server's rules (the server still decides). */
import { PREFIX_MARK, PREFIX_MIN_CHARS, parsePhrase } from '../intake/rules'

export function passwordProblem(password: string): string | null {
  if (password.length < 10) return 'Use at least 10 characters.'
  if (password.toLowerCase() === password || password.toUpperCase() === password)
    return 'Use both upper-case and lower-case letters.'
  if (!/\d/.test(password)) return 'Include at least one number.'
  return null
}

export function usernameProblem(username: string): string | null {
  if (!/^[a-z0-9._-]{3,64}$/.test(username))
    return 'Use 3–64 lower-case letters, numbers, ".", "_" or "-".'
  return null
}

/** Phrases a patient instruction must never contain (mirrors the server's refusal list). */
export const REASSURANCE_PHRASES = [
  'you are safe',
  'no need',
  'nothing serious',
  'not an emergency',
  'not urgent',
  "don't worry",
  'do not worry',
]

export function reassuranceProblem(text: string): string | null {
  const lower = text.toLowerCase()
  const found = REASSURANCE_PHRASES.find((phrase) => lower.includes(phrase))
  return found ? `Remove reassuring wording ("${found}"). Tell the patient what to do instead.` : null
}

/** Same limits as the server for `mentions_any` phrase lists (one phrase per line). */
export const MAX_PHRASES = 50
const PHRASE_MIN = 2
const PHRASE_MAX = 60

export function phraseLines(text: string): string[] {
  return text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
}

/**
 * Every problem with a phrase list (same checks as the server): 1–50 phrases, each 2–60
 * characters after normalisation, no duplicates, `*` only once at the very end with at least
 * 3 letters before it. Empty list = valid.
 */
export function phrasesProblems(phrases: string[]): string[] {
  if (phrases.length === 0) return ['Enter at least one word or phrase (one per line).']
  if (phrases.length > MAX_PHRASES) return [`Use at most ${MAX_PHRASES} words or phrases.`]
  const problems: string[] = []
  const seen = new Set<string>()
  for (const phrase of phrases) {
    const trimmed = phrase.trim()
    const shown = trimmed.slice(0, PHRASE_MAX)
    const { tokens, prefix } = parsePhrase(phrase)
    const normal = tokens.join(' ')
    if (trimmed.replace(/\*+$/, '').includes(PREFIX_MARK) || trimmed.endsWith('**'))
      problems.push(`Use "*" only once, at the end of a word or phrase ("${shown}").`)
    else if (normal.length < PHRASE_MIN || normal.length > PHRASE_MAX)
      problems.push(`Each word or phrase needs ${PHRASE_MIN}–${PHRASE_MAX} characters ("${shown}").`)
    else if (prefix && tokens[tokens.length - 1].length < PREFIX_MIN_CHARS)
      problems.push(`Put at least ${PREFIX_MIN_CHARS} letters before "*" ("${shown}").`)
    else if (seen.has(`${normal}|${prefix}`)) problems.push(`"${shown}" is listed twice.`)
    seen.add(`${normal}|${prefix}`)
  }
  return problems
}

/** Parse pasted questionnaire JSON; returns the value or a readable syntax problem. */
export function parseJson(text: string): { ok: true; value: unknown } | { ok: false; problem: string } {
  try {
    return { ok: true, value: JSON.parse(text) as unknown }
  } catch (error) {
    return {
      ok: false,
      problem: `This is not valid JSON: ${error instanceof Error ? error.message : 'syntax error'}`,
    }
  }
}
