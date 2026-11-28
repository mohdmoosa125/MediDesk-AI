/** Visit and report badges: written-out text plus a shape icon, never colour alone. */
import { StatusBadge } from '../../components/StatusBadge'
import type { Tone } from '../../components/StatusBadge'
import { ENCOUNTER_STATUS_LABELS, REPORT_STATUS_LABELS } from '../../lib/format'

const ENCOUNTER_STYLE: Record<string, { tone: Tone; icon: string }> = {
  waiting_for_intake: { tone: 'neutral', icon: '○' },
  intake_in_progress: { tone: 'info', icon: '◐' },
  needs_staff_assistance: { tone: 'warn', icon: '⚑' },
  manual_intake: { tone: 'neutral', icon: '✎' },
  intake_submitted: { tone: 'info', icon: '▲' },
  awaiting_review: { tone: 'info', icon: '◷' },
  review_in_progress: { tone: 'info', icon: '◑' },
  reviewed: { tone: 'ok', icon: '✓' },
  cancelled: { tone: 'neutral', icon: '✕' },
}

const REPORT_STYLE: Record<string, { tone: Tone; icon: string }> = {
  draft: { tone: 'warn', icon: '◷' },
  approved: { tone: 'ok', icon: '✓' },
  rejected: { tone: 'danger', icon: '✕' },
  needs_rereview: { tone: 'warn', icon: '↻' },
  archived: { tone: 'neutral', icon: '▪' },
}

export function EncounterStatusBadge({ status }: { status: string }) {
  const style = ENCOUNTER_STYLE[status] ?? { tone: 'neutral' as Tone, icon: '•' }
  return (
    <StatusBadge tone={style.tone}>
      <span aria-hidden="true">{style.icon}</span>
      {ENCOUNTER_STATUS_LABELS[status] ?? status}
    </StatusBadge>
  )
}

/** Report badge. A report that is not approved never reads or looks like "Approved". */
export function ReportStatusBadge({ status }: { status: string | null | undefined }) {
  if (!status) return <span className="text-xs text-ink-muted">No report yet</span>
  const style = REPORT_STYLE[status] ?? { tone: 'neutral' as Tone, icon: '•' }
  return (
    <StatusBadge tone={style.tone}>
      <span aria-hidden="true">{style.icon}</span>
      <span>
        <span className="sr-only">Report: </span>
        {REPORT_STATUS_LABELS[status] ?? status}
      </span>
    </StatusBadge>
  )
}
