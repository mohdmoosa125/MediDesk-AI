/**
 * Clinician review (/review/:encounterId): Original Answers on the left, the report draft on
 * the right. A draft never looks approved: it carries a "Draft — not approved" badge, the
 * draft label, and no PDF link until it is approved.
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { CareTeamChat } from '../messages/CareTeamChat'
import { Link, useParams } from 'react-router'
import { StatusBadge } from '../../components/StatusBadge'
import { Button, Card, ErrorBanner, LoadingState, Notice, PageHeader } from '../../components/ui'
import { api, ApiError, errorMessage, inBackground } from '../../lib/api'
import { ageFromBirthYear, formatDate, formatDateTime } from '../../lib/format'
import { MFA_ENROLLMENT_EVENT, useAuth } from '../auth/auth'
import { AnswersPanel, type Highlight } from './AnswersPanel'
import { approvalFingerprint, CHANNEL_LABELS, REVIEW_DECISION_LABELS, reportBadge } from './labels'
import { ReportView } from './ReportView'
import { ReviewActions } from './ReviewActions'
import { withFollowUpQuestions } from './followUps'
import {
  HPI_FIELD,
  LIST_FIELDS,
  SINGLE_FIELDS,
  type AiJobStatus,
  type ApprovalHistoryEntry,
  type DraftContent,
  type ReviewPayload,
} from './types'

type LoadState =
  | { kind: 'loading' }
  | { kind: 'error'; message: string; requestId?: string; notFound: boolean }
  | { kind: 'loaded'; data: ReviewPayload }

type Message = { tone: 'ok' | 'warn' | 'info'; text: string } | null

async function fetchReview(encounterId: string): Promise<LoadState> {
  try {
    const data = await api.get<ReviewPayload>(
      `/encounters/${encodeURIComponent(encounterId)}/review`,
    )
    return { kind: 'loaded', data }
  } catch (error) {
    if (error instanceof ApiError && error.status === 403 && error.code === 'mfa_enrollment_required') {
      window.dispatchEvent(new Event(MFA_ENROLLMENT_EVENT))
    }
    return {
      kind: 'error',
      message: errorMessage(error),
      requestId: error instanceof ApiError ? error.requestId : undefined,
      notFound: error instanceof ApiError && error.status === 404,
    }
  }
}

/** While the background AI job is queued or running, the page re-checks this often. */
export const AI_JOB_POLL_MS = 5000
const JOB_ACTIVE = new Set<AiJobStatus | undefined>(['queued', 'running'])

const EDITABLE = new Set(['draft', 'needs_rereview', 'rejected'])
const DECIDABLE = new Set(['draft', 'needs_rereview'])

const STALE_MESSAGE =
  'A newer version of this report was saved elsewhere. The page has been reloaded with the latest version; your changes were not saved — please check it and make them again.'

/** 409 answers_changed: the patient's original answers changed after this version was made. */
const ANSWERS_CHANGED_MESSAGE =
  "The patient's answers changed after this version was made. The page has been reloaded with the latest version built from the current answers — check it again before approving."

function conflictMessage(code: string | undefined): string {
  return code === 'answers_changed' ? ANSWERS_CHANGED_MESSAGE : STALE_MESSAGE
}

/** Empty statements cannot be saved; clinician-added empty ones are dropped. */
function prepareForSave(content: DraftContent): { content: DraftContent } | { error: string } {
  const fields = { ...content.fields } as Record<string, unknown>
  for (const field of LIST_FIELDS) {
    const kept = content.fields[field].filter(
      (s) => s.text.trim() !== '' || s.source_answer_ids.length > 0,
    )
    if (kept.some((s) => s.text.trim() === '')) {
      return { error: 'A statement cannot be empty. Use “Mark incorrect” instead of deleting its text.' }
    }
    fields[field] = kept.map((s) => ({ ...s, text: s.text.trim() }))
  }
  const followUps = content.fields[HPI_FIELD]
  if (followUps !== undefined) {
    const kept = followUps.filter((s) => s.text.trim() !== '' || s.source_answer_ids.length > 0)
    if (kept.some((s) => s.text.trim() === '')) {
      return { error: 'A statement cannot be empty. Use “Mark incorrect” instead of deleting its text.' }
    }
    fields[HPI_FIELD] = kept.map((s) => ({ ...s, text: s.text.trim() }))
  }
  for (const field of SINGLE_FIELDS) {
    const statement = content.fields[field]
    if (statement && statement.text.trim() === '') {
      if (statement.source_answer_ids.length > 0) {
        return { error: 'A statement cannot be empty. Use “Mark incorrect” instead of deleting its text.' }
      }
      fields[field] = null
    }
  }
  return { content: { ...content, fields: fields as DraftContent['fields'] } }
}

export function ReviewPage() {
  const { encounterId = '' } = useParams()
  const { me } = useAuth()
  const timeZone = me?.clinic.timezone ?? 'Asia/Kolkata'
  const [state, setState] = useState<LoadState>({ kind: 'loading' })
  const [message, setMessage] = useState<Message>(null)
  const [highlight, setHighlight] = useState<Highlight | null>(null)
  const [editing, setEditing] = useState<DraftContent | null>(null)
  const [busy, setBusy] = useState<null | 'save' | 'retry' | 'use_draft'>(null)
  const [editError, setEditError] = useState<string | null>(null)
  // The version an edit started from: saving is checked against it (409 stale if it moved).
  const [editingBase, setEditingBase] = useState<string | null>(null)
  const idCounter = useRef(0)
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    let active = true
    void fetchReview(encounterId).then((next) => {
      if (active) setState(next)
    })
    return () => {
      active = false
      mounted.current = false
    }
  }, [encounterId])

  const reload = useCallback(
    (nextMessage: Message = null) => {
      setEditing(null)
      setEditingBase(null)
      setEditError(null)
      setHighlight(null)
      setMessage(nextMessage)
      void fetchReview(encounterId).then((next) => mounted.current && setState(next))
    },
    [encounterId],
  )

  /**
   * Fetch the latest data without touching edits, highlights or messages. A failed refresh
   * keeps what is on screen. Returns the new data (or null).
   */
  const refreshQuietly = useCallback(async (): Promise<ReviewPayload | null> => {
    const next = await fetchReview(encounterId)
    if (!mounted.current || next.kind !== 'loaded') return null
    setState(next)
    return next.data
  }, [encounterId])

  // Background AI drafting: poll while the job is queued or running; stop on unmount or done.
  const jobStatus = state.kind === 'loaded' ? state.data.ai_job?.status : undefined
  const jobActive = JOB_ACTIVE.has(jobStatus)
  useEffect(() => {
    if (!jobActive) return
    let active = true
    let inFlight = false
    const timer = window.setInterval(() => {
      if (inFlight) return
      inFlight = true
      void inBackground(refreshQuietly)
        .then((data) => {
          if (!active || !data) return
          const status = data.ai_job?.status
          if (status === 'failed') {
            setMessage({
              tone: 'warn',
              text: 'The AI draft could not be prepared. The Basic Draft is shown; you can retry the AI draft.',
            })
          } else if (!JOB_ACTIVE.has(status)) {
            setMessage({
              tone: 'info',
              text: data.newer_ai_draft
                ? 'The AI draft is ready. It has not replaced your current version — use “Use newer draft” to switch.'
                : 'The AI draft is ready. Check it against the original answers.',
            })
          }
        })
        .finally(() => {
          inFlight = false
        })
    }, AI_JOB_POLL_MS)
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [jobActive, refreshQuietly])

  useEffect(() => {
    if (!highlight) return
    const target = document.querySelector('[data-highlighted="true"]')
    if (target && 'scrollIntoView' in target && typeof target.scrollIntoView === 'function') {
      target.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
    }
  }, [highlight])

  if (state.kind === 'loading') return <LoadingState label="Loading review…" />
  if (state.kind === 'error') {
    return (
      <div className="space-y-4">
        <PageHeader title="Review" />
        <ErrorBanner
          title={state.notFound ? 'Review not found' : 'Could not load the review'}
          message={state.message}
          requestId={state.requestId}
          onRetry={state.notFound ? undefined : () => reload()}
        />
        <Link to="/review" className="inline-flex min-h-6 items-center text-sm font-medium text-brand-700 underline">
          Back to review queue
        </Link>
      </div>
    )
  }

  const { data } = state
  // Questionnaire questions plus the kiosk AI follow-up questions (after the main complaint).
  const questions = withFollowUpQuestions(data.questionnaire.questions, data.answers)
  const report = data.report
  const status = report?.status ?? 'draft'
  const badge = reportBadge(status)
  const approved = status === 'approved'
  const content = editing ?? report?.current_version.content ?? null
  const approval = report?.reviews
    .filter((review) => review.decision === 'approve')
    .sort((a, b) => b.created_at.localeCompare(a.created_at))[0]
  const history: ApprovalHistoryEntry[] | null = data.approval_history
    ? [...data.approval_history].sort((a, b) => b.at.localeCompare(a.at))
    : null
  const latestApproval = history?.find((entry) => entry.decision === 'approve') ?? null
  const fingerprint = approved ? approvalFingerprint(latestApproval?.content_sha256) : null
  const unresolvedAlerts =
    data.unresolved_alerts_count ?? data.alerts.filter((alert) => alert.status !== 'resolved').length

  function select(key: string, answerIds: string[], questionIds: string[]) {
    setHighlight((prev) =>
      prev?.key === key
        ? null
        : { key, answerIds: new Set(answerIds), questionIds: new Set(questionIds) },
    )
  }

  async function saveVersion() {
    if (!report || !editing) return
    const prepared = prepareForSave(editing)
    if ('error' in prepared) {
      setEditError(prepared.error)
      return
    }
    setBusy('save')
    setEditError(null)
    try {
      await api.post(`/reports/${report.id}/versions`, {
        base_version_id: editingBase ?? report.current_version.id,
        content: prepared.content,
      })
      reload({ tone: 'ok', text: 'Your changes were saved as a new version.' })
    } catch (err) {
      if (
        err instanceof ApiError &&
        err.status === 409 &&
        (err.code === 'stale' || err.code === 'answers_changed')
      ) {
        reload({ tone: 'warn', text: conflictMessage(err.code) })
      } else {
        setEditError(errorMessage(err))
      }
    } finally {
      setBusy(null)
    }
  }

  async function retryAi() {
    setBusy('retry')
    setMessage(null)
    try {
      const result = await api.post<{
        draft?: { id: string } | null
        outcome?: string
        ai_job?: { status: AiJobStatus } | null
      }>(`/encounters/${encodeURIComponent(encounterId)}/drafts/retry`)
      const queued =
        result.outcome === 'queued' || JOB_ACTIVE.has(result.ai_job?.status ?? undefined)
      reload(
        queued
          ? {
              tone: 'info',
              text: 'A new AI draft was requested. It is being prepared; your current version stays until you choose to switch.',
            }
          : result.draft
            ? {
              tone: 'info',
              text: 'A new AI draft was created. It has not replaced your current version — use “Use newer draft” to switch.',
            }
          : {
              tone: 'warn',
              text: `The AI draft could not be created (${result.outcome ?? 'failed'}). The current draft is unchanged.`,
            },
      )
    } catch (err) {
      setMessage({ tone: 'warn', text: errorMessage(err) })
    } finally {
      setBusy(null)
    }
  }

  async function switchToNewerDraft(draftId: string) {
    if (!report) return
    setBusy('use_draft')
    try {
      await api.post(`/reports/${report.id}/use-draft`, { draft_id: draftId })
      reload({ tone: 'info', text: 'Switched to the newer AI draft (saved as a new version).' })
    } catch (err) {
      if (err instanceof ApiError && err.status === 409 && err.code === 'answers_changed') {
        reload({ tone: 'warn', text: ANSWERS_CHANGED_MESSAGE })
      } else {
        setMessage({ tone: 'warn', text: errorMessage(err) })
      }
    } finally {
      setBusy(null)
    }
  }

  const pdfBase = report ? `/api/v1/reports/${report.id}/pdf` : ''

  return (
    <div className="space-y-4">
      <PageHeader
        title={`Review — token ${data.encounter.token_number}`}
        documentTitle={`Review ${data.encounter.token_number}`}
        description={`${data.department.name} · visit ${formatDate(data.encounter.visit_date)}`}
        actions={
          <Link to="/review" className="inline-flex min-h-6 items-center text-sm font-medium text-brand-700 underline">
            Back to review queue
          </Link>
        }
      />

      <Card>
        <dl className="grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <dt className="text-xs text-ink-muted">Patient</dt>
            <dd className="font-semibold">{data.patient.full_name}</dd>
          </div>
          <div>
            <dt className="text-xs text-ink-muted">Born / age / sex</dt>
            <dd>
              {data.patient.birth_year} · {ageFromBirthYear(data.patient.birth_year)} y ·{' '}
              {data.patient.sex}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-ink-muted">Patient no. / UHID</dt>
            <dd>
              {data.patient.patient_number} · {data.patient.uhid ?? 'no UHID'}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-ink-muted">Intake</dt>
            <dd>
              {data.intake
                ? [
                    data.intake.channel ? (CHANNEL_LABELS[data.intake.channel] ?? data.intake.channel) : null,
                    data.intake.respondent ? `answered by ${data.intake.respondent}` : null,
                    data.intake.language ? `language ${data.intake.language}` : null,
                    data.intake.submitted_at
                      ? `submitted ${formatDateTime(data.intake.submitted_at, timeZone)}`
                      : null,
                  ]
                    .filter(Boolean)
                    .join(' · ')
                : 'No intake recorded'}
            </dd>
          </div>
        </dl>
        {data.questionnaire.is_sample && (
          <p className="mt-2 text-xs font-medium text-warn-fg">
            Sample questionnaire (version {data.questionnaire.version_no}) — requires clinician review.
          </p>
        )}
      </Card>

      {message && (
        <div role={message.tone === 'warn' ? 'alert' : 'status'}>
          <Notice tone={message.tone}>{message.text}</Notice>
        </div>
      )}

      {jobActive && (
        <div role="status" data-testid="ai-job-status">
          <Notice tone="info">
            <span
              aria-hidden="true"
              className="mr-2 inline-block h-3 w-3 animate-spin rounded-full border-2 border-current border-t-transparent align-middle"
            />
            AI draft is being prepared — you can review the answers and the Basic Draft now.
          </Notice>
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-2 lg:items-start">
        <AnswersPanel
          answers={data.answers}
          questions={questions}
          highlight={highlight}
          timeZone={timeZone}
        />

        <div className="space-y-4">
          {data.alerts.length > 0 && (
            <section
              aria-labelledby="alerts-title"
              className="rounded-card border-2 border-danger-fg/40 bg-danger-bg p-4 text-sm text-danger-fg"
            >
              <h2 id="alerts-title" className="font-semibold">
                <span aria-hidden="true">⚠ </span>Safety alerts for this visit
              </h2>
              <ul className="mt-1 space-y-0.5">
                {data.alerts.map((alert) => (
                  <li key={alert.id}>
                    {alert.rule_name ?? (alert.kind === 'manual' ? 'Manual alert' : alert.kind)} —{' '}
                    <strong>{alert.status}</strong> · {formatDateTime(alert.created_at, timeZone)}
                  </li>
                ))}
              </ul>
              <Link to="/alerts" className="mt-1 inline-block underline">
                Open alerts
              </Link>
            </section>
          )}

          <section
            aria-labelledby="report-title"
            className="space-y-4 rounded-card border border-border bg-surface-raised p-4 shadow-card"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="report-title" className="text-base font-semibold">
                Intake report
                {report && (
                  <span className="font-normal text-ink-muted">
                    {' '}
                    — version {report.current_version.version_no}
                  </span>
                )}
              </h2>
              <StatusBadge tone={badge.tone}>{badge.label}</StatusBadge>
            </div>

            {!report || !content ? (
              <p className="text-sm text-ink-muted">
                No draft yet. It is created when the intake is submitted.
              </p>
            ) : (
              <>
                {approved ? (
                  <Notice tone="ok">
                    <p className="font-semibold">
                      Approved
                      {approval
                        ? ` by ${approval.clinician_name} at ${formatDateTime(approval.created_at, timeZone)}`
                        : ''}
                    </p>
                    <p className="mt-1 text-xs">
                      Built from {content.draft_kind === 'ai' ? 'an AI-assisted draft' : 'a basic draft (no AI)'}. Not a diagnosis or treatment plan.
                    </p>
                    {fingerprint && (
                      <p className="mt-1 text-xs">
                        Approval fingerprint:{' '}
                        <code className="font-mono text-sm font-semibold" data-testid="approval-fingerprint">
                          {fingerprint}
                        </code>
                        <span className="block opacity-80">
                          Printed on the PDF footer. Matching codes mean a printed copy shows this
                          approved version.
                        </span>
                      </p>
                    )}
                    <div className="mt-2 flex flex-wrap gap-3">
                      <a href={pdfBase} target="_blank" rel="noopener noreferrer" className="font-medium underline">
                        Open PDF
                      </a>
                      <a href={`${pdfBase}?download=1`} className="font-medium underline">
                        Download PDF
                      </a>
                    </div>
                  </Notice>
                ) : (
                  <div className="rounded-card border-2 border-warn-fg/50 bg-warn-bg p-3 text-sm font-semibold text-warn-fg">
                    {content.label}
                    {status === 'needs_rereview' && (
                      <p className="mt-1 font-normal">
                        Answers changed after an earlier approval. That approval no longer applies —
                        review again.
                      </p>
                    )}
                    {status === 'rejected' && (
                      <p className="mt-1 font-normal">
                        This draft was rejected. Editing it creates a new draft version.
                      </p>
                    )}
                  </div>
                )}

                {data.newer_ai_draft && !approved && !editing && (
                  <Notice tone="info">
                    <p>
                      A newer AI draft was created at{' '}
                      {formatDateTime(data.newer_ai_draft.created_at, timeZone)}. It has not replaced
                      the current version.
                    </p>
                    <Button
                      variant="secondary"
                      className="mt-2"
                      loading={busy === 'use_draft'}
                      onClick={() => data.newer_ai_draft && void switchToNewerDraft(data.newer_ai_draft.id)}
                    >
                      Use newer draft
                    </Button>
                  </Notice>
                )}

                {EDITABLE.has(status) && (
                  <div className="flex flex-wrap gap-2">
                    {editing ? (
                      <>
                        <Button loading={busy === 'save'} onClick={() => void saveVersion()}>
                          Save as new version
                        </Button>
                        <Button
                          variant="ghost"
                          onClick={() => {
                            setEditing(null)
                            setEditingBase(null)
                            setEditError(null)
                          }}
                        >
                          Cancel editing
                        </Button>
                      </>
                    ) : (
                      <>
                        <Button
                          variant="secondary"
                          onClick={() => {
                            setMessage(null)
                            setHighlight(null)
                            setEditingBase(report.current_version.id)
                            setEditing(JSON.parse(JSON.stringify(report.current_version.content)))
                          }}
                        >
                          Edit report
                        </Button>
                        <Button
                          variant="ghost"
                          loading={busy === 'retry'}
                          onClick={() => void retryAi()}
                        >
                          Retry AI draft
                        </Button>
                      </>
                    )}
                  </div>
                )}
                {editError && <ErrorBanner title="Not saved" message={editError} />}

                <ReportView
                  content={content}
                  questions={questions}
                  editing={!!editing}
                  approved={data.report?.status === 'approved'}
                  encounterId={encounterId}
                  voiceEnabled={me?.clinic.voice_enabled ?? false}
                  selectedKey={highlight?.key ?? null}
                  onSelect={select}
                  onChange={setEditing}
                  newStatementId={() => {
                    idCounter.current += 1
                    return `clinician-${Date.now().toString(36)}-${idCounter.current}`
                  }}
                />
              </>
            )}
          </section>

          {report && DECIDABLE.has(status) && (
            <ReviewActions
              key={report.current_version.id}
              reportId={report.id}
              versionId={report.current_version.id}
              versionNo={report.current_version.version_no}
              content={report.current_version.content}
              alerts={data.alerts}
              unresolvedAlertsCount={unresolvedAlerts}
              onRefresh={() => void refreshQuietly()}
              disabledReason={editing ? 'Save or cancel your edits before making a decision.' : null}
              onDone={(text) => reload({ tone: 'ok', text })}
              onStale={(code) => reload({ tone: 'warn', text: conflictMessage(code) })}
            />
          )}

          <section
            aria-labelledby="care-team-title"
            className="rounded-card border border-border bg-surface-raised p-4 text-sm shadow-card"
          >
            <h2 id="care-team-title" className="mb-2 text-base font-semibold">
              Care team
            </h2>
            <CareTeamChat encounterId={encounterId} compact />
          </section>

          {report && (
            <section
              aria-labelledby="history-title"
              className="rounded-card border border-border bg-surface-raised p-4 text-sm shadow-card"
            >
              <h2 id="history-title" className="text-base font-semibold">
                History
              </h2>
              <h3 className="mt-2 text-xs font-semibold text-ink-muted uppercase">Versions</h3>
              <ul className="mt-1 space-y-0.5">
                {[...report.versions]
                  .sort((a, b) => b.version_no - a.version_no)
                  .map((version) => (
                    <li key={version.id}>
                      Version {version.version_no} — {version.created_by_name ?? 'system'},{' '}
                      {formatDateTime(version.created_at, timeZone)}
                      {version.id === report.current_version.id && ' · current'}
                      {version.id === report.approved_version_id && ' · approved version'}
                    </li>
                  ))}
              </ul>
              {history ? (
                <ApprovalHistory entries={history} timeZone={timeZone} />
              ) : report.reviews.length > 0 && (
                <>
                  <h3 className="mt-3 text-xs font-semibold text-ink-muted uppercase">Decisions</h3>
                  <ul className="mt-1 space-y-0.5">
                    {report.reviews.map((review, index) => (
                      <li key={index}>
                        {REVIEW_DECISION_LABELS[review.decision] ?? review.decision} by{' '}
                        {review.clinician_name}, {formatDateTime(review.created_at, timeZone)}
                        {review.reason ? ` — “${review.reason}”` : ''}
                      </li>
                    ))}
                  </ul>
                </>
              )}
              {data.consent && (
                <p className="mt-3 text-xs text-ink-muted">
                  Consent {data.consent.decision}, {formatDateTime(data.consent.created_at, timeZone)}
                </p>
              )}
            </section>
          )}
        </div>
      </div>
    </div>
  )
}

function ApprovalHistory({
  entries,
  timeZone,
}: {
  entries: ApprovalHistoryEntry[]
  timeZone: string
}) {
  return (
    <section aria-labelledby="approval-history-title" className="mt-3">
      <h3 id="approval-history-title" className="text-xs font-semibold text-ink-muted uppercase">
        Approval history
      </h3>
      {entries.length === 0 ? (
        <p className="mt-1 text-ink-muted">No decisions yet.</p>
      ) : (
        <ol className="mt-1 space-y-2">
          {entries.map((entry, index) => {
            const fingerprint =
              entry.decision === 'approve' ? approvalFingerprint(entry.content_sha256) : null
            return (
              <li key={`${entry.at}-${index}`} className="border-b border-border pb-2 last:border-0">
                <p>
                  <strong>{REVIEW_DECISION_LABELS[entry.decision] ?? entry.decision}</strong> by{' '}
                  {entry.clinician_name}, {formatDateTime(entry.at, timeZone)}
                  {entry.version_no != null && ` · version ${entry.version_no}`}
                </p>
                {entry.reason && <p className="text-ink-muted">Reason: “{entry.reason}”</p>}
                <div className="mt-1 flex flex-wrap gap-1.5">
                  {entry.mfa_verified && <StatusBadge tone="ok">MFA-verified</StatusBadge>}
                  {entry.alerts_acknowledged && (
                    <StatusBadge tone="warn">Alerts acknowledged</StatusBadge>
                  )}
                  {fingerprint && (
                    <span className="text-xs text-ink-muted">
                      Fingerprint <code className="font-mono">{fingerprint}</code>
                    </span>
                  )}
                </div>
              </li>
            )
          })}
        </ol>
      )}
    </section>
  )
}
