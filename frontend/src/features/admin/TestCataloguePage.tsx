import { useState } from 'react'
import type { FormEvent } from 'react'
import { Button, Card, EmptyState, Field, inputClass, LoadingState, Notice, PageHeader } from '../../components/ui'
import { StatusBadge } from '../../components/StatusBadge'
import { formatDateTime } from '../../lib/format'
import { useAuth } from '../auth/auth'
import { ActionError, LoadError } from '../dashboard/shared/ErrorView'
import { fieldErrors } from '../dashboard/shared/errors'
import { useAction, useResource, useTimeZone } from '../dashboard/shared/resource'
import { testCatalogueApi } from './api'
import type { TestCatalogueEntry } from './api'

export const PLACEHOLDER_LABEL = 'Placeholder — not clinically validated'
export const SAMPLE_LABEL = 'Sample — not clinically validated'
const CODE_PATTERN = /^[a-z0-9_]{2,40}$/

/** Facility test catalogue: the only tests the AI may suggest. Changes need a second person. */
export function TestCataloguePage() {
  const { hasRole, hasPermission } = useAuth()
  const canEdit = hasRole('facility_admin', 'clinician')
  const canApprove = hasRole('clinician') && hasPermission('clinician_approver')
  const entries = useResource((signal) => testCatalogueApi.list(signal), 'test-catalogue')
  const [creating, setCreating] = useState(false)
  const [showRetired, setShowRetired] = useState(false)

  return (
    <div className="space-y-6">
      <PageHeader
        title="Test catalogue"
        description="Tests the AI may suggest for the doctor's consideration. Only approved tests are offered; the doctor decides."
        actions={canEdit && !creating ? <Button onClick={() => setCreating(true)}>Add test</Button> : undefined}
      />
      <Notice tone="warn">
        <span aria-hidden="true">⚠ </span>
        New tests start as a placeholder and are not offered to the AI until a Clinician Approver
        who did not add them approves them. Retired tests are kept for the record but never offered.
      </Notice>
      {creating && (
        <CatalogueEntryForm
          onCancel={() => setCreating(false)}
          onCreated={() => {
            setCreating(false)
            void entries.refresh()
          }}
        />
      )}
      <label className="flex min-h-6 items-center gap-2 text-sm">
        <input type="checkbox" checked={showRetired} onChange={(e) => setShowRetired(e.target.checked)} />
        Show retired tests
      </label>
      {entries.state.status === 'loading' && <LoadingState label="Loading the test catalogue…" />}
      {entries.state.status === 'error' && (
        <LoadError error={entries.state.error} onRetry={entries.retry} action="view the test catalogue" />
      )}
      {entries.state.status === 'ready' &&
        (() => {
          const shown = entries.state.data.items.filter((e) => showRetired || e.status !== 'retired')
          if (shown.length === 0)
            return (
              <EmptyState title="No tests to show">
                Without approved tests the AI makes no test suggestions.
              </EmptyState>
            )
          return (
            <ul className="space-y-3">
              {shown.map((entry) => (
                <li key={entry.id}>
                  <EntryCard
                    entry={entry}
                    canEdit={canEdit}
                    canApprove={canApprove}
                    onChanged={() => void entries.refresh()}
                  />
                </li>
              ))}
            </ul>
          )
        })()}
    </div>
  )
}

function EntryStatus({ entry }: { entry: TestCatalogueEntry }) {
  const badges = []
  if (entry.status === 'placeholder')
    badges.push(
      <StatusBadge key="status" tone="warn">
        <span aria-hidden="true">⚠</span>
        {PLACEHOLDER_LABEL}
      </StatusBadge>,
    )
  else if (entry.status === 'approved')
    badges.push(
      <StatusBadge key="status" tone="ok">
        <span aria-hidden="true">✓</span>Approved
      </StatusBadge>,
    )
  else
    badges.push(
      <StatusBadge key="status" tone="neutral">
        <span aria-hidden="true">▪</span>Retired
      </StatusBadge>,
    )
  if (entry.is_sample)
    badges.push(
      <StatusBadge key="sample" tone="info">
        {SAMPLE_LABEL}
      </StatusBadge>,
    )
  return <span className="flex flex-wrap gap-1">{badges}</span>
}

function EntryCard({
  entry,
  canEdit,
  canApprove,
  onChanged,
}: {
  entry: TestCatalogueEntry
  canEdit: boolean
  canApprove: boolean
  onChanged: () => void
}) {
  const { me } = useAuth()
  const timeZone = useTimeZone()
  const action = useAction()
  const [confirmRetire, setConfirmRetire] = useState(false)
  const addedByMe = entry.created_by_id !== null && entry.created_by_id === me?.id
  const run = async (fn: () => Promise<unknown>) => {
    await action.run(fn)
    setConfirmRetire(false)
    // Refresh after a refusal too (e.g. 409/404): someone else may have changed the entry, so
    // the buttons must show the current state. The error stays on this card while it is listed.
    onChanged()
  }

  return (
    <Card
      title={
        <span>
          {entry.name_en} <span className="text-sm font-normal text-ink-muted">· {entry.code}</span>
        </span>
      }
      actions={<EntryStatus entry={entry} />}
    >
      <div className="space-y-2 text-sm">
        {entry.name_hi && (
          <p>
            <span className="text-ink-muted">Hindi: </span>
            <span lang="hi">{entry.name_hi}</span>
          </p>
        )}
        <p className="text-xs text-ink-muted">
          {entry.created_by_name ? `Added by ${entry.created_by_name}` : 'Added'}
          {entry.approved_by_name &&
            ` · Approved by ${entry.approved_by_name}, ${formatDateTime(entry.approved_at, timeZone)}`}
          {entry.retired_at && ` · Retired ${formatDateTime(entry.retired_at, timeZone)}`}
        </p>
        <ActionError error={action.error} action="change the test catalogue" />
        <div className="flex flex-wrap gap-2">
          {canApprove && entry.status === 'placeholder' && !addedByMe && (
            <Button
              loading={action.pending}
              onClick={() => void run(() => testCatalogueApi.approve(entry.id))}
              aria-label={`Approve test ${entry.name_en}`}
            >
              Approve
            </Button>
          )}
          {canApprove && entry.status === 'placeholder' && addedByMe && (
            <span className="self-center text-xs text-ink-muted">
              You added this test. Another Clinician Approver must approve it.
            </span>
          )}
          {canEdit && entry.status !== 'retired' && !confirmRetire && (
            <Button
              variant="secondary"
              disabled={action.pending}
              onClick={() => setConfirmRetire(true)}
              aria-label={`Retire test ${entry.name_en}`}
            >
              Retire
            </Button>
          )}
          {confirmRetire && (
            <>
              <span className="self-center">Retired tests are no longer offered to the AI.</span>
              <Button
                variant="danger"
                loading={action.pending}
                onClick={() => void run(() => testCatalogueApi.retire(entry.id))}
              >
                Confirm retire
              </Button>
              <Button variant="secondary" disabled={action.pending} onClick={() => setConfirmRetire(false)}>
                Cancel
              </Button>
            </>
          )}
        </div>
      </div>
    </Card>
  )
}

function CatalogueEntryForm({ onCancel, onCreated }: { onCancel: () => void; onCreated: () => void }) {
  const [code, setCode] = useState('')
  const [nameEn, setNameEn] = useState('')
  const [nameHi, setNameHi] = useState('')
  const [errors, setErrors] = useState<Record<string, string>>({})
  const action = useAction()

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault()
    const found: Record<string, string> = {}
    const cleanCode = code.trim()
    const cleanEn = nameEn.trim().replace(/\s+/g, ' ')
    const cleanHi = nameHi.trim().replace(/\s+/g, ' ')
    if (!CODE_PATTERN.test(cleanCode))
      found.code = 'Use 2 to 40 lower-case letters, digits or _ (for example blood_sugar_random).'
    if (cleanEn.length < 2 || cleanEn.length > 80) found.name_en = 'Enter 2 to 80 characters.'
    if (cleanHi.length > 80) found.name_hi = 'Keep the Hindi name to 80 characters or fewer.'
    setErrors(found)
    if (Object.keys(found).length > 0) return
    const result = await action.run(() =>
      testCatalogueApi.create({ code: cleanCode, name_en: cleanEn, ...(cleanHi ? { name_hi: cleanHi } : {}) }),
    )
    if (result.ok) onCreated()
  }

  const shown = { ...fieldErrors(action.error), ...errors }

  return (
    <Card title="Add a test">
      <form noValidate onSubmit={(e) => void onSubmit(e)} className="space-y-4">
        <p className="text-sm text-ink-muted">
          New tests start as <strong>{PLACEHOLDER_LABEL}</strong> and are not offered to the AI until
          another Clinician Approver approves them.
        </p>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Code" required hint="Lower-case letters, digits and _" error={shown.code}>
            {(props) => (
              <input
                {...props}
                className={inputClass}
                value={code}
                autoCapitalize="none"
                spellCheck={false}
                onChange={(e) => setCode(e.target.value)}
              />
            )}
          </Field>
          <Field label="Name (English)" required error={shown.name_en}>
            {(props) => <input {...props} className={inputClass} value={nameEn} onChange={(e) => setNameEn(e.target.value)} />}
          </Field>
          <Field label="Name (Hindi)" hint="Optional" error={shown.name_hi}>
            {(props) => (
              <input {...props} lang="hi" className={inputClass} value={nameHi} onChange={(e) => setNameHi(e.target.value)} />
            )}
          </Field>
        </div>
        <ActionError error={action.error} action="add the test" />
        <div className="flex flex-wrap gap-2">
          <Button type="submit" loading={action.pending}>
            Save as placeholder
          </Button>
          <Button variant="secondary" disabled={action.pending} onClick={onCancel}>
            Cancel
          </Button>
        </div>
      </form>
    </Card>
  )
}
