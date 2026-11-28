"""Shared vocabulary (see CLAUDE.md glossary). Stored as plain strings with CHECK constraints."""

# Roles
FACILITY_ADMIN = "facility_admin"
REGISTRATION_STAFF = "registration_staff"
CLINICIAN = "clinician"
TECHNICAL_ADMIN = "technical_admin"
ROLES = (FACILITY_ADMIN, REGISTRATION_STAFF, CLINICIAN, TECHNICAL_ADMIN)

# Extra permissions added to a role assignment
CLINICIAN_APPROVER = "clinician_approver"
ALERT_RESPONDER = "alert_responder"
PERMISSIONS = (CLINICIAN_APPROVER, ALERT_RESPONDER)

LANGUAGES = ("en", "hi")  # regional language added by configuration later

# Encounter statuses
WAITING_FOR_INTAKE = "waiting_for_intake"
INTAKE_IN_PROGRESS = "intake_in_progress"
NEEDS_STAFF_ASSISTANCE = "needs_staff_assistance"
MANUAL_INTAKE = "manual_intake"
INTAKE_SUBMITTED = "intake_submitted"
AWAITING_REVIEW = "awaiting_review"
REVIEW_IN_PROGRESS = "review_in_progress"
REVIEWED = "reviewed"
CANCELLED = "cancelled"
ENCOUNTER_STATUSES = (
    WAITING_FOR_INTAKE,
    INTAKE_IN_PROGRESS,
    NEEDS_STAFF_ASSISTANCE,
    MANUAL_INTAKE,
    INTAKE_SUBMITTED,
    AWAITING_REVIEW,
    REVIEW_IN_PROGRESS,
    REVIEWED,
    CANCELLED,
)

# Intake channels and session statuses
KIOSK = "kiosk"
PATIENT_PHONE = "patient_phone"
STAFF_ASSISTED = "staff_assisted"
INTAKE_CHANNELS = (KIOSK, PATIENT_PHONE, STAFF_ASSISTED)

SESSION_ISSUED = "issued"
SESSION_ACTIVE = "active"
SESSION_SUBMITTED = "submitted"
SESSION_EXPIRED = "expired"
SESSION_CANCELLED = "cancelled"
INTAKE_SESSION_STATUSES = (
    SESSION_ISSUED,
    SESSION_ACTIVE,
    SESSION_SUBMITTED,
    SESSION_EXPIRED,
    SESSION_CANCELLED,
)

RESPONDENTS = ("patient", "guardian", "companion", "staff")

# Answer states
ANSWERED = "answered"
DONT_KNOW = "dont_know"
NOT_APPLICABLE = "not_applicable"
PREFER_NOT_TO_ANSWER = "prefer_not_to_answer"
NEEDS_HELP = "needs_help"
NOT_ASKED = "not_asked"
NOT_REACHED = "not_reached"
ANSWER_STATES = (
    ANSWERED,
    DONT_KNOW,
    NOT_APPLICABLE,
    PREFER_NOT_TO_ANSWER,
    NEEDS_HELP,
    NOT_ASKED,
    NOT_REACHED,
)

# Questionnaire version status
Q_DRAFT = "draft"
Q_APPROVED = "approved"
Q_PUBLISHED = "published"
Q_RETIRED = "retired"
QUESTIONNAIRE_STATUSES = (Q_DRAFT, Q_APPROVED, Q_PUBLISHED, Q_RETIRED)

# Drafts and reports
DRAFT_AI = "ai"
DRAFT_BASIC = "basic"
DRAFT_KINDS = (DRAFT_AI, DRAFT_BASIC)

REPORT_DRAFT = "draft"  # shown as "Needs review"
REPORT_APPROVED = "approved"
REPORT_REJECTED = "rejected"
REPORT_NEEDS_REREVIEW = "needs_rereview"
REPORT_ARCHIVED = "archived"
REPORT_STATUSES = (
    REPORT_DRAFT,
    REPORT_APPROVED,
    REPORT_REJECTED,
    REPORT_NEEDS_REREVIEW,
    REPORT_ARCHIVED,
)

APPROVE = "approve"
REJECT = "reject"
FOLLOW_UP = "request_staff_follow_up"
REVIEW_DECISIONS = (APPROVE, REJECT, FOLLOW_UP)

# Safety rules and alerts
RULE_PLACEHOLDER = "placeholder"  # "Placeholder — not clinically validated"
RULE_APPROVED = "approved"
RULE_RETIRED = "retired"
RULE_STATUSES = (RULE_PLACEHOLDER, RULE_APPROVED, RULE_RETIRED)

ALERT_OPEN = "open"
ALERT_ACKNOWLEDGED = "acknowledged"
ALERT_ATTENDED = "attended"
ALERT_RESOLVED = "resolved"
ALERT_STATUSES = (ALERT_OPEN, ALERT_ACKNOWLEDGED, ALERT_ATTENDED, ALERT_RESOLVED)
ALERT_KINDS = ("rule", "manual")

ACTOR_TYPES = ("staff", "patient", "system")

# How an Original Answer was entered.
INPUT_TYPED = "typed"
INPUT_VOICE = "voice"
INPUT_MODES = (INPUT_TYPED, INPUT_VOICE)

# Consent scopes: the intake privacy notice, and the separate voice-recording consent.
CONSENT_INTAKE = "intake"
CONSENT_VOICE = "voice"
CONSENT_SCOPES = (CONSENT_INTAKE, CONSENT_VOICE)

# Voice transcripts (speech-to-text). Audio is deleted after transcription unless the
# Facility enables retention.
VOICE_PURPOSE_INTAKE = "intake_answer"
VOICE_PURPOSE_CLINICIAN_NOTE = "clinician_note"
VOICE_PURPOSE_STAFF_ENTRY = "staff_entry"
VOICE_PURPOSES = (VOICE_PURPOSE_INTAKE, VOICE_PURPOSE_CLINICIAN_NOTE, VOICE_PURPOSE_STAFF_ENTRY)
VOICE_COMPLETED = "completed"  # transcript ready, waiting for the speaker to confirm/edit
VOICE_USED = "used"  # confirmed text was saved as an answer / note
VOICE_DISCARDED = "discarded"
VOICE_FAILED = "failed"
VOICE_STATUSES = (VOICE_COMPLETED, VOICE_USED, VOICE_DISCARDED, VOICE_FAILED)

# AI runs: drafting a report, or writing the next kiosk interview follow-up question.
AI_PURPOSE_DRAFT = "draft"
AI_PURPOSE_INTERVIEW = "interview"
AI_PURPOSES = (AI_PURPOSE_DRAFT, AI_PURPOSE_INTERVIEW)

# Kiosk AI interview follow-up turns (stored apart from the fixed questionnaire answers).
TURN_ASKED = "asked"
TURN_ANSWERED = "answered"
TURN_SKIPPED = "skipped"
TURN_STATUSES = (TURN_ASKED, TURN_ANSWERED, TURN_SKIPPED)
TURN_ORIGIN_AI = "ai"
TURN_ORIGINS = (TURN_ORIGIN_AI,)
# Interview state of an intake session: null = follow-ups may continue.
INTERVIEW_DONE = "done"  # cap reached or the AI ended the follow-ups
INTERVIEW_STOPPED = "stopped"  # three failures in a row, or AI not allowed to run
INTERVIEW_STATES = (INTERVIEW_DONE, INTERVIEW_STOPPED)

# Care-team messages on an Encounter.
MESSAGE_KINDS = ("message", "system")

# Background jobs (AI drafting runs outside the patient's submit request).
JOB_AI_DRAFT = "ai_draft"
JOB_KINDS = (JOB_AI_DRAFT,)
JOB_QUEUED = "queued"
JOB_RUNNING = "running"
JOB_DONE = "done"
JOB_FAILED = "failed"
JOB_STATUSES = (JOB_QUEUED, JOB_RUNNING, JOB_DONE, JOB_FAILED)


def check_in(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


# Test catalogue (tests the AI may suggest on the kiosk sheet) and printed patient sheets.
CATALOGUE_PLACEHOLDER = "placeholder"  # "Placeholder — not clinically validated"
CATALOGUE_APPROVED = "approved"
CATALOGUE_RETIRED = "retired"
CATALOGUE_STATUSES = (CATALOGUE_PLACEHOLDER, CATALOGUE_APPROVED, CATALOGUE_RETIRED)
SHEET_BY_KIOSK = "kiosk"
SHEET_BY_STAFF = "staff"
SHEET_PRINTERS = (SHEET_BY_KIOSK, SHEET_BY_STAFF)
