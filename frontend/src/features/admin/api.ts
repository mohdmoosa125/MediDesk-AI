/** Admin API wrappers and types (users, facility, departments, questionnaires, safety rules, test catalogue). */
import { api } from '../../lib/api'
import type { Page } from '../../lib/api'
import type { Permission, Role } from '../auth/auth'
import { queryString } from '../dashboard/shared/resource'

export type I18nText = Record<string, string>

// ---- Users -------------------------------------------------------------------------------

export interface UserOut {
  id: string
  username: string
  full_name: string
  roles: Role[]
  permissions: Permission[]
  department_ids: string[]
  is_active: boolean
  must_change_password: boolean
  created_at: string
  /** Two-step sign-in (TOTP) set up. Optional until every server sends it. */
  mfa_enabled?: boolean
}

export interface UserCreate {
  username: string
  full_name: string
  roles: Role[]
  permissions: Permission[]
  department_ids: string[]
  temporary_password: string
}

export type UserUpdate = Partial<
  Pick<UserOut, 'full_name' | 'roles' | 'permissions' | 'department_ids' | 'is_active'>
>

export interface Clinician {
  id: string
  full_name: string
  department_ids: string[]
}

export const usersApi = {
  list: (page = 1, signal?: AbortSignal) =>
    api.get<Page<UserOut>>(`/users${queryString({ page, page_size: 100 })}`, { signal }),
  create: (body: UserCreate) => api.post<UserOut>('/users', body),
  update: (id: string, body: UserUpdate) => api.patch<UserOut>(`/users/${id}`, body),
  resetPassword: (id: string, temporaryPassword: string) =>
    api.post<UserOut>(`/users/${id}/reset-password`, { temporary_password: temporaryPassword }),
  /** Clear someone else's two-step sign-in and sign them out everywhere (not for yourself). */
  resetMfa: (id: string) => api.post<unknown>(`/users/${id}/mfa/reset`),
  /** End a sign-in lockout (too many wrong passwords or codes). */
  unlock: (id: string) => api.post<unknown>(`/users/${id}/unlock`),
  clinicians: (signal?: AbortSignal) =>
    api.get<{ items: Clinician[] }>('/users/clinicians', { signal }),
}

// ---- Facility & departments ----------------------------------------------------------------

export interface Facility {
  id: string
  name: string
  timezone: string
  supported_languages: string[]
  address: string | null
  contact_line: string | null
  report_footer: string | null
  kiosk_timeout_seconds: number
  ai_enabled: boolean
  ai_dpa_reference: string | null
  ai_dpa_recorded_at: string | null
  demo_mode: boolean
  ai_provider: string
  /** Address patient phones open from the QR code; null = same as the staff browser. */
  public_base_url?: string | null
  /** Voice answers (speech-to-text) offered to patients and staff. */
  voice_enabled?: boolean
  /** Keep recordings after transcription (needs VOICE_AUDIO_DIR and patient voice consent). */
  voice_retain_audio?: boolean
  /** Speech-to-text provider (server setting): mock, disabled, openai_compatible. */
  stt_provider?: string
  /** False when the server has no folder for kept recordings; retention is then impossible. */
  voice_audio_dir_configured?: boolean
  /** Two-step sign-in required for Facility Admins and Clinician Approvers. */
  mfa_required?: boolean
  /** Kiosk AI interview: AI follow-up questions after the main complaint (kiosk only). */
  kiosk_interview_enabled?: boolean
  /** Whether the interviewer can run now; when not, the kiosk uses the fixed questions only. */
  kiosk_interview_status?: {
    enabled: boolean
    can_run: boolean
    reason_code: string | null
    message: string | null
  }
}

export type FacilityUpdate = Partial<
  Pick<
    Facility,
    | 'name'
    | 'address'
    | 'contact_line'
    | 'report_footer'
    | 'kiosk_timeout_seconds'
    | 'supported_languages'
    | 'timezone'
    | 'voice_enabled'
    | 'voice_retain_audio'
    | 'mfa_required'
    | 'kiosk_interview_enabled'
  >
>

// ---- AI quality suite (FR-33) ---------------------------------------------------------------

export interface AIQualityRun {
  id: string
  provider: string
  model: string | null
  prompt_version?: string | null
  cases_total: number
  cases_passed: number
  passed: boolean
  started_at: string
  finished_at: string
}

export const aiQualityApi = {
  /** Accepts `{items: [...]}` (contract list style) or a bare array; newest first. */
  runs: async (signal?: AbortSignal): Promise<AIQualityRun[]> => {
    const result = await api.get<{ items: AIQualityRun[] } | AIQualityRun[]>('/ai-quality/runs', {
      signal,
    })
    return Array.isArray(result) ? result : (result.items ?? [])
  },
  run: () => api.post<AIQualityRun>('/ai-quality/runs'),
}

export interface Department {
  id: string
  name: string
  code: string
  is_active: boolean
  questionnaire_id: string | null
  published_version_id: string | null
}

export const facilityApi = {
  get: (signal?: AbortSignal) => api.get<Facility>('/facility', { signal }),
  update: (body: FacilityUpdate) => api.patch<Facility>('/facility', body),
  setAi: (enabled: boolean, dpaReference?: string) =>
    api.post<Facility>('/facility/ai', {
      enabled,
      ...(dpaReference !== undefined ? { dpa_reference: dpaReference } : {}),
    }),
  departments: (signal?: AbortSignal) =>
    api.get<{ items: Department[] }>('/departments', { signal }),
  createDepartment: (body: { name: string; code: string }) =>
    api.post<Department>('/departments', body),
  updateDepartment: (
    id: string,
    body: Partial<{ name: string; is_active: boolean; questionnaire_id: string | null }>,
  ) => api.patch<Department>(`/departments/${id}`, body),
}

/** Languages a Facility may offer (en and hi are always required). */
export const LANGUAGE_NAMES: Record<string, string> = {
  en: 'English',
  hi: 'हिन्दी (Hindi)',
  mr: 'मराठी (Marathi)',
  bn: 'বাংলা (Bengali)',
  ta: 'தமிழ் (Tamil)',
  te: 'తెలుగు (Telugu)',
  gu: 'ગુજરાતી (Gujarati)',
  kn: 'ಕನ್ನಡ (Kannada)',
  ml: 'മലയാളം (Malayalam)',
  pa: 'ਪੰਜਾਬੀ (Punjabi)',
  or: 'ଓଡ଼ିଆ (Odia)',
}

// ---- Questionnaires --------------------------------------------------------------------------

export type QuestionnaireStatus = 'draft' | 'approved' | 'published' | 'retired'

export interface QuestionnaireVersionSummary {
  id: string
  version_no: number
  status: QuestionnaireStatus
  is_sample: boolean
  approved_by_name: string | null
  approved_at: string | null
  published_at: string | null
  question_count: number
}

export interface QuestionnaireSummary {
  id: string
  name: string
  versions: QuestionnaireVersionSummary[]
}

export interface QuestionOption {
  value: string
  label: I18nText
}

export interface Question {
  id: string
  type: string
  text: I18nText
  help?: I18nText | null
  options?: QuestionOption[]
  units?: string[]
  unit?: string
  required?: boolean
  critical?: boolean
  field?: string | null
  show_if?: { question_id: string; op: string; value?: unknown } | null
  screening?: boolean
}

export interface QuestionnaireDefinition {
  title?: I18nText
  questions: Question[]
}

export interface QuestionnaireVersion extends QuestionnaireVersionSummary {
  questionnaire_id?: string
  definition: QuestionnaireDefinition
}

export const questionnairesApi = {
  list: (signal?: AbortSignal) =>
    api.get<{ items: QuestionnaireSummary[] }>('/questionnaires', { signal }),
  version: (id: string, signal?: AbortSignal) =>
    api.get<QuestionnaireVersion>(`/questionnaire-versions/${id}`, { signal }),
  create: (name: string) => api.post<QuestionnaireSummary>('/questionnaires', { name }),
  createVersion: (questionnaireId: string, definition: unknown) =>
    api.post<QuestionnaireVersion>(`/questionnaires/${questionnaireId}/versions`, { definition }),
  approve: (versionId: string) =>
    api.post<QuestionnaireVersion>(`/questionnaire-versions/${versionId}/approve`),
  publish: (versionId: string) =>
    api.post<QuestionnaireVersion>(`/questionnaire-versions/${versionId}/publish`),
}

// ---- Safety rules ----------------------------------------------------------------------------

export type RuleStatus = 'placeholder' | 'approved' | 'retired'
export type RuleOp = 'includes' | 'equals' | 'is_yes' | 'mentions_any'

export interface RuleCondition {
  question_id: string
  op: RuleOp
  value?: unknown
}

export interface SafetyRule {
  id: string
  rule_key: string
  name: string
  status: RuleStatus
  version_no: number
  condition: RuleCondition
  patient_instruction: I18nText
  staff_instruction: I18nText
  approved_by_name: string | null
  approved_at: string | null
  is_placeholder: boolean
}

export interface SafetyRuleCreate {
  rule_key?: string
  name: string
  condition: RuleCondition
  patient_instruction: I18nText
  staff_instruction: I18nText
}

export const safetyRulesApi = {
  list: (signal?: AbortSignal) => api.get<{ items: SafetyRule[] }>('/safety-rules', { signal }),
  create: (body: SafetyRuleCreate) => api.post<SafetyRule>('/safety-rules', body),
  approve: (id: string) => api.post<SafetyRule>(`/safety-rules/${id}/approve`),
  retire: (id: string) => api.post<SafetyRule>(`/safety-rules/${id}/retire`),
}

// ---- Test catalogue (tests the AI may suggest; only approved entries are offered) ---------

export type CatalogueStatus = 'placeholder' | 'approved' | 'retired'

export interface TestCatalogueEntry {
  id: string
  code: string
  name_en: string
  name_hi: string | null
  status: CatalogueStatus
  is_placeholder: boolean
  is_sample: boolean
  /** "Sample — not clinically validated" / "Placeholder — not clinically validated" / null. */
  label: string | null
  created_by_id: string | null
  created_by_name: string | null
  approved_by_name: string | null
  approved_at: string | null
  retired_at: string | null
  created_at: string
}

export interface TestCatalogueCreate {
  code: string
  name_en: string
  name_hi?: string
}

export const testCatalogueApi = {
  list: (signal?: AbortSignal) =>
    api.get<{ items: TestCatalogueEntry[]; total: number }>('/test-catalogue', { signal }),
  create: (body: TestCatalogueCreate) => api.post<TestCatalogueEntry>('/test-catalogue', body),
  approve: (id: string) => api.post<TestCatalogueEntry>(`/test-catalogue/${id}/approve`),
  retire: (id: string) => api.post<TestCatalogueEntry>(`/test-catalogue/${id}/retire`),
}
