import { describe, expect, it } from 'vitest'
import {
  conditionHolds,
  matchSafetyRules,
  nextVisibleId,
  matchFreeTextRules,
  normaliseFreeText,
  parsePhrase,
  textMentionsAny,
  visibleQuestionIds,
} from './rules'
import vectors from './testing/freeTextVectors.json'
import type { SafetyRuleDef } from './types'
import { QUESTIONS, SAFETY_RULES } from './testing/fakeIntakeServer'

describe('rule evaluator (mirrors the server)', () => {
  it('evaluates includes / equals / is_yes / answered', () => {
    const includes = { question_id: 'q', op: 'includes' as const, value: 'chest_pain' }
    expect(conditionHolds(includes, 'answered', { choices: ['chest_pain', 'breathing'] })).toBe(true)
    expect(conditionHolds(includes, 'answered', { choices: ['none'] })).toBe(false)
    expect(conditionHolds(includes, 'answered', { choice: 'chest_pain' })).toBe(true)
    expect(conditionHolds(includes, 'dont_know', null)).toBe(false)

    const equals = { question_id: 'q', op: 'equals' as const, value: 'worse' }
    expect(conditionHolds(equals, 'answered', { choice: 'worse' })).toBe(true)
    expect(conditionHolds(equals, 'answered', { choice: 'better' })).toBe(false)

    const isYes = { question_id: 'q', op: 'is_yes' as const }
    expect(conditionHolds(isYes, 'answered', { choice: 'yes' })).toBe(true)
    expect(conditionHolds(isYes, 'answered', { choice: 'no' })).toBe(false)
    expect(conditionHolds(isYes, 'dont_know', null)).toBe(false)

    const answered = { question_id: 'q', op: 'answered' as const }
    expect(conditionHolds(answered, 'answered', { text: 'x' })).toBe(true)
    expect(conditionHolds(answered, 'prefer_not_to_answer', null)).toBe(false)
  })

  it('shows a follow-up only when its parent condition holds', () => {
    const none = visibleQuestionIds(QUESTIONS, {})
    expect(none).not.toContain('q_meds')
    const yes = visibleQuestionIds(QUESTIONS, {
      q_meds_any: { answer_state: 'answered', value: { choice: 'yes' } },
    })
    expect(yes.indexOf('q_meds')).toBe(yes.indexOf('q_meds_any') + 1)
    const dontKnow = visibleQuestionIds(QUESTIONS, {
      q_meds_any: { answer_state: 'dont_know', value: null },
    })
    expect(dontKnow).not.toContain('q_meds')
    expect(nextVisibleId(yes, 'q_meds_any')).toBe('q_meds')
    expect(nextVisibleId(yes, yes[yes.length - 1])).toBeNull()
  })

  it('matches safety rules for the saved question only', () => {
    expect(
      matchSafetyRules(SAFETY_RULES, 'q_urgent', 'answered', { choices: ['chest_pain'] }),
    ).toHaveLength(1)
    expect(matchSafetyRules(SAFETY_RULES, 'q_urgent', 'answered', { choices: ['none'] })).toEqual([])
    expect(matchSafetyRules(SAFETY_RULES, 'q_other', 'answered', { text: 'chest_pain' })).toEqual([])
  })
})

describe('free-text danger words (mentions_any, same normalisation as the server)', () => {
  it('normalises NFC, case, punctuation and nukta variants', () => {
    expect(normaliseFreeText('  Chest-PAIN!!  since\tmorning. ')).toBe('chest pain since morning')
    expect(normaliseFreeText('ज़')).toBe(normaliseFreeText('ज़'))
    expect(normaliseFreeText('हाँ, बेहोश हो गया था।')).toBe('हां बेहोश हो गया था')
  })

  it('matches whole words only and never suppresses negation', () => {
    expect(textMentionsAny('I have chest pain since morning', ['chest pain'])).toBe(true)
    expect(textMentionsAny('no chest pain', ['chest pain'])).toBe(true)
    expect(textMentionsAny('I was painting the house', ['pain'])).toBe(false)
    expect(textMentionsAny('chest is fine, pain in leg', ['chest pain'])).toBe(false)
    expect(textMentionsAny('हाँ, बेहोश हो गया था', ['बेहोश'])).toBe(true)
    expect(textMentionsAny('Behosh ho gaya', ['behosh'])).toBe(true)
    expect(textMentionsAny('', ['chest pain'])).toBe(false)
    expect(textMentionsAny('chest pain', [])).toBe(false)
  })

  it('applies free_text rules to text questions only, and question rules to their question', () => {
    const rules: SafetyRuleDef[] = [
      {
        rule_id: 'any-text',
        condition: { question_id: 'free_text', op: 'mentions_any', value: ['chest pain', 'बेहोश'] },
        patient_instruction: { en: 'Please tell the reception desk now.' },
        is_placeholder: true,
      },
      {
        rule_id: 'other-only',
        condition: { question_id: 'q_other', op: 'mentions_any', value: ['fainted'] },
        patient_instruction: { en: 'Please tell the reception desk now.' },
        is_placeholder: true,
      },
    ]
    const ids = (qid: string, text: string, type: string) =>
      matchSafetyRules(rules, qid, 'answered', { text }, type).map((r) => r.rule_id)
    expect(ids('q_concern', 'no chest pain', 'long_text')).toEqual(['any-text'])
    expect(ids('q_other', 'fainted and chest pain', 'short_text')).toEqual(['any-text', 'other-only'])
    expect(ids('q_concern', 'fainted', 'long_text')).toEqual([])
    expect(ids('q_count', 'chest pain', 'number')).toEqual([])
    expect(matchSafetyRules(rules, 'q_concern', 'dont_know', null, 'long_text')).toEqual([])
  })
})

describe('shared free-text vectors (identical copy of backend/tests/data/free_text_vectors.json)', () => {
  it.each(vectors.normalise as [string, string][])('normalises %j', (text, expected) => {
    expect(normaliseFreeText(text)).toBe(expected)
  })

  it.each(vectors.match as [string, string[], boolean][])('matches %j against %j', (text, phrases, expected) => {
    expect(textMentionsAny(text, phrases)).toBe(expected)
  })

  it('parses a trailing * as a prefix on the last word only', () => {
    expect(parsePhrase('chest pain*')).toEqual({ tokens: ['chest', 'pain'], prefix: true })
    expect(parsePhrase('fits')).toEqual({ tokens: ['fits'], prefix: false })
    expect(parsePhrase('*')).toEqual({ tokens: [], prefix: false })
  })

  it('matches follow-up text against free_text rules only', () => {
    const rules: SafetyRuleDef[] = [
      {
        rule_id: 'any-text',
        condition: { question_id: 'free_text', op: 'mentions_any', value: ['faint*'] },
        patient_instruction: { en: 'Please tell the reception desk now.' },
        is_placeholder: true,
      },
      {
        rule_id: 'one-question',
        condition: { question_id: 'q_other', op: 'mentions_any', value: ['fainted'] },
        patient_instruction: { en: 'x' },
        is_placeholder: true,
      },
    ]
    expect(matchFreeTextRules(rules, 'I fainted').map((r) => r.rule_id)).toEqual(['any-text'])
    expect(matchFreeTextRules(rules, '   ')).toEqual([])
    expect(matchFreeTextRules(rules, null)).toEqual([])
  })
})
