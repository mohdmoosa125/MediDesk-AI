/** Patient API wrappers and types. Search terms go in POST bodies, never in URLs. */
import { api } from '../../lib/api'
import type { Page } from '../../lib/api'
import type { EncounterStatus, ReportStatus } from '../encounters/api'

export type Sex = 'female' | 'male' | 'other' | 'undisclosed'

export const SEX_LABELS: Record<Sex, string> = {
  female: 'Female',
  male: 'Male',
  other: 'Other',
  undisclosed: 'Prefer not to say',
}

export interface PatientSearchResult {
  id: string
  patient_number: string
  full_name: string
  birth_year: number
  sex: Sex
  uhid: string | null
  mobile_last4: string | null
  last_visit_date: string | null
}

export interface PatientSearchRequest {
  query?: string
  uhid?: string
  patient_number?: string
  mobile?: string
  page?: number
  page_size?: number
}

export interface PatientEncounter {
  id: string
  visit_date: string
  department_name: string
  token_number: string
  status: EncounterStatus
  report_status: ReportStatus | null
  report_id: string | null
}

export interface PatientOut {
  id: string
  patient_number: string
  full_name: string
  birth_year: number
  sex: Sex
  preferred_language: string
  uhid: string | null
  mobile: string | null
  created_at: string
  updated_at: string
  encounters: PatientEncounter[]
}

export interface PatientInput {
  full_name: string
  birth_year: number
  sex: Sex
  preferred_language: string
  uhid?: string | null
  mobile?: string | null
}

/** Candidate returned with 409 possible_duplicate. */
export interface DuplicateCandidate {
  id: string
  patient_number: string
  full_name?: string
  birth_year?: number
  uhid?: string | null
}

export const patientsApi = {
  search: (body: PatientSearchRequest, signal?: AbortSignal) =>
    api.post<Page<PatientSearchResult>>('/patients/search', body, { signal }),
  create: (body: PatientInput & { confirm_not_duplicate?: boolean }) =>
    api.post<PatientOut>('/patients', body),
  get: (id: string, signal?: AbortSignal) => api.get<PatientOut>(`/patients/${id}`, { signal }),
  update: (id: string, body: Partial<PatientInput>) =>
    api.patch<PatientOut>(`/patients/${id}`, body),
}
