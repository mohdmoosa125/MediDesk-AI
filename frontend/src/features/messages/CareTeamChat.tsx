/**
 * Care-team chat for one visit (staff only). Messages are immutable: a correction is a new
 * message. Urgent messages are a hint for colleagues, never a Safety Alert.
 */
import { useCallback, useEffect, useId, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent, RefObject } from 'react'
import { Button, EmptyState, LoadingState, inputClass } from '../../components/ui'
import { StatusBadge } from '../../components/StatusBadge'
import { ApiError, inBackground } from '../../lib/api'
import { formatDateTime, formatTime } from '../../lib/format'
import { ROLE_LABELS, useAuth } from '../auth/auth'
import { ActionError, LoadError } from '../dashboard/shared/ErrorView'
import { todayIn, useAction, useTimeZone } from '../dashboard/shared/resource'
import { MESSAGE_MAX_LENGTH, hasUnreadFromOthers, mergeMessages, messagesApi } from './api'
import type { Message } from './api'

/** How often the thread asks the server for new messages. */
export const CHAT_POLL_MS = 10_000

type ChatState =
  | { status: 'loading' }
  | { status: 'error'; error: unknown }
  | { status: 'ready'; messages: Message[]; lastReadAt: string | null; pollError: unknown }

function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

function later(a: string | null, b: string | null): string | null {
  if (!a) return b
  if (!b) return a
  return new Date(b).getTime() > new Date(a).getTime() ? b : a
}

/** True while the element is on screen (always true where IntersectionObserver is missing). */
function useInView(ref: RefObject<HTMLElement | null>): boolean {
  const [inView, setInView] = useState(true)
  useEffect(() => {
    const element = ref.current
    if (!element || typeof IntersectionObserver === 'undefined') return
    const observer = new IntersectionObserver((entries) => {
      const entry = entries[entries.length - 1]
      if (entry) setInView(entry.isIntersecting)
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [ref])
  return inView
}

export function CareTeamChat({
  encounterId,
  compact = false,
  onRead,
}: {
  encounterId: string
  compact?: boolean
  /** Called after the thread was marked read (e.g. to refresh unread counts). */
  onRead?: () => void
}) {
  const { me } = useAuth()
  const timeZone = useTimeZone()
  const [attempt, setAttempt] = useState(0)
  const [state, setState] = useState<ChatState>({ status: 'loading' })
  const containerRef = useRef<HTMLDivElement>(null)
  const listRef = useRef<HTMLOListElement>(null)
  const stickToBottom = useRef(true)
  const onReadRef = useRef(onRead)
  const inView = useInView(containerRef)

  useEffect(() => {
    onReadRef.current = onRead
  })

  // Load, then poll for newer messages every 10 s (and when the tab becomes visible again).
  useEffect(() => {
    const controller = new AbortController()
    let latest: string | null = null
    let inFlight = false
    let timer: number | undefined

    const fetchNew = () => {
      if (inFlight) return
      inFlight = true
      messagesApi.list(encounterId, latest, controller.signal).then(
        (result) => {
          inFlight = false
          if (controller.signal.aborted) return
          for (const message of result.items) latest = later(latest, message.created_at)
          setState((previous) =>
            previous.status === 'ready'
              ? {
                  status: 'ready',
                  messages: mergeMessages(previous.messages, result.items),
                  lastReadAt: later(previous.lastReadAt, result.last_read_at),
                  pollError: null,
                }
              : {
                  status: 'ready',
                  messages: mergeMessages([], result.items),
                  lastReadAt: result.last_read_at,
                  pollError: null,
                },
          )
        },
        (error: unknown) => {
          inFlight = false
          if (controller.signal.aborted || isAbort(error)) return
          // No access or no such visit: polling again will not help.
          if (error instanceof ApiError && (error.status === 403 || error.status === 404)) {
            window.clearInterval(timer)
          }
          setState((previous) =>
            previous.status === 'ready'
              ? { ...previous, pollError: error }
              : { status: 'error', error },
          )
        },
      )
    }

    fetchNew()
    timer = window.setInterval(() => {
      if (document.visibilityState !== 'hidden') inBackground(fetchNew)
    }, CHAT_POLL_MS)
    const onVisibility = () => {
      if (document.visibilityState === 'visible') fetchNew()
    }
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      controller.abort()
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [encounterId, attempt])

  // Mark the thread read while it is visible and has messages from others the user has not seen.
  const unread =
    state.status === 'ready' && hasUnreadFromOthers(state.messages, state.lastReadAt, me?.id)
  const messageCount = state.status === 'ready' ? state.messages.length : 0
  const marking = useRef(false)
  useEffect(() => {
    if (!unread || !inView) return
    const mark = () => {
      if (marking.current || document.visibilityState === 'hidden') return
      marking.current = true
      messagesApi.markRead(encounterId).then(
        (result) => {
          marking.current = false
          setState((previous) =>
            previous.status === 'ready'
              ? { ...previous, lastReadAt: later(previous.lastReadAt, result.last_read_at) }
              : previous,
          )
          onReadRef.current?.()
        },
        () => {
          // Not critical: tried again when new messages arrive or the tab is shown again.
          marking.current = false
        },
      )
    }
    mark()
    document.addEventListener('visibilitychange', mark)
    return () => document.removeEventListener('visibilitychange', mark)
  }, [unread, inView, encounterId, messageCount])

  // Keep the newest message in view unless the user scrolled up to read older ones.
  useEffect(() => {
    const list = listRef.current
    if (list && stickToBottom.current) list.scrollTop = list.scrollHeight
  }, [messageCount])

  const onScroll = () => {
    const list = listRef.current
    if (!list) return
    stickToBottom.current = list.scrollHeight - list.scrollTop - list.clientHeight < 48
  }

  const appendSent = useCallback((message: Message) => {
    stickToBottom.current = true
    setState((previous) =>
      previous.status === 'ready'
        ? { ...previous, messages: mergeMessages(previous.messages, [message]) }
        : previous,
    )
  }, [])

  const today = todayIn(timeZone)
  const showTime = (iso: string) =>
    todayIn(timeZone, new Date(iso)) === today ? formatTime(iso, timeZone) : formatDateTime(iso, timeZone)

  return (
    <div ref={containerRef} className="space-y-3">
      <p className="text-xs text-ink-muted">
        For the care team only — patients never see these messages. Messages cannot be edited or
        deleted; send a new message to correct one.
      </p>

      {state.status === 'loading' && <LoadingState label="Loading messages…" />}
      {state.status === 'error' && (
        <LoadError
          error={state.error}
          onRetry={() => {
            setState({ status: 'loading' })
            setAttempt((n) => n + 1)
          }}
          action="read the care-team messages"
        />
      )}

      {state.status === 'ready' && (
        <>
          {state.pollError ? (
            <p role="status" className="rounded-md bg-warn-bg px-3 py-2 text-sm text-warn-fg">
              <span aria-hidden="true">⚠ </span>
              Could not check for new messages. Retrying automatically.
            </p>
          ) : null}
          {state.messages.length === 0 ? (
            <EmptyState title="No messages yet">
              Use messages to coordinate this visit with colleagues, for example “Patient is back
              from the lab”.
            </EmptyState>
          ) : (
            <ol
              ref={listRef}
              onScroll={onScroll}
              role="log"
              aria-label="Care team messages"
              aria-live="polite"
              tabIndex={0}
              className={`space-y-2 overflow-y-auto rounded-card border border-border bg-surface p-3 ${
                compact ? 'max-h-80' : 'max-h-[28rem] min-h-64'
              }`}
            >
              {state.messages.map((message) => (
                <MessageItem
                  key={message.id}
                  message={message}
                  own={!!me && message.author?.id === me.id}
                  time={showTime(message.created_at)}
                />
              ))}
            </ol>
          )}
          <Composer encounterId={encounterId} onSent={appendSent} />
        </>
      )}
    </div>
  )
}

function MessageItem({ message, own, time }: { message: Message; own: boolean; time: string }) {
  if (message.kind === 'system') {
    return (
      <li data-kind="system" className="flex justify-center">
        <div className="max-w-[90%] rounded-md border border-dashed border-border bg-surface-raised px-3 py-1.5 text-center text-xs text-ink-muted italic">
          <span className="font-semibold not-italic">System</span>
          <span aria-hidden="true"> · </span>
          <time dateTime={message.created_at}>{time}</time>
          <p className="mt-0.5 break-words whitespace-pre-wrap">{message.body}</p>
        </div>
      </li>
    )
  }
  const roles = message.author?.roles.map((role) => ROLE_LABELS[role] ?? role).join(', ')
  return (
    <li
      data-kind="message"
      data-own={own ? 'true' : 'false'}
      data-urgent={message.urgent ? 'true' : 'false'}
      className={`flex ${own ? 'justify-end' : 'justify-start'}`}
    >
      <div
        className={`max-w-[85%] rounded-card px-3 py-2 text-sm shadow-card ${
          own ? 'bg-brand-50' : 'bg-surface-raised'
        } ${message.urgent ? 'border-2 border-danger-fg' : 'border border-border'}`}
      >
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-ink-muted">
          <span className="font-semibold text-ink">
            {message.author?.full_name ?? 'Unknown'}
            {own && <span className="font-normal text-ink-muted"> (you)</span>}
          </span>
          {roles && <span>{roles}</span>}
          <time dateTime={message.created_at}>{time}</time>
          {message.urgent && (
            <StatusBadge tone="danger">
              <span aria-hidden="true">!</span>Urgent
            </StatusBadge>
          )}
        </p>
        <p className="mt-1 break-words whitespace-pre-wrap">{message.body}</p>
      </div>
    </li>
  )
}

function Composer({
  encounterId,
  onSent,
}: {
  encounterId: string
  onSent: (message: Message) => void
}) {
  const [draft, setDraft] = useState('')
  const [urgent, setUrgent] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const send = useAction()
  const id = useId()
  const counterId = `${id}-counter`
  const problemId = `${id}-problem`
  const urgentHintId = `${id}-urgent-hint`
  const length = draft.trim().length
  const tooLong = length > MESSAGE_MAX_LENGTH

  const submit = async (event?: FormEvent) => {
    event?.preventDefault()
    const body = draft.trim()
    if (!body) {
      setProblem('Write a message before sending.')
      return
    }
    if (body.length > MESSAGE_MAX_LENGTH) {
      setProblem(
        `Messages can be at most ${MESSAGE_MAX_LENGTH} characters. Remove ${
          body.length - MESSAGE_MAX_LENGTH
        } characters or split it into two messages.`,
      )
      return
    }
    setProblem(null)
    const result = await send.run(() => messagesApi.post(encounterId, { body, urgent }))
    if (result.ok) {
      setDraft('')
      setUrgent(false)
      onSent(result.value)
    }
  }

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    // Enter sends, Shift+Enter adds a line. Never send while an input method is composing text.
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      void submit()
    }
  }

  return (
    <form
      noValidate
      aria-label="New care team message"
      onSubmit={(event) => void submit(event)}
      className="space-y-2"
    >
      <label htmlFor={id} className="block text-sm font-medium">
        Message
      </label>
      <textarea
        id={id}
        rows={3}
        value={draft}
        onChange={(event) => {
          setDraft(event.target.value)
          if (problem) setProblem(null)
        }}
        onKeyDown={onKeyDown}
        aria-describedby={[counterId, problem ? problemId : null].filter(Boolean).join(' ')}
        aria-invalid={problem || tooLong ? true : undefined}
        placeholder="Write to the care team. Enter sends, Shift+Enter adds a new line."
        className={inputClass}
      />
      <div className="flex flex-wrap items-start justify-between gap-2 text-xs">
        <p id={counterId} className={tooLong ? 'font-medium text-danger-fg' : 'text-ink-muted'}>
          {length} / {MESSAGE_MAX_LENGTH} characters
        </p>
      </div>
      {problem && (
        <p id={problemId} className="text-xs font-medium text-danger-fg">
          {problem}
        </p>
      )}
      <div className="space-y-1">
        <label className="flex min-h-6 items-center gap-2 text-sm font-medium">
          <input
            type="checkbox"
            checked={urgent}
            onChange={(event) => setUrgent(event.target.checked)}
            aria-describedby={urgentHintId}
          />
          Mark urgent
        </label>
        <p id={urgentHintId} className="text-xs text-ink-muted">
          Urgent messages are not Safety Alerts — use Raise alert for patient safety.
        </p>
      </div>
      <ActionError error={send.error} action="send care-team messages" />
      <Button type="submit" loading={send.pending}>
        Send
      </Button>
    </form>
  )
}
