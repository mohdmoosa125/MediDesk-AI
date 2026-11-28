import { useState } from 'react'
import type { FormEvent } from 'react'
import { Button, Card, EmptyState, Field, LoadingState, Notice, PageHeader, inputClass } from '../../components/ui'
import { StatusBadge } from '../../components/StatusBadge'
import type { Tone } from '../../components/StatusBadge'
import { ApiError } from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import { useAuth } from '../auth/auth'
import { ActionError, LoadError } from '../dashboard/shared/ErrorView'
import { errorCode } from '../dashboard/shared/errors'
import { useAction, useResource, useTimeZone } from '../dashboard/shared/resource'
import { questionnairesApi } from './api'
import type { QuestionnaireSummary, QuestionnaireVersionSummary } from './api'
import { NewVersionDialog } from './NewVersionDialog'
import { QuestionnaireViewer } from './QuestionnaireViewer'

const STATUS: Record<string, { tone: Tone; icon: string; label: string }> = {
  draft: { tone: 'neutral', icon: '✎', label: 'Draft' },
  approved: { tone: 'info', icon: '✓', label: 'Approved — not yet published' },
  published: { tone: 'ok', icon: '●', label: 'Published' },
  retired: { tone: 'neutral', icon: '▪', label: 'Retired' },
}

export function QuestionnairesPage() {
  const { hasRole, hasPermission } = useAuth()
  const isAdmin = hasRole('facility_admin')
  const canApprove = hasRole('clinician') && hasPermission('clinician_approver')
  const list = useResource((signal) => questionnairesApi.list(signal), 'questionnaires')
  const [viewing, setViewing] = useState<string | null>(null)
  const [newVersionFor, setNewVersionFor] = useState<QuestionnaireSummary | null>(null)
  const [creating, setCreating] = useState(false)

  return (
    <div className="space-y-6">
      <PageHeader
        title="Questionnaires"
        description="Versions move Draft → Approved (by a Clinician Approver) → Published (by a Facility Admin). Visits keep the version they started with."
        actions={
          isAdmin && !creating ? <Button onClick={() => setCreating(true)}>New questionnaire</Button> : undefined
        }
      />
      {!isAdmin && !canApprove && (
        <Notice tone="info">You can view questionnaires. Approving needs the Clinician Approver permission.</Notice>
      )}
      {creating && (
        <NewQuestionnaireForm
          onCancel={() => setCreating(false)}
          onCreated={() => {
            setCreating(false)
            void list.refresh()
          }}
        />
      )}
      {list.state.status === 'loading' && <LoadingState label="Loading questionnaires…" />}
      {list.state.status === 'error' && (
        <LoadError error={list.state.error} onRetry={list.retry} action="view questionnaires" />
      )}
      {list.state.status === 'ready' &&
        (list.state.data.items.length === 0 ? (
          <EmptyState title="No questionnaires yet">
            {isAdmin ? 'Create a questionnaire, then add a version.' : 'A Facility Admin has not created any yet.'}
          </EmptyState>
        ) : (
          list.state.data.items.map((q) => (
            <Card
              key={q.id}
              title={q.name}
              actions={
                isAdmin ? (
                  <Button variant="secondary" onClick={() => setNewVersionFor(q)}>
                    New version
                  </Button>
                ) : undefined
              }
            >
              {q.versions.length === 0 ? (
                <p className="text-sm text-ink-muted">No versions yet.</p>
              ) : (
                <ul className="divide-y divide-border">
                  {[...q.versions]
                    .sort((a, b) => b.version_no - a.version_no)
                    .map((v) => (
                      <VersionRow
                        key={v.id}
                        version={v}
                        isAdmin={isAdmin}
                        canApprove={canApprove}
                        onView={() => setViewing(v.id)}
                        onChanged={() => void list.refresh()}
                      />
                    ))}
                </ul>
              )}
            </Card>
          ))
        ))}
      {viewing && <QuestionnaireViewer versionId={viewing} onClose={() => setViewing(null)} />}
      {newVersionFor && (
        <NewVersionDialog
          questionnaireId={newVersionFor.id}
          questionnaireName={newVersionFor.name}
          baseVersionId={
            [...newVersionFor.versions].sort((a, b) => b.version_no - a.version_no)[0]?.id ?? null
          }
          onClose={() => setNewVersionFor(null)}
          onCreated={() => {
            setNewVersionFor(null)
            void list.refresh()
          }}
        />
      )}
    </div>
  )
}

function VersionRow({
  version,
  isAdmin,
  canApprove,
  onView,
  onChanged,
}: {
  version: QuestionnaireVersionSummary
  isAdmin: boolean
  canApprove: boolean
  onView: () => void
  onChanged: () => void
}) {
  const timeZone = useTimeZone()
  const action = useAction()
  const status = STATUS[version.status] ?? STATUS.draft
  const run = async (fn: () => Promise<unknown>) => {
    const result = await action.run(fn)
    if (result.ok) onChanged()
  }
  const missing =
    errorCode(action.error) === 'rules_reference_missing_questions' && action.error instanceof ApiError
      ? (action.error.details ?? [])
      : []

  return (
    <li className="space-y-2 py-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium">Version {version.version_no}</span>
            <StatusBadge tone={status.tone}>
              <span aria-hidden="true">{status.icon}</span>
              {status.label}
            </StatusBadge>
            {version.is_sample && (
              <StatusBadge tone="warn">
                <span aria-hidden="true">⚠</span>Sample — requires clinician review
              </StatusBadge>
            )}
          </div>
          <p className="text-xs text-ink-muted">
            {version.question_count} questions
            {version.approved_by_name &&
              ` · approved by ${version.approved_by_name}, ${formatDateTime(version.approved_at, timeZone)}`}
            {version.published_at && ` · published ${formatDateTime(version.published_at, timeZone)}`}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" onClick={onView} aria-label={`View questions of version ${version.version_no}`}>
            View questions
          </Button>
          {canApprove && version.status === 'draft' && (
            <Button
              loading={action.pending}
              onClick={() => void run(() => questionnairesApi.approve(version.id))}
              aria-label={`Approve version ${version.version_no}`}
            >
              Approve
            </Button>
          )}
          {isAdmin && version.status === 'approved' && (
            <Button
              loading={action.pending}
              onClick={() => void run(() => questionnairesApi.publish(version.id))}
              aria-label={`Publish version ${version.version_no}`}
            >
              Publish
            </Button>
          )}
        </div>
      </div>
      {missing.length > 0 ? (
        <div role="alert" className="rounded-card border border-danger-fg/30 bg-danger-bg p-3 text-danger-fg">
          <p className="font-semibold">Cannot publish: approved safety rules use questions this version removes.</p>
          <ul className="mt-1 list-disc pl-5">
            {missing.map((m, i) => (
              <li key={i}>
                Rule “{String(m.name ?? m.rule_id)}” uses question {String(m.question_id)}
              </li>
            ))}
          </ul>
          <p className="mt-1">Keep those questions, or retire or update the rules first.</p>
        </div>
      ) : (
        <ActionError error={action.error} action="approve or publish questionnaires" />
      )}
    </li>
  )
}

function NewQuestionnaireForm({ onCancel, onCreated }: { onCancel: () => void; onCreated: () => void }) {
  const [name, setName] = useState('')
  const [problem, setProblem] = useState<string | null>(null)
  const action = useAction()
  const onSubmit = async (event: FormEvent) => {
    event.preventDefault()
    if (!name.trim()) {
      setProblem('Enter a name.')
      return
    }
    setProblem(null)
    const result = await action.run(() => questionnairesApi.create(name.trim()))
    if (result.ok) onCreated()
  }
  return (
    <Card title="New questionnaire">
      <form noValidate onSubmit={(e) => void onSubmit(e)} className="space-y-3">
        <Field label="Name" required error={problem}>
          {(props) => <input {...props} className={inputClass} value={name} onChange={(e) => setName(e.target.value)} />}
        </Field>
        <ActionError error={action.error} action="create questionnaires" />
        <div className="flex flex-wrap gap-2">
          <Button type="submit" loading={action.pending}>Create</Button>
          <Button variant="secondary" disabled={action.pending} onClick={onCancel}>Cancel</Button>
        </div>
      </form>
    </Card>
  )
}
