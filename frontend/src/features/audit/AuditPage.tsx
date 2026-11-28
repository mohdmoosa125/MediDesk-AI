import { useState } from 'react'
import type { FormEvent } from 'react'
import { Button, EmptyState, Field, inputClass, LoadingState, Notice, PageHeader, TableScroll } from '../../components/ui'
import { formatDateTime } from '../../lib/format'
import { usersApi } from '../admin/api'
import { useAuth } from '../auth/auth'
import { LoadError } from '../dashboard/shared/ErrorView'
import { Pager } from '../dashboard/shared/Pager'
import { useResource, useTimeZone } from '../dashboard/shared/resource'
import { EMPTY_AUDIT_FILTERS, auditApi } from './api'
import type { AuditEvent, AuditFilters } from './api'

const TARGET_TYPES = [
  'user',
  'session',
  'clinic',
  'department',
  'patient',
  'encounter',
  'intake_session',
  'intake_answer',
  'questionnaire_version',
  'safety_rule',
  'safety_alert',
  'report',
  'privacy_notice',
]

export function AuditPage() {
  const { hasRole } = useAuth()
  const timeZone = useTimeZone()
  const isAdmin = hasRole('facility_admin')
  const [draft, setDraft] = useState<AuditFilters>(EMPTY_AUDIT_FILTERS)
  const [applied, setApplied] = useState<AuditFilters>(EMPTY_AUDIT_FILTERS)
  const [page, setPage] = useState(1)
  const [dateError, setDateError] = useState<string | null>(null)

  const events = useResource(
    (signal) => auditApi.list(applied, page, signal),
    `audit:${JSON.stringify(applied)}:${page}`,
  )
  const users = useResource((signal) => usersApi.list(1, signal), 'audit-users', { enabled: isAdmin })

  const set = (name: keyof AuditFilters) => (value: string) => setDraft({ ...draft, [name]: value })

  const apply = (event: FormEvent) => {
    event.preventDefault()
    if (draft.date_from && draft.date_to && draft.date_from > draft.date_to) {
      setDateError('The start date must be on or before the end date.')
      return
    }
    setDateError(null)
    setApplied({ ...draft, action: draft.action.trim(), target_type: draft.target_type.trim() })
    setPage(1)
  }

  const clear = () => {
    setDraft(EMPTY_AUDIT_FILTERS)
    setApplied(EMPTY_AUDIT_FILTERS)
    setDateError(null)
    setPage(1)
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Audit log"
        description="Who did what, and when. Newest first. Entries never contain patient answers or report text."
        actions={
          <a
            href={auditApi.exportUrl(applied)}
            download
            className="inline-flex items-center rounded-md border border-border bg-surface-raised px-3.5 py-2 text-sm font-medium hover:bg-surface"
          >
            Export CSV
            <span className="sr-only"> of the filtered audit events (up to 10,000 rows)</span>
          </a>
        }
      />
      {!isAdmin && (
        <Notice tone="info">As Technical Admin you see sign-in (auth.) and system events only.</Notice>
      )}

      <form
        noValidate
        onSubmit={apply}
        aria-label="Audit filters"
        className="grid gap-3 rounded-card border border-border bg-surface-raised p-4 shadow-card sm:grid-cols-2 lg:grid-cols-5"
      >
        <Field label="From date" error={dateError}>
          {(props) => <input {...props} type="date" className={inputClass} value={draft.date_from} onChange={(e) => set('date_from')(e.target.value)} />}
        </Field>
        <Field label="To date">
          {(props) => <input {...props} type="date" className={inputClass} value={draft.date_to} onChange={(e) => set('date_to')(e.target.value)} />}
        </Field>
        <Field label="Action" hint="e.g. patient.create or auth.login">
          {(props) => <input {...props} className={inputClass} value={draft.action} onChange={(e) => set('action')(e.target.value)} />}
        </Field>
        <Field label="Target type">
          {(props) => (
            <select {...props} className={inputClass} value={draft.target_type} onChange={(e) => set('target_type')(e.target.value)}>
              <option value="">Any</option>
              {TARGET_TYPES.map((t) => (
                <option key={t} value={t}>{t}</option>
              ))}
            </select>
          )}
        </Field>
        {isAdmin && (
          <Field label="Staff member">
            {(props) => (
              <select {...props} className={inputClass} value={draft.actor_user_id} onChange={(e) => set('actor_user_id')(e.target.value)}>
                <option value="">Anyone</option>
                {users.state.status === 'ready' &&
                  users.state.data.items.map((u) => (
                    <option key={u.id} value={u.id}>{u.full_name} ({u.username})</option>
                  ))}
              </select>
            )}
          </Field>
        )}
        <div className="flex flex-wrap items-end gap-2 sm:col-span-2 lg:col-span-5">
          <Button type="submit" disabled={events.state.status === 'loading'}>Apply filters</Button>
          <Button variant="secondary" onClick={clear}>Clear</Button>
        </div>
      </form>

      {events.state.status === 'loading' && <LoadingState label="Loading audit events…" />}
      {events.state.status === 'error' && (
        <LoadError error={events.state.error} onRetry={events.retry} action="view the audit log" />
      )}
      {events.state.status === 'ready' &&
        (events.state.data.items.length === 0 ? (
          <EmptyState title="No audit events match these filters">Widen the dates or clear the filters.</EmptyState>
        ) : (
          <div>
            <AuditTable items={events.state.data.items} timeZone={timeZone} />
            <Pager
              page={events.state.data.page}
              pageSize={events.state.data.page_size}
              total={events.state.data.total}
              label="Audit log pages"
              onPage={setPage}
            />
          </div>
        ))}
    </div>
  )
}

function AuditTable({ items, timeZone }: { items: AuditEvent[]; timeZone: string }) {
  return (
    <TableScroll label="Audit events" className="rounded-card border border-border bg-surface-raised shadow-card">
      <table className="w-full min-w-[48rem] text-left text-sm">
        <caption className="sr-only">Audit events</caption>
        <thead className="border-b border-border bg-surface text-xs text-ink-muted uppercase">
          <tr>
            <th scope="col" className="px-3 py-2">Time</th>
            <th scope="col" className="px-3 py-2">Actor</th>
            <th scope="col" className="px-3 py-2">Action</th>
            <th scope="col" className="px-3 py-2">Target</th>
            <th scope="col" className="px-3 py-2">Details</th>
          </tr>
        </thead>
        <tbody>
          {items.map((event) => (
            <tr key={event.id} className="border-b border-border align-top last:border-0">
              <td className="px-3 py-2 whitespace-nowrap">{formatDateTime(event.created_at, timeZone)}</td>
              <td className="px-3 py-2">
                {event.actor_name ?? (event.actor_type === 'patient' ? 'Patient' : event.actor_type === 'system' ? 'System' : 'Staff')}
                {event.actor_name && <span className="block text-xs text-ink-muted capitalize">{event.actor_type}</span>}
              </td>
              <td className="px-3 py-2 font-mono text-xs">{event.action}</td>
              <td className="px-3 py-2 text-xs">
                {event.target_type ?? '—'}
                {event.target_id && <span className="block font-mono text-ink-muted">{event.target_id.slice(0, 8)}…</span>}
              </td>
              <td className="px-3 py-2 text-xs">
                {event.details && Object.keys(event.details).length > 0 ? (
                  <code className="block max-w-md break-all whitespace-pre-wrap">{JSON.stringify(event.details)}</code>
                ) : (
                  '—'
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableScroll>
  )
}
