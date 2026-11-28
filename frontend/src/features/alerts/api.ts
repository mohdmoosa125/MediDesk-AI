/** Safety alert API wrappers and types. */
import { api } from '../../lib/api'
import type { Page } from '../../lib/api'
import { queryString } from '../dashboard/shared/resource'

export type AlertStatus = 'open' | 'acknowledged' | 'attended' | 'resolved'
export type AlertFilter = 'active' | 'open' | 'resolved' | 'all'

export interface AlertItem {
  id: string
  kind: 'rule' | 'manual'
  status: AlertStatus
  encounter_id: string
  token_number: string
  patient_name: string
  department_name: string
  location: string
  rule: { id: string; name: string; is_placeholder: boolean } | null
  trigger: {
    question_id: string
    question_text: string | null
    answer_display: string
    /** 'followup': a free-text rule matched a kiosk AI follow-up answer (story 8). */
    source?: 'followup'
    /** Language of the follow-up question and answer ('en' / 'hi'). */
    language?: string | null
    /** The answer that raised the alert was changed or voided later. */
    superseded?: boolean
    /** When superseded: a current answer that still matches the rule (null: none). */
    current_match?: {
      source: 'answer' | 'followup'
      question_text: string | null
      answer_display: string
      language: string | null
    } | null
  } | null
  staff_instruction: Record<string, string> | null
  reason: string | null
  escalation_level: number
  created_at: string
  raised_by_name: string | null
  acknowledged_by_name: string | null
  acknowledged_at: string | null
  attended_by_name: string | null
  attended_at: string | null
  resolved_by_name: string | null
  resolved_at: string | null
  action_note: string | null
}

export interface AlertSummary {
  open: number
  active: number
  responders_online: number
}

export const alertsApi = {
  list: (
    filters: { status: AlertFilter; department_id?: string; page?: number },
    signal?: AbortSignal,
  ) => api.get<Page<AlertItem>>(`/alerts${queryString({ ...filters, page_size: 100 })}`, { signal }),
  summary: (signal?: AbortSignal) => api.get<AlertSummary>('/alerts/summary', { signal }),
  acknowledge: (id: string) => api.post<AlertItem>(`/alerts/${id}/acknowledge`),
  attend: (id: string) => api.post<AlertItem>(`/alerts/${id}/attend`),
  resolve: (id: string, actionNote: string) =>
    api.post<AlertItem>(`/alerts/${id}/resolve`, { action_note: actionNote }),
}

/** Short beep for new alerts (Web Audio). Silently does nothing where audio is unavailable. */
export function beep(): void {
  try {
    const AudioCtx =
      window.AudioContext ??
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
    if (!AudioCtx) return
    const context = new AudioCtx()
    const oscillator = context.createOscillator()
    const gain = context.createGain()
    oscillator.type = 'sine'
    oscillator.frequency.value = 880
    gain.gain.value = 0.2
    oscillator.connect(gain)
    gain.connect(context.destination)
    oscillator.start()
    oscillator.stop(context.currentTime + 0.4)
    oscillator.onended = () => void context.close()
  } catch {
    // Audio is optional; the on-screen alert is the primary signal.
  }
}
