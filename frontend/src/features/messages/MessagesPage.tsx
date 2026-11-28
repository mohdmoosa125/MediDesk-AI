/** Care-team messages inbox: visits with messages in the last 7 days, newest first. */
import { useState } from 'react'
import { Link } from 'react-router'
import { Button, Card, EmptyState, LoadingState, PageHeader } from '../../components/ui'
import { StatusBadge } from '../../components/StatusBadge'
import { formatDateTime, formatTime } from '../../lib/format'
import { LoadError, StaleNotice } from '../dashboard/shared/ErrorView'
import { todayIn, useResource, useTimeZone } from '../dashboard/shared/resource'
import { CareTeamChat } from './CareTeamChat'
import { messagesApi } from './api'
import type { ThreadSummary } from './api'

export function MessagesPage() {
  const timeZone = useTimeZone()
  const threads = useResource((signal) => messagesApi.threads(signal), 'message-threads', {
    refreshMs: 15_000,
  })
  const [selectedId, setSelectedId] = useState<string | null>(null)

  const items = threads.state.status === 'ready' ? threads.state.data.items : []
  const selected = items.find((thread) => thread.encounter_id === selectedId) ?? null

  return (
    <div className="space-y-6">
      <PageHeader
        title="Messages"
        description="Care-team conversations about visits from the last 7 days. Patients never see these messages."
      />
      {threads.state.status === 'loading' && <LoadingState label="Loading conversations…" />}
      {threads.state.status === 'error' && (
        <LoadError error={threads.state.error} onRetry={threads.retry} action="read care-team messages" />
      )}
      {threads.state.status === 'ready' && (
        <>
          <StaleNotice
            error={threads.state.refreshError}
            updatedAt={threads.state.updatedAt}
            timeZone={timeZone}
          />
          {items.length === 0 ? (
            <EmptyState title="No conversations yet">
              Messages about a visit appear here. Open a visit from the OPD queue and use the Care
              team panel to start one.
            </EmptyState>
          ) : (
            <div className="grid gap-6 lg:grid-cols-[2fr_3fr]">
              <section
                aria-label="Conversations"
                className={selected ? 'hidden min-w-0 lg:block' : 'min-w-0'}
              >
                <ThreadList
                  threads={items}
                  selectedId={selectedId}
                  timeZone={timeZone}
                  onSelect={setSelectedId}
                />
              </section>
              <section
                aria-label="Selected conversation"
                className={selected ? 'min-w-0' : 'hidden min-w-0 lg:block'}
              >
                {selected ? (
                  <Card
                    title={
                      <>
                        Token {selected.token_number} · {selected.patient_name}
                        <span className="block text-sm font-normal text-ink-muted">
                          {selected.department_code}
                        </span>
                      </>
                    }
                    actions={
                      <div className="flex flex-wrap gap-2">
                        <Button
                          variant="secondary"
                          className="lg:hidden"
                          onClick={() => setSelectedId(null)}
                        >
                          Back to conversations
                        </Button>
                        <Link
                          to={`/encounters/${selected.encounter_id}`}
                          className="rounded-md border border-border bg-surface-raised px-3.5 py-2 text-sm font-medium hover:bg-surface"
                        >
                          Open visit
                        </Link>
                      </div>
                    }
                  >
                    <CareTeamChat
                      key={selected.encounter_id}
                      encounterId={selected.encounter_id}
                      onRead={() => void threads.refresh()}
                    />
                  </Card>
                ) : (
                  <EmptyState title="Choose a conversation">
                    Select a visit on the left to read and send messages.
                  </EmptyState>
                )}
              </section>
            </div>
          )}
        </>
      )}
    </div>
  )
}

function ThreadList({
  threads,
  selectedId,
  timeZone,
  onSelect,
}: {
  threads: ThreadSummary[]
  selectedId: string | null
  timeZone: string
  onSelect: (encounterId: string) => void
}) {
  const today = todayIn(timeZone)
  return (
    <ul className="divide-y divide-border overflow-hidden rounded-card border border-border bg-surface-raised shadow-card">
      {threads.map((thread) => {
        const last = thread.last_message
        const active = thread.encounter_id === selectedId
        const when = last
          ? todayIn(timeZone, new Date(last.created_at)) === today
            ? formatTime(last.created_at, timeZone)
            : formatDateTime(last.created_at, timeZone)
          : null
        return (
          <li key={thread.encounter_id}>
            <button
              type="button"
              onClick={() => onSelect(thread.encounter_id)}
              aria-current={active ? 'true' : undefined}
              aria-label={`Conversation for token ${thread.token_number}, ${thread.patient_name}${
                thread.unread > 0 ? `, ${thread.unread} unread` : ''
              }`}
              className={`block w-full border-l-4 px-4 py-3 text-left hover:bg-surface ${
                active ? 'border-brand-600 bg-brand-50' : 'border-transparent'
              }`}
            >
              <span className="flex items-center justify-between gap-2">
                <span className="text-sm font-semibold">
                  {thread.token_number} · {thread.patient_name}
                </span>
                {when && <span className="shrink-0 text-xs text-ink-muted">{when}</span>}
              </span>
              <span className="mt-0.5 flex items-center justify-between gap-2 text-xs text-ink-muted">
                <span>{thread.department_code}</span>
                {thread.unread > 0 && (
                  <span className="rounded-full bg-brand-600 px-1.5 font-semibold text-white">
                    {thread.unread}
                    <span className="sr-only"> unread</span>
                  </span>
                )}
              </span>
              {last && (
                <span className="mt-1 flex items-center gap-2 text-sm text-ink-muted">
                  {last.urgent && (
                    <StatusBadge tone="danger">
                      <span aria-hidden="true">!</span>Urgent
                    </StatusBadge>
                  )}
                  <span className="truncate">
                    {last.kind === 'system' ? 'System' : (last.author_name ?? 'Unknown')}:{' '}
                    {last.preview}
                  </span>
                </span>
              )}
            </button>
          </li>
        )
      })}
    </ul>
  )
}
