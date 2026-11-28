import { useState } from 'react'
import { Button, LoadingState } from '../../components/ui'
import { StatusBadge } from '../../components/StatusBadge'
import { Dialog } from '../dashboard/shared/Dialog'
import { LoadError } from '../dashboard/shared/ErrorView'
import { useResource } from '../dashboard/shared/resource'
import { questionnairesApi } from './api'
import { LanguageLabel } from './LanguageLabel'
import type { I18nText, Question } from './api'

const TYPE_LABELS: Record<string, string> = {
  long_text: 'Long text',
  short_text: 'Short text',
  single_choice: 'Single choice',
  multi_choice: 'Multiple choice',
  yes_no_unknown: "Yes / No / Don't know",
  duration: 'Duration',
  number: 'Number',
  date: 'Date',
}

function pick(text: I18nText | null | undefined, lang: string): string {
  if (!text) return ''
  return text[lang] ?? `[missing ${lang}] ${text.en ?? ''}`
}

/** Read-only view of a questionnaire version's questions in English or Hindi (or other languages). */
export function QuestionnaireViewer({ versionId, onClose }: { versionId: string; onClose: () => void }) {
  const version = useResource((signal) => questionnairesApi.version(versionId, signal), `qv:${versionId}`)
  const [lang, setLang] = useState('en')

  const languages =
    version.state.status === 'ready'
      ? Array.from(
          new Set(['en', 'hi', ...Object.keys(version.state.data.definition.questions[0]?.text ?? {})]),
        )
      : ['en', 'hi']

  return (
    <Dialog
      title={
        version.state.status === 'ready'
          ? `${pick(version.state.data.definition.title, 'en') || 'Questionnaire'} — version ${version.state.data.version_no}`
          : 'Questionnaire'
      }
      onClose={onClose}
      wide
    >
      {version.state.status === 'loading' && <LoadingState label="Loading questions…" />}
      {version.state.status === 'error' && (
        <LoadError error={version.state.error} onRetry={version.retry} action="view questionnaires" />
      )}
      {version.state.status === 'ready' && (
        <div className="space-y-4">
          {version.state.data.is_sample && (
            <StatusBadge tone="warn">
              <span aria-hidden="true">⚠</span>Sample — requires clinician review
            </StatusBadge>
          )}
          <div role="group" aria-label="Language" className="flex flex-wrap gap-2">
            {languages.map((code) => (
              <Button
                key={code}
                variant={lang === code ? 'primary' : 'secondary'}
                aria-pressed={lang === code}
                onClick={() => setLang(code)}
              >
                <LanguageLabel code={code} />
              </Button>
            ))}
          </div>
          <ol className="space-y-3">
            {version.state.data.definition.questions.map((q, index) => (
              <QuestionItem key={q.id} question={q} index={index} lang={lang} />
            ))}
          </ol>
        </div>
      )}
      <div className="mt-4">
        <Button variant="secondary" onClick={onClose}>
          Close
        </Button>
      </div>
    </Dialog>
  )
}

function QuestionItem({ question, index, lang }: { question: Question; index: number; lang: string }) {
  const flags = [
    question.required ? 'Required' : 'Optional',
    question.critical ? 'Critical (patient confirms)' : null,
    question.screening ? 'Urgent screening' : null,
    question.field ? `Report field: ${question.field}` : null,
  ].filter(Boolean)
  return (
    <li className="rounded-md border border-border p-3 text-sm">
      <p className="text-xs text-ink-muted">
        {index + 1}. {question.id} · {TYPE_LABELS[question.type] ?? question.type}
      </p>
      <p lang={lang} className="mt-1 font-medium">
        {pick(question.text, lang)}
      </p>
      {question.help && (
        <p lang={lang} className="mt-1 text-ink-muted">
          {pick(question.help, lang)}
        </p>
      )}
      {question.options && question.options.length > 0 && (
        <ul className="mt-2 list-disc pl-5" lang={lang}>
          {question.options.map((o) => (
            <li key={o.value}>
              {pick(o.label, lang)} <span className="text-xs text-ink-muted">({o.value})</span>
            </li>
          ))}
        </ul>
      )}
      {question.units && <p className="mt-1 text-xs text-ink-muted">Units: {question.units.join(', ')}</p>}
      <p className="mt-2 text-xs text-ink-muted">{flags.join(' · ')}</p>
      {question.show_if && (
        <p className="mt-1 text-xs text-ink-muted">
          Shown only if {question.show_if.question_id} {question.show_if.op}
          {question.show_if.value !== undefined ? ` ${JSON.stringify(question.show_if.value)}` : ''}
        </p>
      )}
    </li>
  )
}
