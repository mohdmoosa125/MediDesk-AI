import type { Tone } from '../../components/StatusBadge'
import type { HpiField, ListField, Origin, ReportStatus, SingleField } from './types'

export const FIELD_LABELS: Record<SingleField | ListField | HpiField, string> = {
  chief_concern: 'Chief concern',
  history_of_present_illness: 'History of present illness (kiosk follow-up questions)',
  onset_and_duration: 'Onset and duration',
  change_over_time: 'Change over time',
  medications: 'Medicines',
  allergies: 'Allergies',
  history: 'Past history',
  associated: 'Associated complaints',
  other: 'Other information',
}

/** Origin is always written out in words (never colour alone). */
export const ORIGIN_LABELS: Record<Origin, string> = {
  patient: 'Patient-reported',
  ai: 'AI-generated',
  clinician: 'Clinician',
}

export const ORIGIN_TONES: Record<Origin, Tone> = {
  patient: 'neutral',
  ai: 'info',
  clinician: 'ok',
}

export const ANSWER_STATE_LABELS: Record<string, string> = {
  answered: 'Answered',
  dont_know: 'Don’t know',
  needs_help: 'Needed help',
  prefer_not_to_answer: 'Preferred not to say',
  not_applicable: 'Not applicable',
  not_reached: 'Not reached',
  unanswered: 'Not answered',
}

/** Report badge on the review page. Anything not approved says so in words. */
export function reportBadge(status: ReportStatus): { tone: Tone; label: string } {
  switch (status) {
    case 'approved':
      return { tone: 'ok', label: 'Approved' }
    case 'needs_rereview':
      return { tone: 'danger', label: 'Needs re-review — not approved' }
    case 'rejected':
      return { tone: 'danger', label: 'Rejected — not approved' }
    case 'archived':
      return { tone: 'neutral', label: 'Archived' }
    default:
      return { tone: 'warn', label: 'Draft — not approved' }
  }
}

export const REVIEW_DECISION_LABELS: Record<string, string> = {
  approve: 'Approved',
  reject: 'Rejected',
  request_staff_follow_up: 'Staff follow-up requested',
}

export const CHANNEL_LABELS: Record<string, string> = {
  kiosk: 'Kiosk',
  patient_phone: 'Patient’s phone',
  staff_assisted: 'Staff-assisted',
}

/**
 * Approval fingerprint: first 16 hex characters of the approved content's SHA-256. It is printed
 * on the PDF footer so a paper copy can be matched to the approved version. (It is a checksum,
 * not a digital signature — never call it "signed".)
 */
export function approvalFingerprint(contentSha256: string | null | undefined): string | null {
  return contentSha256 ? contentSha256.slice(0, 16).toLowerCase() : null
}

/** Read-only list of AI test suggestions on the review page (never shown to patients). */
export const SUGGESTED_TESTS_COPY = {
  title: 'Suggested tests (AI, for the doctor)',
  note: 'Chosen by AI only from the hospital’s approved test list, from what the patient said. Suggestions for the doctor to consider — not orders, not a diagnosis.',
  none: 'No test suggestions.',
  dropped: (count: number) =>
    `${count} AI suggestion${count === 1 ? ' was' : 's were'} removed because ${count === 1 ? 'it' : 'they'} did not pass the checks.`,
} as const

/** Source label for a kiosk AI follow-up question. */
export const FOLLOW_UP_SOURCE = 'Kiosk follow-up'

export const SPOKEN_ANSWER_HINT = 'Answered by voice; the patient confirmed the text'

/** Approve dialog wording (also used by tests). */
export const APPROVAL_COPY = {
  identity: 'I confirmed the patient’s identity in the room',
  checked:
    'I have checked the medicines, allergies, and the missing / contradictory items against the patient’s original answers',
  alerts: 'I have seen the open safety alerts for this visit',
  alertsNotAcknowledged:
    'This visit has open safety alerts. Read them below and tick “I have seen the open safety alerts for this visit” before approving.',
  stepUp: 'Enter the 6-digit code from your authenticator app to approve.',
  stepUpKey: 'Confirm it is you with your security key or passkey to approve.',
  keyStillNeeded:
    'Your key was accepted, but the approval still asks for a fresh check. Please try once more.',
} as const
