/** Detailed system status (GET /health/status; facility_admin and technical_admin only). */
import { api } from '../../lib/api'

export interface SystemStatus {
  checked_at: string
  database: 'ok' | 'unavailable'
  ai: {
    provider: string
    enabled_for_facility: boolean
    last_run: { outcome: string; at: string } | null
    last_failure_at: string | null
    worker: {
      enabled: boolean
      last_seen_at: string | null
      healthy: boolean
      queued: number
      failed_24h: number
    }
  }
  stt: { provider: string; voice_enabled: boolean; last_failure_at: string | null }
  alerts: {
    responders_online: number
    open: number
    unacknowledged_over_5min: number
    delivery: 'ok' | 'degraded'
  }
  kiosk_interview?: {
    enabled: boolean
    can_run: boolean
    reason_code: string | null
    message: string | null
    check: 'ok' | 'attention'
  }
  overall: 'ok' | 'degraded'
}

export const STATUS_REFRESH_MS = 30_000

/** Shown on staff screens whenever something is degraded. */
export const MANUAL_PROCEDURE_TEXT =
  "If MediDesk is unavailable, follow the hospital's standard OPD escalation."

export const statusApi = {
  detailed: (signal?: AbortSignal) => api.get<SystemStatus>('/health/status', { signal }),
}
