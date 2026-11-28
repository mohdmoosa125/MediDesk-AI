"""Request and response models for staff operations: users, Facility, departments,
patients, encounters (OPD queue) and the dashboard."""

import re
import uuid
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, PlainSerializer, field_validator

# Timestamps always leave the API as UTC ISO-8601 strings.
UtcDatetime = Annotated[
    datetime,
    PlainSerializer(
        lambda v: (v if v.tzinfo else v.replace(tzinfo=UTC)).astimezone(UTC).isoformat(),
        return_type=str,
    ),
]

AssignableRole = Literal["facility_admin", "registration_staff", "clinician"]
Permission = Literal["clinician_approver", "alert_responder"]
Sex = Literal["female", "male", "other", "undisclosed"]
# Statuses staff may set directly; every other change follows the intake or review flow.
StaffStatusTarget = Literal[
    "cancelled", "manual_intake", "needs_staff_assistance", "waiting_for_intake"
]

# Languages a Facility may offer; English and Hindi are always required.
FACILITY_LANGUAGES = ("en", "hi", "mr", "bn", "ta", "te", "gu", "kn", "ml", "pa", "or")

USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,64}$")
UHID_RE = re.compile(r"^[A-Za-z0-9/-]{1,40}$")
MOBILE_RE = re.compile(r"^[6-9]\d{9}$")
TOKEN_RE = re.compile(r"^[A-Z0-9-]{1,20}$")
DEPARTMENT_CODE_RE = re.compile(r"^[A-Z]{1,4}$")


def collapse_spaces(value: str) -> str:
    return " ".join(value.split())


def normalize_name(value: str) -> str:
    """Lower-case with single spaces: used for name search and duplicate checks."""
    return collapse_spaces(value).lower()


def normalize_mobile(value: str) -> str:
    """Accept common Indian formats (+91, leading 0, spaces, dashes); return 10 digits."""
    digits = re.sub(r"[\s\-()]", "", value)
    if digits.startswith("+91"):
        digits = digits[3:]
    elif len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if not MOBILE_RE.fullmatch(digits):
        raise ValueError("Enter a 10-digit mobile number starting with 6, 7, 8 or 9.")
    return digits


def normalize_uhid(value: str) -> str:
    value = value.strip()
    if not UHID_RE.fullmatch(value):
        raise ValueError("UHID may use letters, numbers, '/' and '-' only (up to 40 characters).")
    return value


def _blank_to_none(value):
    if isinstance(value, str) and not value.strip():
        return None
    return value


def _full_name(value: str, min_length: int = 2, max_length: int = 200) -> str:
    value = collapse_spaces(value)
    if not min_length <= len(value) <= max_length:
        raise ValueError(f"Use {min_length} to {max_length} characters.")
    return value


def _unique(values: list) -> list:
    return list(dict.fromkeys(values))


# ---------------------------------------------------------------------------
# Shared
# ---------------------------------------------------------------------------


class Ref(BaseModel):
    id: uuid.UUID
    name: str


class PersonRef(BaseModel):
    id: uuid.UUID
    full_name: str


class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    page_size: int


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------


class UserOut(BaseModel):
    id: uuid.UUID
    username: str
    full_name: str
    roles: list[str]
    permissions: list[str]
    department_ids: list[str]
    is_active: bool
    must_change_password: bool
    # Two-step sign-in (TOTP) is set up for this user.
    mfa_enabled: bool = False
    created_at: UtcDatetime


class UserCreate(BaseModel):
    username: str
    full_name: str
    roles: list[AssignableRole] = Field(min_length=1)
    permissions: list[Permission] = Field(default_factory=list)
    department_ids: list[uuid.UUID] = Field(default_factory=list)
    temporary_password: str = Field(min_length=1, max_length=256)

    @field_validator("username")
    @classmethod
    def _username(cls, value: str) -> str:
        value = value.strip().lower()
        if not USERNAME_RE.fullmatch(value):
            raise ValueError(
                "Use 3 to 64 characters: lower-case letters, numbers, '.', '_' or '-'."
            )
        return value

    @field_validator("full_name")
    @classmethod
    def _name(cls, value: str) -> str:
        return _full_name(value)

    @field_validator("roles", "permissions", "department_ids")
    @classmethod
    def _dedupe(cls, value: list) -> list:
        return _unique(value)


class UserUpdate(BaseModel):
    full_name: str | None = None
    roles: list[AssignableRole] | None = Field(default=None, min_length=1)
    permissions: list[Permission] | None = None
    department_ids: list[uuid.UUID] | None = None
    is_active: bool | None = None

    @field_validator("full_name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        return None if value is None else _full_name(value)

    @field_validator("roles", "permissions", "department_ids")
    @classmethod
    def _dedupe(cls, value: list | None) -> list | None:
        return None if value is None else _unique(value)


class PasswordReset(BaseModel):
    temporary_password: str = Field(min_length=1, max_length=256)


class ClinicianItem(BaseModel):
    id: uuid.UUID
    full_name: str
    department_ids: list[str]


class ClinicianList(BaseModel):
    items: list[ClinicianItem]


# ---------------------------------------------------------------------------
# Facility and departments
# ---------------------------------------------------------------------------


class KioskInterviewStatus(BaseModel):
    enabled: bool
    can_run: bool
    reason_code: str | None = None
    message: str | None = None


class FacilityOut(BaseModel):
    id: uuid.UUID
    name: str
    timezone: str
    supported_languages: list[str]
    address: str | None
    contact_line: str | None
    report_footer: str | None
    kiosk_timeout_seconds: int
    ai_enabled: bool
    ai_dpa_reference: str | None
    ai_dpa_recorded_at: UtcDatetime | None
    demo_mode: bool
    ai_provider: str
    # Address patient phones use for QR links (e.g. https://opd.hospital.lan); null = same origin.
    public_base_url: str | None = None
    # Voice answers (microphone) and speech-to-text.
    voice_enabled: bool = False
    voice_retain_audio: bool = False
    stt_provider: str = "disabled"
    # Server has a folder for retained audio (VOICE_AUDIO_DIR); retention needs it.
    voice_audio_dir_configured: bool = False
    # Approving clinicians and admins must use two-step sign-in.
    mfa_required: bool = False
    # Kiosk AI interview: AI follow-up questions after the main complaint (kiosk only).
    kiosk_interview_enabled: bool = False
    interview_followup_cap: int = 8
    kiosk_interview_status: KioskInterviewStatus | None = None


class FacilityUpdate(BaseModel):
    name: str | None = None
    address: str | None = Field(default=None, max_length=300)
    contact_line: str | None = Field(default=None, max_length=200)
    report_footer: str | None = Field(default=None, max_length=300)
    kiosk_timeout_seconds: int | None = Field(default=None, ge=30, le=600)
    supported_languages: list[str] | None = None
    timezone: str | None = Field(default=None, max_length=64)
    voice_enabled: bool | None = None
    voice_retain_audio: bool | None = None
    mfa_required: bool | None = None
    kiosk_interview_enabled: bool | None = None
    interview_followup_cap: int | None = Field(default=None, ge=1, le=15)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        return None if value is None else _full_name(value)

    @field_validator("address", "contact_line", "report_footer", mode="before")
    @classmethod
    def _optional_text(cls, value):
        value = _blank_to_none(value)
        return value.strip() if isinstance(value, str) else value

    @field_validator("supported_languages")
    @classmethod
    def _languages(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        value = _unique(code.strip().lower() for code in value)
        unknown = [code for code in value if code not in FACILITY_LANGUAGES]
        if unknown:
            raise ValueError("Choose languages from: " + ", ".join(FACILITY_LANGUAGES) + ".")
        if "en" not in value or "hi" not in value:
            raise ValueError("English (en) and Hindi (hi) must always be offered.")
        return value


class AIToggle(BaseModel):
    enabled: bool
    dpa_reference: str | None = Field(default=None, max_length=200)


class DepartmentOut(BaseModel):
    id: uuid.UUID
    name: str
    code: str
    is_active: bool
    questionnaire_id: uuid.UUID | None
    published_version_id: uuid.UUID | None


class DepartmentList(BaseModel):
    items: list[DepartmentOut]


class DepartmentCreate(BaseModel):
    name: str
    code: str

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return _full_name(value, max_length=120)

    @field_validator("code")
    @classmethod
    def _code(cls, value: str) -> str:
        value = value.strip().upper()
        if not DEPARTMENT_CODE_RE.fullmatch(value):
            raise ValueError("Use 1 to 4 letters, e.g. GM.")
        return value


class DepartmentUpdate(BaseModel):
    name: str | None = None
    is_active: bool | None = None
    questionnaire_id: uuid.UUID | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        return None if value is None else _full_name(value, max_length=120)


# ---------------------------------------------------------------------------
# Patients
# ---------------------------------------------------------------------------


def _check_birth_year(value: int) -> int:
    current = datetime.now(UTC).year
    if not 1900 <= value <= current:
        raise ValueError(f"Enter a year between 1900 and {current}.")
    return value


class PatientSearch(BaseModel):
    query: str | None = Field(default=None, max_length=200)
    uhid: str | None = Field(default=None, max_length=40)
    patient_number: str | None = Field(default=None, max_length=20)
    mobile: str | None = Field(default=None, max_length=20)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=25, ge=1, le=100)

    @field_validator("query", "uhid", "patient_number", "mobile", mode="before")
    @classmethod
    def _blank(cls, value):
        return _blank_to_none(value)

    @field_validator("query")
    @classmethod
    def _query(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = normalize_name(value)
        if len(value) < 3:
            raise ValueError("Type at least 3 characters of the name.")
        return value

    @field_validator("uhid")
    @classmethod
    def _uhid(cls, value: str | None) -> str | None:
        return None if value is None else normalize_uhid(value)

    @field_validator("patient_number")
    @classmethod
    def _patient_number(cls, value: str | None) -> str | None:
        return None if value is None else value.strip().upper()

    @field_validator("mobile")
    @classmethod
    def _mobile(cls, value: str | None) -> str | None:
        return None if value is None else normalize_mobile(value)


class PatientSearchItem(BaseModel):
    id: uuid.UUID
    patient_number: str
    full_name: str
    birth_year: int
    sex: str
    uhid: str | None
    mobile_last4: str | None
    last_visit_date: date | None


class _PatientFields(BaseModel):
    @field_validator("full_name", check_fields=False)
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        return None if value is None else _full_name(value)

    @field_validator("birth_year", check_fields=False)
    @classmethod
    def _birth_year(cls, value: int | None) -> int | None:
        return None if value is None else _check_birth_year(value)

    @field_validator("preferred_language", check_fields=False)
    @classmethod
    def _language(cls, value: str | None) -> str | None:
        return None if value is None else value.strip().lower()

    @field_validator("uhid", "mobile", mode="before", check_fields=False)
    @classmethod
    def _blank(cls, value):
        return _blank_to_none(value)

    @field_validator("uhid", check_fields=False)
    @classmethod
    def _uhid(cls, value: str | None) -> str | None:
        return None if value is None else normalize_uhid(value)

    @field_validator("mobile", check_fields=False)
    @classmethod
    def _mobile(cls, value: str | None) -> str | None:
        return None if value is None else normalize_mobile(value)


class PatientCreate(_PatientFields):
    full_name: str
    birth_year: int
    sex: Sex
    preferred_language: str = Field(default="hi", max_length=8)
    uhid: str | None = None
    mobile: str | None = None
    confirm_not_duplicate: bool = False


class PatientUpdate(_PatientFields):
    full_name: str | None = None
    birth_year: int | None = None
    sex: Sex | None = None
    preferred_language: str | None = Field(default=None, max_length=8)
    uhid: str | None = None
    mobile: str | None = None


class PatientEncounterItem(BaseModel):
    id: uuid.UUID
    visit_date: date
    department_name: str
    token_number: str
    status: str
    report_status: str | None
    report_id: uuid.UUID | None


class PatientOut(BaseModel):
    id: uuid.UUID
    patient_number: str
    full_name: str
    birth_year: int
    sex: str
    preferred_language: str
    uhid: str | None
    mobile: str | None
    created_at: UtcDatetime
    updated_at: UtcDatetime
    encounters: list[PatientEncounterItem]


# ---------------------------------------------------------------------------
# Encounters
# ---------------------------------------------------------------------------


class EncounterCreate(BaseModel):
    patient_id: uuid.UUID
    department_id: uuid.UUID
    assigned_clinician_id: uuid.UUID | None = None
    token_number: str | None = None

    @field_validator("token_number", mode="before")
    @classmethod
    def _blank(cls, value):
        return _blank_to_none(value)

    @field_validator("token_number")
    @classmethod
    def _token(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().upper()
        if not TOKEN_RE.fullmatch(value):
            raise ValueError("Use up to 20 letters, numbers or '-', e.g. GM-014.")
        return value


class StatusChange(BaseModel):
    to_status: StaffStatusTarget
    reason: str | None = Field(default=None, max_length=500)
    row_version: int

    @field_validator("reason", mode="before")
    @classmethod
    def _reason(cls, value):
        value = _blank_to_none(value)
        return value.strip() if isinstance(value, str) else value


class EncounterAssign(BaseModel):
    assigned_clinician_id: uuid.UUID | None


class QueuePatient(BaseModel):
    id: uuid.UUID
    full_name: str
    birth_year: int
    patient_number: str
    uhid: str | None


class QueueIntake(BaseModel):
    channel: str
    status: str
    help_requested_at: UtcDatetime | None


class QueueItem(BaseModel):
    id: uuid.UUID
    token_number: str
    visit_date: date
    status: str
    patient: QueuePatient
    department: Ref
    assigned_clinician: PersonRef | None
    open_alert_count: int
    report_status: str | None
    intake: QueueIntake | None
    updated_at: UtcDatetime


class DetailPatient(BaseModel):
    id: uuid.UUID
    full_name: str
    birth_year: int
    sex: str
    patient_number: str
    uhid: str | None
    preferred_language: str


class DetailIntake(BaseModel):
    session_id: uuid.UUID
    code: str | None
    link_path: str | None
    channel: str
    status: str
    respondent: str
    expires_at: UtcDatetime
    started_at: UtcDatetime | None
    submitted_at: UtcDatetime | None
    help_requested_at: UtcDatetime | None


class StatusHistoryItem(BaseModel):
    from_status: str | None
    to_status: str
    actor_type: str
    actor_name: str | None
    reason: str | None
    created_at: UtcDatetime


class OpenAlertItem(BaseModel):
    id: uuid.UUID
    kind: str
    status: str
    created_at: UtcDatetime
    rule_name: str | None
    reason: str | None


class ConsentSummary(BaseModel):
    decision: str
    language: str
    created_at: UtcDatetime


class ReportSummary(BaseModel):
    id: uuid.UUID
    status: str


class SheetSummary(BaseModel):
    printed_at: datetime | None
    is_reprint: bool


class EncounterDetail(BaseModel):
    id: uuid.UUID
    status: str
    row_version: int
    visit_date: date
    token_number: str
    patient: DetailPatient
    department: Ref
    assigned_clinician: PersonRef | None
    questionnaire_version_id: uuid.UUID | None
    intake: DetailIntake | None
    status_history: list[StatusHistoryItem]
    open_alerts: list[OpenAlertItem]
    consent: ConsentSummary | None
    report: ReportSummary | None
    # Last printed kiosk patient sheet (None when none was printed).
    sheet: SheetSummary | None = None


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------


class DashboardCounts(BaseModel):
    encounters: int
    waiting_for_intake: int
    intake_in_progress: int
    needs_staff_assistance: int
    manual_intake: int
    intake_submitted: int
    awaiting_review: int
    review_in_progress: int
    reviewed: int
    cancelled: int
    open_alerts: int


class DashboardToday(BaseModel):
    date: date
    timezone: str
    counts: DashboardCounts
    responders_online: int
