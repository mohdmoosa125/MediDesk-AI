/**
 * Care-team messages API (docs/design/v2-features.md section 3). Staff only.
 * Message bodies are clinical working notes: never put them in URLs, logs or browser storage.
 */
import { api } from '../../lib/api'
import type { Role } from '../auth/auth'
import type { EncounterStatus } from '../encounters/api'
import { queryString } from '../dashboard/shared/resource'

/** Maximum message length (characters, after trimming) accepted by the server. */
export const MESSAGE_MAX_LENGTH = 2000

export type MessageKind = 'message' | 'system'

export interface MessageAuthor {
  id: string
  full_name: string
  roles: Role[]
}

export interface Message {
  id: string
  encounter_id: string
  kind: MessageKind
  body: string
  urgent: boolean
  /** null for system messages. */
  author: MessageAuthor | null
  created_at: string
}

export interface MessageList {
  /** Oldest first, at most 200. */
  items: Message[]
  last_read_at: string | null
}

export interface ThreadSummary {
  encounter_id: string
  token_number: string
  patient_name: string
  department_code: string
  status: EncounterStatus
  visit_date: string
  unread: number
  last_message: {
    preview: string
    author_name: string | null
    kind: MessageKind
    urgent: boolean
    created_at: string
  } | null
}

export const messagesApi = {
  /** Messages of one visit; with `after` only those created after that time. */
  list: (encounterId: string, after?: string | null, signal?: AbortSignal) =>
    api.get<MessageList>(`/encounters/${encounterId}/messages${queryString({ after })}`, {
      signal,
    }),
  post: (encounterId: string, body: { body: string; urgent: boolean }) =>
    api.post<Message>(`/encounters/${encounterId}/messages`, body),
  markRead: (encounterId: string) =>
    // Sent automatically when new messages are on screen: not user activity.
    api.post<{ last_read_at: string }>(`/encounters/${encounterId}/messages/read`, undefined, {
      background: true,
    }),
  threads: (signal?: AbortSignal) =>
    api.get<{ items: ThreadSummary[] }>('/messages/threads', { signal }),
  unread: (signal?: AbortSignal) => api.get<{ total: number }>('/messages/unread', { signal }),
}

/** Merge newly fetched messages into the list: no duplicates, oldest first. */
export function mergeMessages(current: Message[], incoming: Message[]): Message[] {
  if (incoming.length === 0) return current
  const seen = new Set(current.map((m) => m.id))
  const added = incoming.filter((m) => !seen.has(m.id))
  if (added.length === 0) return current
  return [...current, ...added].sort(
    (a, b) => new Date(a.created_at).getTime() - new Date(b.created_at).getTime(),
  )
}

/** Messages by other people (or the system) newer than the read mark. */
export function hasUnreadFromOthers(
  messages: Message[],
  lastReadAt: string | null,
  myUserId: string | undefined,
): boolean {
  const mark = lastReadAt ? new Date(lastReadAt).getTime() : -Infinity
  return messages.some(
    (m) => m.author?.id !== myUserId && new Date(m.created_at).getTime() > mark,
  )
}
