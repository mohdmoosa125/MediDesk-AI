import { API_PREFIX, api } from '../../lib/api'
import type { Page } from '../../lib/api'
import { queryString } from '../dashboard/shared/resource'

export interface AuditEvent {
  id: string
  created_at: string
  actor_type: 'staff' | 'patient' | 'system'
  actor_user_id: string | null
  actor_name: string | null
  action: string
  target_type: string | null
  target_id: string | null
  details: Record<string, unknown> | null
}

export interface AuditFilters {
  date_from: string
  date_to: string
  actor_user_id: string
  action: string
  target_type: string
}

export const EMPTY_AUDIT_FILTERS: AuditFilters = {
  date_from: '',
  date_to: '',
  actor_user_id: '',
  action: '',
  target_type: '',
}

export const auditApi = {
  list: (filters: AuditFilters, page: number, signal?: AbortSignal) =>
    api.get<Page<AuditEvent>>(`/audit-events${queryString({ ...filters, page, page_size: 50 })}`, {
      signal,
    }),
  exportUrl: (filters: AuditFilters) => `${API_PREFIX}/audit-events/export${queryString({ ...filters })}`,
}
