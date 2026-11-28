/** Encounter (visit) API wrappers and types. */
import { api, ApiError, API_PREFIX, UNAUTHORIZED_EVENT } from '../../lib/api'
import type { Page } from '../../lib/api'
import { queryString } from '../dashboard/shared/resource'

export type EncounterStatus =
  | 'waiting_for_intake'
  | 'intake_in_progress'
  | 'needs_staff_assistance'
  | 'manual_intake'
  | 'intake_submitted'
  | 'awaiting_review'
  | 'review_in_progress'
  | 'reviewed'
  | 'cancelled'

export const ENCOUNTER_STATUSES: EncounterStatus[] = [
  'waiting_for_intake',
  'intake_in_progress',
  'needs_staff_assistance',
  'manual_intake',
  'intake_submitted',
  'awaiting_review',
  'review_in_progress',
  'reviewed',
  'cancelled',
]

/** Still in the OPD = everything except reviewed and cancelled (comma-separated filter). */
export const ACTIVE_STATUSES = ENCOUNTER_STATUSES.filter(
  (s) => s !== 'reviewed' && s !== 'cancelled',
).join(',')

export type ReportStatus = 'draft' | 'approved' | 'rejected' | 'needs_rereview' | 'archived'

export type IntakeChannel = 'kiosk' | 'patient_phone' | 'staff_assisted'

export interface PersonRef {
  id: string
  full_name: string
}

export interface QueueItem {
  id: string
  token_number: string
  visit_date: string
  status: EncounterStatus
  patient: {
    id: string
    full_name: string
    birth_year: number
    patient_number: string
    uhid: string | null
  }
  department: { id: string; name: string }
  assigned_clinician: PersonRef | null
  open_alert_count: number
  report_status: ReportStatus | null
  intake: { channel: IntakeChannel; status: string; help_requested_at: string | null } | null
  updated_at: string
}

export interface IntakeSessionInfo {
  session_id: string
  code: string | null
  link_path: string | null
  channel: IntakeChannel
  status: string
  respondent: string | null
  expires_at: string | null
  started_at: string | null
  submitted_at: string | null
  help_requested_at: string | null
}

export interface StatusHistoryItem {
  from_status: EncounterStatus | null
  to_status: EncounterStatus
  actor_type: 'staff' | 'patient' | 'system'
  actor_name: string | null
  reason: string | null
  created_at: string
}

export interface OpenAlertRef {
  id: string
  kind: 'rule' | 'manual'
  status: string
  created_at: string
  rule_name: string | null
  reason: string | null
}

export interface EncounterDetail {
  id: string
  status: EncounterStatus
  row_version: number
  visit_date: string
  token_number: string
  patient: {
    id: string
    full_name: string
    birth_year: number
    sex: string
    patient_number: string
    uhid: string | null
    preferred_language: string
  }
  department: { id: string; name: string }
  assigned_clinician: PersonRef | null
  questionnaire_version_id: string | null
  intake: IntakeSessionInfo | null
  status_history: StatusHistoryItem[]
  open_alerts: OpenAlertRef[]
  consent: { decision: 'accepted' | 'declined'; language: string; created_at: string } | null
  report: { id: string; status: ReportStatus } | null
  /** Last printed kiosk patient sheet; null when none was printed. */
  sheet?: { printed_at: string | null; is_reprint: boolean } | null
}

export interface QueueFilters {
  visit_date?: string
  department_id?: string
  status?: string
  assigned_clinician_id?: string
  page?: number
}

export const encountersApi = {
  queue: (filters: QueueFilters, signal?: AbortSignal) =>
    api.get<Page<QueueItem>>(`/encounters${queryString({ ...filters, page_size: 100 })}`, {
      signal,
    }),
  get: (id: string, signal?: AbortSignal) =>
    api.get<EncounterDetail>(`/encounters/${id}`, { signal }),
  create: (body: {
    patient_id: string
    department_id: string
    assigned_clinician_id?: string
    token_number?: string
  }) => api.post<EncounterDetail>('/encounters', body),
  changeStatus: (id: string, body: { to_status: EncounterStatus; reason?: string; row_version: number }) =>
    api.post<EncounterDetail>(`/encounters/${id}/status`, body),
  newCode: (id: string) => api.post<EncounterDetail>(`/encounters/${id}/intake-code`),
  raiseAlert: (id: string, reason: string) =>
    api.post<unknown>(`/encounters/${id}/alerts`, { reason }),
}

/** Reprint of the patient sheet that was printed last (same version, marked "Reprint"). */
export async function reprintSheetPdf(encounterId: string): Promise<Blob> {
  const response = await fetch(`${API_PREFIX}/encounters/${encounterId}/sheet/reprint`, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'X-Requested-With': 'medidesk' },
  })
  if (!response.ok) {
    let body: { error?: { code?: string; message?: string; request_id?: string } } | undefined
    try {
      body = (await response.json()) as typeof body
    } catch {
      body = undefined
    }
    // A signed-out staff session goes through the normal sign-in handling.
    if (response.status === 401) window.dispatchEvent(new Event(UNAUTHORIZED_EVENT))
    throw new ApiError(
      response.status,
      body?.error?.code ?? 'error',
      body?.error?.message ?? 'The request failed. Please try again.',
      body?.error?.request_id,
    )
  }
  return response.blob()
}

/** PDF of an APPROVED report only. Callers must check report status first. */
export function reportPdfUrl(reportId: string, download = false): string {
  return `/api/v1/reports/${reportId}/pdf${download ? '?download=1' : ''}`
}
