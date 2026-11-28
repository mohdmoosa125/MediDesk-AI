import { useState } from 'react'
import type { FormEvent } from 'react'
import { Button, Card, Field, inputClass } from '../../components/ui'
import { useAuth } from '../auth/auth'
import { ActionError } from '../dashboard/shared/ErrorView'
import { fieldErrors } from '../dashboard/shared/errors'
import { useAction } from '../dashboard/shared/resource'
import { safetyRulesApi } from './api'
import { LanguageLabel } from './LanguageLabel'
import type { I18nText, RuleOp } from './api'
import { phraseLines, phrasesProblems, reassuranceProblem } from './validation'

const OPS: Record<RuleOp, string> = {
  includes: 'includes the option',
  equals: 'equals',
  is_yes: 'is answered Yes',
  mentions_any: 'Mentions any of these words (free text)',
}

/** Reserved question id: every free-text answer, kiosk follow-up answers included. */
const FREE_TEXT = 'free_text'

/** New safety rule. It starts as a placeholder until a Clinician Approver approves it. */
export function SafetyRuleForm({ onCancel, onCreated }: { onCancel: () => void; onCreated: () => void }) {
  const { me } = useAuth()
  const languages = me?.clinic.supported_languages ?? ['en', 'hi']
  const [name, setName] = useState('')
  const [ruleKey, setRuleKey] = useState('')
  const [questionId, setQuestionId] = useState('')
  const [op, setOp] = useState<RuleOp>('includes')
  const [value, setValue] = useState('')
  const [phrases, setPhrases] = useState('')
  /** mentions_any only: one question, or every free-text answer (incl. kiosk follow-ups). */
  const [scope, setScope] = useState<'question' | 'free_text'>('free_text')
  const [patient, setPatient] = useState<I18nText>({})
  const [staff, setStaff] = useState<I18nText>({})
  const [errors, setErrors] = useState<Record<string, string>>({})
  const action = useAction()

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault()
    const found: Record<string, string> = {}
    if (!name.trim()) found.name = 'Enter a name.'
    const mentions = op === 'mentions_any'
    const anyFreeText = mentions && scope === 'free_text'
    if (!anyFreeText && !questionId.trim()) found.question_id = 'Enter the question id, e.g. q_urgent.'
    else if (!anyFreeText && questionId.trim() === FREE_TEXT)
      found.question_id = mentions
        ? '"free_text" is reserved: choose "Any free-text answer" under Answers to check.'
        : '"free_text" is reserved for "Mentions any of these words (free text)".'
    if (mentions) {
      const problems = phrasesProblems(phraseLines(phrases))
      if (problems.length > 0) found.value = problems.join(' ')
    } else if (op !== 'is_yes' && !value.trim()) found.value = 'Enter the option value to match.'
    for (const lang of languages) {
      const p = (patient[lang] ?? '').trim()
      if (!p) found[`patient_${lang}`] = 'Required in every Facility language.'
      else {
        const r = reassuranceProblem(p)
        if (r) found[`patient_${lang}`] = r
      }
      if (!(staff[lang] ?? '').trim()) found[`staff_${lang}`] = 'Required in every Facility language.'
    }
    setErrors(found)
    if (Object.keys(found).length > 0) return
    const trim = (t: I18nText) => Object.fromEntries(languages.map((l) => [l, (t[l] ?? '').trim()]))
    const result = await action.run(() =>
      safetyRulesApi.create({
        name: name.trim(),
        ...(ruleKey.trim() ? { rule_key: ruleKey.trim() } : {}),
        condition: {
          question_id: anyFreeText ? FREE_TEXT : questionId.trim(),
          op,
          ...(op === 'is_yes' ? {} : { value: mentions ? phraseLines(phrases) : value.trim() }),
        },
        patient_instruction: trim(patient),
        staff_instruction: trim(staff),
      }),
    )
    if (result.ok) onCreated()
  }

  const shown = { ...fieldErrors(action.error), ...errors }

  return (
    <Card title="New safety rule">
      <form noValidate onSubmit={(e) => void onSubmit(e)} className="space-y-4">
        <p className="text-sm text-ink-muted">
          New rules start as <strong>PLACEHOLDER — not clinically validated</strong>. They only run
          in demo mode until a Clinician Approver approves them. Rules are deterministic; the AI is
          never used.
        </p>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Rule name" required error={shown.name}>
            {(props) => <input {...props} className={inputClass} value={name} onChange={(e) => setName(e.target.value)} />}
          </Field>
          <Field label="Rule key (optional)" hint="Same key = new version of an existing rule" error={shown.rule_key}>
            {(props) => <input {...props} className={inputClass} value={ruleKey} onChange={(e) => setRuleKey(e.target.value)} />}
          </Field>
        </div>
        <fieldset className="grid gap-4 sm:grid-cols-3">
          <legend className="mb-2 text-sm font-medium">Condition</legend>
          {op === 'mentions_any' && (
            <Field label="Answers to check">
              {(props) => (
                <select
                  {...props}
                  className={inputClass}
                  value={scope}
                  onChange={(e) => setScope(e.target.value as 'question' | 'free_text')}
                >
                  <option value="free_text">Any free-text answer (incl. kiosk follow-ups)</option>
                  <option value="question">One question (enter its id)</option>
                </select>
              )}
            </Field>
          )}
          {!(op === 'mentions_any' && scope === 'free_text') && (
            <Field
              label="Question id"
              required
              error={shown.question_id}
              hint={op === 'mentions_any' ? 'A short or long text question (option questions: use "includes the option").' : undefined}
            >
              {(props) => <input {...props} className={inputClass} value={questionId} onChange={(e) => setQuestionId(e.target.value)} />}
            </Field>
          )}
          <Field label="Match">
            {(props) => (
              <select {...props} className={inputClass} value={op} onChange={(e) => setOp(e.target.value as RuleOp)}>
                {Object.entries(OPS).map(([v, label]) => (
                  <option key={v} value={v}>{label}</option>
                ))}
              </select>
            )}
          </Field>
          {op === 'mentions_any' && (
            <div className="sm:col-span-3">
              <Field
                label="Words or phrases (one per line)"
                required
                error={shown.value}
                hint="Whole words, any case; English, Hindi or romanised Hindi. End a phrase with * to match word endings (faint* → fainted, fainting); otherwise list every form patients may use (fit, fits). 'no chest pain' still matches 'chest pain'."
              >
                {(props) => (
                  <textarea
                    {...props}
                    rows={6}
                    className={inputClass}
                    value={phrases}
                    onChange={(e) => setPhrases(e.target.value)}
                  />
                )}
              </Field>
            </div>
          )}
          {op !== 'is_yes' && op !== 'mentions_any' && (
            <Field label="Option value" required error={shown.value} hint="e.g. chest_pain">
              {(props) => <input {...props} className={inputClass} value={value} onChange={(e) => setValue(e.target.value)} />}
            </Field>
          )}
        </fieldset>
        <fieldset className="space-y-3">
          <legend className="text-sm font-medium">Instruction shown to the patient</legend>
          <p className="text-xs text-ink-muted">
            Tell the patient what to do (for example, to tell a staff member now). Never reassure or
            say they are safe.
          </p>
          {languages.map((lang) => (
            <Field key={lang} label={<LanguageLabel code={lang} />} required error={shown[`patient_${lang}`]}>
              {(props) => (
                <textarea
                  {...props}
                  lang={lang}
                  rows={2}
                  className={inputClass}
                  value={patient[lang] ?? ''}
                  onChange={(e) => setPatient({ ...patient, [lang]: e.target.value })}
                />
              )}
            </Field>
          ))}
        </fieldset>
        <fieldset className="space-y-3">
          <legend className="text-sm font-medium">Instruction shown to staff</legend>
          {languages.map((lang) => (
            <Field key={lang} label={<LanguageLabel code={lang} />} required error={shown[`staff_${lang}`]}>
              {(props) => (
                <textarea
                  {...props}
                  lang={lang}
                  rows={2}
                  className={inputClass}
                  value={staff[lang] ?? ''}
                  onChange={(e) => setStaff({ ...staff, [lang]: e.target.value })}
                />
              )}
            </Field>
          ))}
        </fieldset>
        <ActionError error={action.error} action="create safety rules" />
        <div className="flex flex-wrap gap-2">
          <Button type="submit" loading={action.pending}>Save as placeholder</Button>
          <Button variant="secondary" disabled={action.pending} onClick={onCancel}>Cancel</Button>
        </div>
      </form>
    </Card>
  )
}
