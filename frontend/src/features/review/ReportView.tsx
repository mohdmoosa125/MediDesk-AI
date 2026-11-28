/** Right column: the report draft, shown read-only or in edit mode. */
import { useId } from 'react'
import { StatusBadge } from '../../components/StatusBadge'
import { inputClass } from '../../components/ui'
import type { Question } from '../intake/types'
import { localized } from '../intake/strings'
import {
  ANSWER_STATE_LABELS,
  FIELD_LABELS,
  FOLLOW_UP_SOURCE,
  ORIGIN_LABELS,
  ORIGIN_TONES,
  SUGGESTED_TESTS_COPY,
} from './labels'
import { isFollowUpId } from './followUps'
import { VoiceInput } from '../voice/VoiceInput'
import {
  DISPLAY_FIELDS,
  HPI_FIELD,
  LIST_FIELDS,
  type DraftContent,
  type HpiField,
  type ListField,
  type SingleField,
  type Statement,
} from './types'

type FieldKey = SingleField | ListField | HpiField

/** Fields holding a list of statements (the follow-up history is a list too). */
const MULTI_FIELDS: readonly string[] = [...LIST_FIELDS, HPI_FIELD]

export interface ReportViewProps {
  content: DraftContent
  questions: Question[]
  editing: boolean
  selectedKey: string | null
  onSelect: (key: string, answerIds: string[], questionIds: string[]) => void
  onChange: (content: DraftContent) => void
  newStatementId: () => string
  /** The report is approved: lists are a record, not a to-do before approval. */
  approved?: boolean
  /** Visit id; with voiceEnabled, the clinician note fields offer dictation. */
  encounterId?: string
  voiceEnabled?: boolean
}

function questionLabel(questions: Question[], id: string): string {
  const question = questions.find((q) => q.id === id)
  if (isFollowUpId(id)) {
    return question ? `${FOLLOW_UP_SOURCE}: ${localized(question.text, 'en')}` : FOLLOW_UP_SOURCE
  }
  return question ? localized(question.text, 'en') : id
}

function StatementView({
  statement,
  questions,
  selected,
  onSelect,
}: {
  statement: Statement
  questions: Question[]
  selected: boolean
  onSelect: () => void
}) {
  const sources = statement.source_question_ids.map((id) => questionLabel(questions, id))
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onSelect}
      className={`w-full rounded-md border px-3 py-2 text-left text-sm hover:border-brand-600 ${selected ? 'border-brand-600 bg-brand-50' : 'border-border'}`}
    >
      <span className="flex flex-wrap items-center gap-1.5">
        <StatusBadge tone={ORIGIN_TONES[statement.origin]}>{ORIGIN_LABELS[statement.origin]}</StatusBadge>
        {statement.marked_incorrect && <StatusBadge tone="danger">Marked incorrect</StatusBadge>}
      </span>
      <span
        className={`mt-1 block whitespace-pre-wrap ${statement.marked_incorrect ? 'text-ink-muted line-through' : ''}`}
      >
        {statement.text}
      </span>
      {statement.quote && (
        <span className="mt-1 block text-xs text-ink-muted">
          Patient’s words: “{statement.quote}”
        </span>
      )}
      <span className="mt-1 block text-xs text-ink-muted">
        Source: {sources.length > 0 ? sources.join('; ') : 'none cited'}
      </span>
    </button>
  )
}

function StatementEditor({
  statement,
  questions,
  onChange,
  onRemove,
}: {
  statement: Statement
  questions: Question[]
  onChange: (statement: Statement) => void
  onRemove?: () => void
}) {
  const textId = useId()
  const sources = statement.source_question_ids.map((id) => questionLabel(questions, id))
  return (
    <div className="space-y-2 rounded-md border border-border p-3">
      <div className="flex flex-wrap items-center gap-1.5">
        <StatusBadge tone={ORIGIN_TONES[statement.origin]}>{ORIGIN_LABELS[statement.origin]}</StatusBadge>
        {statement.quote && (
          <span className="text-xs text-ink-muted">Patient’s words: “{statement.quote}”</span>
        )}
      </div>
      <label htmlFor={textId} className="sr-only">
        Statement text
      </label>
      <textarea
        id={textId}
        rows={2}
        value={statement.text}
        onChange={(event) =>
          onChange({ ...statement, text: event.target.value, origin: 'clinician' })
        }
        className={inputClass}
      />
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <label className="flex min-h-6 items-center gap-2">
          <input
            type="checkbox"
            checked={statement.marked_incorrect}
            onChange={(event) => onChange({ ...statement, marked_incorrect: event.target.checked })}
            className="h-4 w-4 accent-brand-600"
          />
          Mark incorrect
        </label>
        {onRemove && (
          <button type="button" onClick={onRemove} className="text-xs text-danger-fg underline">
            Remove
          </button>
        )}
      </div>
      <p className="text-xs text-ink-muted">
        Source: {sources.length > 0 ? sources.join('; ') : 'none cited'}
      </p>
    </div>
  )
}

function blankStatement(id: string): Statement {
  return {
    id,
    text: '',
    quote: null,
    source_answer_ids: [],
    source_question_ids: [],
    origin: 'clinician',
    marked_incorrect: false,
  }
}

export function ReportView({
  content,
  questions,
  editing,
  selectedKey,
  onSelect,
  onChange,
  newStatementId,
  approved = false,
  encounterId,
  voiceEnabled = false,
}: ReportViewProps) {
  const noteId = useId()
  const assessmentId = useId()
  const summaryId = useId()

  function statementsOf(field: FieldKey): Statement[] {
    const value = content.fields[field]
    if (value === undefined) return [] // reports made before the kiosk interview
    if (Array.isArray(value)) return value
    return value ? [value] : []
  }

  function setStatements(field: FieldKey, statements: Statement[]) {
    const fields = { ...content.fields }
    if (MULTI_FIELDS.includes(field)) {
      ;(fields as Record<string, Statement[] | Statement | null>)[field] = statements
    } else {
      ;(fields as Record<string, Statement[] | Statement | null>)[field] = statements[0] ?? null
    }
    onChange({ ...content, fields })
  }

  const allFields: readonly FieldKey[] = DISPLAY_FIELDS
  const suggestedTests = content.suggested_tests ?? []
  const droppedSuggestions = content.suggestions_dropped ?? 0
  // AI drafts only (a Basic Draft never suggests), and only when the AI offered something.
  const showSuggestions =
    content.draft_kind === 'ai' && (suggestedTests.length > 0 || droppedSuggestions > 0)
  const hasAttention =
    content.missing.length + content.contradictions.length + content.uncertain.length > 0

  return (
    <div className="space-y-4">
      {hasAttention && (
        <section
          aria-labelledby="attention-title"
          className="rounded-card border-2 border-warn-fg/50 bg-warn-bg p-4 text-sm text-warn-fg"
        >
          <h3 id="attention-title" className="font-semibold">
            <span aria-hidden="true">⚠ </span>
            {approved ? 'Missing or unclear when approved' : 'Check before approving'}
          </h3>
          {content.missing.length > 0 && (
            <div className="mt-2">
              <h4 className="font-semibold">Missing or not answered</h4>
              <ul className="mt-1 list-disc space-y-0.5 pl-5">
                {content.missing.map((item) => (
                  <li key={item.question_id}>
                    {item.question_text} —{' '}
                    <strong>{ANSWER_STATE_LABELS[item.answer_state] ?? item.answer_state}</strong>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {(['contradictions', 'uncertain'] as const).map((kind) =>
            content[kind].length > 0 ? (
              <div key={kind} className="mt-2">
                <h4 className="font-semibold">
                  {kind === 'contradictions' ? 'Possible contradictions' : 'Uncertain'}
                </h4>
                <ul className="mt-1 space-y-1">
                  {content[kind].map((item, index) => {
                    const key = `${kind}-${index}`
                    return (
                      <li key={key}>
                        <button
                          type="button"
                          aria-pressed={selectedKey === key}
                          onClick={() => onSelect(key, [], item.question_ids)}
                          className="text-left underline decoration-dotted"
                        >
                          {item.description}
                        </button>
                      </li>
                    )
                  })}
                </ul>
              </div>
            ) : null,
          )}
        </section>
      )}

      {allFields.map((field) => {
        const statements = statementsOf(field)
        const isList = MULTI_FIELDS.includes(field)
        // Only kiosk AI interviews have a follow-up history: older reports have no such key and
        // other visits an empty list, so neither shows it (not even as an editor).
        if (field === HPI_FIELD && statements.length === 0) return null
        if (!editing && statements.length === 0) {
          return (
            <section key={field} aria-label={FIELD_LABELS[field]}>
              <h3 className="text-sm font-semibold">{FIELD_LABELS[field]}</h3>
              <p className="text-sm text-ink-muted">Nothing recorded.</p>
            </section>
          )
        }
        return (
          <section key={field} aria-label={FIELD_LABELS[field]} className="space-y-2">
            <h3 className="text-sm font-semibold">{FIELD_LABELS[field]}</h3>
            <ul className="space-y-2">
              {statements.map((statement, index) => (
                <li key={statement.id}>
                  {editing ? (
                    <StatementEditor
                      statement={statement}
                      questions={questions}
                      onChange={(next) =>
                        setStatements(
                          field,
                          statements.map((s, i) => (i === index ? next : s)),
                        )
                      }
                      onRemove={
                        statement.source_answer_ids.length === 0 && statement.origin === 'clinician'
                          ? () => setStatements(field, statements.filter((_, i) => i !== index))
                          : undefined
                      }
                    />
                  ) : (
                    <StatementView
                      statement={statement}
                      questions={questions}
                      selected={selectedKey === statement.id}
                      onSelect={() =>
                        onSelect(statement.id, statement.source_answer_ids, statement.source_question_ids)
                      }
                    />
                  )}
                </li>
              ))}
            </ul>
            {editing && (isList || statements.length === 0) && (
              <button
                type="button"
                onClick={() => setStatements(field, [...statements, blankStatement(newStatementId())])}
                className="text-sm font-medium text-brand-700 underline"
              >
                + Add statement to {FIELD_LABELS[field]}
              </button>
            )}
          </section>
        )
      })}

      {showSuggestions && (
        <section
          aria-labelledby="suggested-tests-title"
          data-testid="suggested-tests"
          className="space-y-2 rounded-card border border-border p-3"
        >
          <h3 id="suggested-tests-title" className="text-sm font-semibold">
            {SUGGESTED_TESTS_COPY.title} <StatusBadge tone="info">AI-generated</StatusBadge>
          </h3>
          <p className="text-xs text-ink-muted">{SUGGESTED_TESTS_COPY.note}</p>
          {suggestedTests.length === 0 ? (
            <p className="text-sm text-ink-muted">{SUGGESTED_TESTS_COPY.none}</p>
          ) : (
            <ul className="space-y-2">
              {suggestedTests.map((test) => {
                const key = `test-${test.code}`
                return (
                  <li key={test.code}>
                    <button
                      type="button"
                      aria-pressed={selectedKey === key}
                      onClick={() => onSelect(key, test.source_answer_ids, [])}
                      className={`w-full rounded-md border px-3 py-2 text-left text-sm hover:border-brand-600 ${selectedKey === key ? 'border-brand-600 bg-brand-50' : 'border-border'}`}
                    >
                      <span className="block font-medium">{test.name}</span>
                      <span className="mt-1 block whitespace-pre-wrap">{test.reason}</span>
                      <span className="mt-1 block text-xs text-ink-muted">
                        Select to highlight the patient’s answers it relies on.
                      </span>
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
          {droppedSuggestions > 0 && (
            <p className="text-xs text-ink-muted">{SUGGESTED_TESTS_COPY.dropped(droppedSuggestions)}</p>
          )}
        </section>
      )}

      <section aria-label="Summary" className="space-y-1">
        <h3 className="text-sm font-semibold">
          Summary{' '}
          {content.summary && (
            <StatusBadge tone={ORIGIN_TONES[content.summary.origin]}>
              {content.summary.origin === 'ai' ? 'AI-generated' : 'Clinician'}
            </StatusBadge>
          )}
        </h3>
        {editing ? (
          <>
            <label htmlFor={summaryId} className="sr-only">
              Summary text
            </label>
            <textarea
              id={summaryId}
              rows={3}
              value={content.summary?.text ?? ''}
              onChange={(event) =>
                onChange({
                  ...content,
                  summary: event.target.value.trim()
                    ? { text: event.target.value, origin: 'clinician' }
                    : null,
                })
              }
              className={inputClass}
            />
          </>
        ) : (
          <p className="text-sm whitespace-pre-wrap">
            {content.summary?.text ?? <span className="text-ink-muted">No summary.</span>}
          </p>
        )}
      </section>

      {(['clinician_note', 'clinician_assessment'] as const).map((key) => {
        const label = key === 'clinician_note' ? 'Clinician note' : 'Clinician assessment'
        const id = key === 'clinician_note' ? noteId : assessmentId
        return (
          <section key={key} className="space-y-1">
            {editing ? (
              <>
                <label htmlFor={id} className="block text-sm font-semibold">
                  {label} <span className="font-normal text-ink-muted">(clinician only)</span>
                </label>
                <textarea
                  id={id}
                  rows={3}
                  value={content[key]}
                  onChange={(event) => onChange({ ...content, [key]: event.target.value })}
                  className={inputClass}
                />
                {voiceEnabled && encounterId && (
                  <div className="space-y-1">
                    <VoiceInput
                      target={{
                        kind: 'staff',
                        encounterId,
                        purpose: 'clinician_note',
                        language: 'en',
                      }}
                      onTranscript={({ text }) =>
                        onChange({
                          ...content,
                          [key]: content[key].trim() ? `${content[key].trimEnd()}
${text}` : text,
                        })
                      }
                    />
                    <p className="text-xs text-ink-muted">
                      Dictated text is added to the box above. Check it before saving.
                    </p>
                  </div>
                )}
              </>
            ) : (
              <>
                <h3 className="text-sm font-semibold">
                  {label} <StatusBadge tone="ok">Clinician</StatusBadge>
                </h3>
                <p className="text-sm whitespace-pre-wrap">
                  {content[key] || <span className="text-ink-muted">None.</span>}
                </p>
              </>
            )}
          </section>
        )
      })}
    </div>
  )
}
