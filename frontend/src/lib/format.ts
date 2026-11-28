/** Display helpers. The API sends UTC ISO strings; show them in the Facility time zone. */

export function formatDateTime(iso: string | null | undefined, timeZone = 'Asia/Kolkata'): string {
  if (!iso) return '—'
  return new Intl.DateTimeFormat('en-IN', {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone,
  }).format(new Date(iso))
}

export function formatTime(iso: string | null | undefined, timeZone = 'Asia/Kolkata'): string {
  if (!iso) return '—'
  return new Intl.DateTimeFormat('en-IN', { timeStyle: 'short', timeZone }).format(new Date(iso))
}

/** Dates without time (YYYY-MM-DD) are shown as-is in a readable form. */
export function formatDate(isoDate: string | null | undefined): string {
  if (!isoDate) return '—'
  const [y, m, d] = isoDate.split('-').map(Number)
  return new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeZone: 'UTC' }).format(
    new Date(Date.UTC(y, m - 1, d)),
  )
}

export function ageFromBirthYear(birthYear: number, now = new Date()): number {
  return now.getFullYear() - birthYear
}

export const ENCOUNTER_STATUS_LABELS: Record<string, string> = {
  waiting_for_intake: 'Waiting for intake',
  intake_in_progress: 'Intake in progress',
  needs_staff_assistance: 'Needs staff assistance',
  manual_intake: 'Manual intake',
  intake_submitted: 'Intake submitted',
  awaiting_review: 'Awaiting review',
  review_in_progress: 'Review in progress',
  reviewed: 'Reviewed',
  cancelled: 'Cancelled',
}

/** Report badges: an unreviewed draft must never look approved. */
export const REPORT_STATUS_LABELS: Record<string, string> = {
  draft: 'Needs review',
  approved: 'Approved',
  rejected: 'Rejected',
  needs_rereview: 'Needs re-review',
  archived: 'Archived',
}
