/**
 * Client-side mirror of the server's deterministic rule logic (questionnaire branching and
 * safety-rule conditions). The server stays authoritative; this is used to pick the next
 * screen and as a fallback so a safety instruction is still shown when a save fails.
 */
import type {
  AnswerState,
  AnswerValue,
  Condition,
  Question,
  QuestionType,
  SafetyInstructionItem,
  SafetyRuleDef,
  SavedAnswer,
} from './types'

/** Reserved rule question id: every free-text answer (text questions and kiosk follow-ups). */
export const FREE_TEXT_QUESTION_ID = 'free_text'
const TEXT_TYPES: readonly string[] = ['long_text', 'short_text']
/** A trailing `*` makes a phrase's last word a prefix ("faint*" → fainted, fainting). */
export const PREFIX_MARK = '*'
export const PREFIX_MIN_CHARS = 3

/**
 * Same normalisation as the server (`questionnaire_engine.normalise_free_text`); shared test
 * vectors: backend/tests/data/free_text_vectors.json (copy in ./testing/freeTextVectors.json).
 * NFC (precomposed nukta letters become letter + U+093C), case folding, NFC again; then
 * format characters (Cf, e.g. U+200B–U+200D, U+FEFF), the nukta U+093C and apostrophes
 * (U+0027, U+2019) are deleted; chandrabindu U+0901 → anusvara U+0902; punctuation (P),
 * symbols (S), separators (Z) and control characters (Cc) → space; spaces collapsed.
 * JavaScript has no casefold: lower-casing plus ß → ss and final sigma → σ (other exotic
 * case-folding differences are accepted; the server decides).
 */
export function normaliseFreeText(text: string): string {
  const folded = text
    .normalize('NFC')
    .toLowerCase()
    .replace(/ß/g, 'ss')
    .replace(/ς/g, 'σ')
    .normalize('NFC')
  return folded
    .replace(/['’़\p{Cf}]/gu, '')
    .replace(/ँ/g, 'ं')
    .replace(/[\p{P}\p{S}\p{Z}\p{Cc}]/gu, ' ')
    .split(' ')
    .filter(Boolean)
    .join(' ')
}

/** Words of one rule phrase, and whether the last word is a prefix (trailing `*`). */
export function parsePhrase(phrase: string): { tokens: string[]; prefix: boolean } {
  let raw = phrase.trim()
  const prefix = raw.endsWith(PREFIX_MARK)
  if (prefix) raw = raw.slice(0, -PREFIX_MARK.length)
  const tokens = normaliseFreeText(raw).split(' ').filter(Boolean)
  return { tokens, prefix: prefix && tokens.length > 0 }
}

/**
 * A phrase matches when its words appear in order as whole words ("pain" never matches
 * "painting"; "faint*" matches "fainted"). Never suppressed by negation: "no chest pain"
 * still matches "chest pain".
 */
export function textMentionsAny(text: string | null | undefined, phrases: unknown): boolean {
  if (!text || !Array.isArray(phrases)) return false
  const tokens = normaliseFreeText(text).split(' ').filter(Boolean)
  if (tokens.length === 0) return false
  return phrases.some((phrase) => {
    if (typeof phrase !== 'string') return false
    const { tokens: wanted, prefix } = parsePhrase(phrase)
    if (wanted.length === 0) return false
    const last = wanted.length - 1
    for (let start = 0; start + wanted.length <= tokens.length; start++) {
      const hit = wanted.every((word, i) => {
        const token = tokens[start + i]
        return i === last && prefix ? token.startsWith(word) : token === word
      })
      if (hit) return true
    }
    return false
  })
}

/**
 * Free-text rules (`free_text` + `mentions_any`) matching a kiosk follow-up answer's text
 * (typed / confirmed voice text or chosen option label). Fallback when the save failed.
 */
export function matchFreeTextRules(
  rules: SafetyRuleDef[],
  text: string | null | undefined,
): SafetyInstructionItem[] {
  if (!text || !text.trim()) return []
  return rules
    .filter(
      (rule) =>
        rule.condition.question_id === FREE_TEXT_QUESTION_ID &&
        rule.condition.op === 'mentions_any' &&
        textMentionsAny(text, rule.condition.value),
    )
    .map((rule) => ({
      rule_id: rule.rule_id,
      text: rule.patient_instruction,
      is_placeholder: rule.is_placeholder,
    }))
}

/** Does `condition` hold for one answer (state + value)? */
export function conditionHolds(
  condition: Condition,
  answerState: AnswerState | null | undefined,
  value: AnswerValue | null | undefined,
): boolean {
  if (condition.op === 'answered') return answerState === 'answered'
  if (answerState !== 'answered' || !value) return false
  switch (condition.op) {
    case 'is_yes':
      return value.choice === 'yes'
    case 'includes':
      if (Array.isArray(value.choices)) return value.choices.includes(String(condition.value))
      return value.choice !== undefined && value.choice === condition.value
    case 'equals':
      if (value.choice !== undefined) return value.choice === condition.value
      if (value.text !== undefined) return value.text === condition.value
      if (value.amount !== undefined) return value.amount === condition.value
      if (value.date !== undefined) return value.date === condition.value
      return false
    case 'mentions_any':
      return typeof value.text === 'string' && textMentionsAny(value.text, condition.value)
    default:
      return false
  }
}

/** Visible question ids in definition order. A follow-up is visible only if its parent is. */
export function visibleQuestionIds(
  questions: Question[],
  answers: Record<string, SavedAnswer | undefined>,
): string[] {
  const visible = new Set<string>()
  const ordered: string[] = []
  for (const question of questions) {
    const rule = question.show_if
    if (rule) {
      if (!visible.has(rule.question_id)) continue
      const parent = answers[rule.question_id]
      if (!conditionHolds(rule, parent?.answer_state, parent?.value)) continue
    }
    visible.add(question.id)
    ordered.push(question.id)
  }
  return ordered
}

/** The visible question after `currentId`, or null when the current one is the last. */
export function nextVisibleId(visibleIds: string[], currentId: string): string | null {
  const index = visibleIds.indexOf(currentId)
  if (index === -1) return visibleIds[0] ?? null
  return visibleIds[index + 1] ?? null
}

/**
 * Safety rules matching a just-entered answer (fallback when the server could not be reached).
 * `questionType` lets `free_text` rules match every text question, as on the server.
 */
export function matchSafetyRules(
  rules: SafetyRuleDef[],
  questionId: string,
  answerState: AnswerState,
  value: AnswerValue | null,
  questionType?: QuestionType | string,
): SafetyInstructionItem[] {
  const isText = questionType !== undefined && TEXT_TYPES.includes(questionType)
  return rules
    .filter((rule) => {
      const ruleQuestion = rule.condition.question_id
      const applies =
        ruleQuestion === FREE_TEXT_QUESTION_ID && rule.condition.op === 'mentions_any'
          ? isText
          : ruleQuestion === questionId
      return applies && conditionHolds(rule.condition, answerState, value)
    })
    .map((rule) => ({
      rule_id: rule.rule_id,
      text: rule.patient_instruction,
      is_placeholder: rule.is_placeholder,
    }))
}
