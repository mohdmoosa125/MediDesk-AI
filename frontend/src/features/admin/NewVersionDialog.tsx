import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Button, Field, LoadingState } from '../../components/ui'
import { Dialog } from '../dashboard/shared/Dialog'
import { ActionError } from '../dashboard/shared/ErrorView'
import { detailMessages, errorStatus } from '../dashboard/shared/errors'
import { useAction } from '../dashboard/shared/resource'
import { questionnairesApi } from './api'
import { parseJson } from './validation'

const TEMPLATE = {
  title: { en: 'New questionnaire', hi: 'नई प्रश्नावली' },
  questions: [
    {
      id: 'q_concern',
      type: 'long_text',
      text: {
        en: 'What is the main problem that brought you here today?',
        hi: 'आज आप किस मुख्य परेशानी के लिए आए हैं?',
      },
      required: true,
      critical: false,
      field: 'chief_concern',
      show_if: null,
    },
  ],
}

/** Create a draft version by pasting or editing the definition JSON. */
export function NewVersionDialog({
  questionnaireId,
  questionnaireName,
  baseVersionId,
  onClose,
  onCreated,
}: {
  questionnaireId: string
  questionnaireName: string
  baseVersionId: string | null
  onClose: () => void
  onCreated: () => void
}) {
  const [text, setText] = useState<string | null>(baseVersionId ? null : JSON.stringify(TEMPLATE, null, 2))
  const [parseProblem, setParseProblem] = useState<string | null>(null)
  const action = useAction()

  useEffect(() => {
    if (!baseVersionId) return
    let active = true
    questionnairesApi.version(baseVersionId).then(
      (version) => active && setText(JSON.stringify(version.definition, null, 2)),
      () => active && setText(JSON.stringify(TEMPLATE, null, 2)),
    )
    return () => {
      active = false
    }
  }, [baseVersionId])

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault()
    const parsed = parseJson(text ?? '')
    if (!parsed.ok) {
      setParseProblem(parsed.problem)
      return
    }
    setParseProblem(null)
    const result = await action.run(() => questionnairesApi.createVersion(questionnaireId, parsed.value))
    if (result.ok) onCreated()
  }

  const problems = errorStatus(action.error) === 422 ? detailMessages(action.error) : []

  return (
    <Dialog title={`New version of ${questionnaireName}`} onClose={onClose} wide>
      {text === null ? (
        <LoadingState label="Loading the latest version to start from…" />
      ) : (
        <form noValidate onSubmit={(e) => void onSubmit(e)} className="space-y-3">
          <p className="text-sm text-ink-muted">
            The new version is saved as a draft. A Clinician Approver must approve it before a
            Facility Admin can publish it. Every question needs text in every Facility language.
          </p>
          <Field label="Definition (JSON)" error={parseProblem}>
            {(props) => (
              <textarea
                {...props}
                rows={18}
                spellCheck={false}
                className="block w-full rounded-md border border-border bg-surface-raised px-3 py-2 font-mono text-xs text-ink aria-[invalid=true]:border-danger-fg"
                value={text}
                onChange={(e) => setText(e.target.value)}
              />
            )}
          </Field>
          {problems.length > 0 ? (
            <div role="alert" className="rounded-card border border-danger-fg/30 bg-danger-bg p-3 text-sm text-danger-fg">
              <p className="font-semibold">The definition has {problems.length} problem{problems.length === 1 ? '' : 's'}:</p>
              <ul className="mt-1 list-disc pl-5">
                {problems.map((p) => (
                  <li key={p}>{p}</li>
                ))}
              </ul>
            </div>
          ) : (
            <ActionError error={action.error} action="edit questionnaires" />
          )}
          <div className="flex flex-wrap gap-2">
            <Button type="submit" loading={action.pending}>
              Save draft version
            </Button>
            <Button variant="secondary" disabled={action.pending} onClick={onClose}>
              Cancel
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  )
}
