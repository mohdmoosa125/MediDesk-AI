"""PDF of an APPROVED Intake Report (ReportLab).

Every page carries the patient identifiers and "Page x of y" in the header and the
"not a diagnosis" footer. All user text is escaped before it reaches Paragraph markup.

Font: settings.pdf_unicode_font_path (TTF/TTC), else Windows Nirmala UI if present, else
Helvetica (non-Latin text such as Hindi will then not render). Text is shaped with HarfBuzz
(``uharfbuzz``) through Paragraph ``shaping=1`` — the body and also the header/footer lines that
carry names (Facility, patient, approver), drawn by ``draw_line`` — so Devanagari conjuncts and
matras join. Plain ``canvas.drawString`` is used only for fixed English text.
"""

import io
import logging
import os
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    Flowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.core.config import Settings
from app.services.clock import as_utc

logger = logging.getLogger("app.pdf")

FOOTER_TEXT = "AI-assisted intake draft — not a diagnosis or treatment plan."
WINDOWS_FONT_CANDIDATES = (
    ("C:/Windows/Fonts/Nirmala.ttf", None),
    ("C:/Windows/Fonts/Nirmala.ttc", (0, 1)),
)

SECTION_TITLES = (
    ("chief_concern", "Main concern"),
    ("history_of_present_illness", "History of the complaint (kiosk follow-up questions)"),
    ("onset_and_duration", "Onset and duration"),
    ("change_over_time", "Change over time"),
    ("medications", "Medicines"),
    ("allergies", "Allergies"),
    ("history", "Past illnesses and operations"),
    ("associated", "Other symptoms mentioned"),
    ("other", "Other information"),
)
ORIGIN_LABELS = {"patient": "Patient", "ai": "AI", "clinician": "Clinician"}
STATE_LABELS = {
    "dont_know": "Don't know",
    "not_reached": "Not reached",
    "needs_help": "Needed help",
    "prefer_not_to_answer": "Prefer not to say",
    "unanswered": "Not answered",
}

_font_cache: dict[str, tuple[str, str]] = {}


def _register(path: str, indexes: tuple[int, int] | None) -> tuple[str, str]:
    regular_name, bold_name = "MediDeskUnicode", "MediDeskUnicode-Bold"
    if path.lower().endswith(".ttc"):
        reg_idx, bold_idx = indexes or (0, 0)
        pdfmetrics.registerFont(TTFont(regular_name, path, subfontIndex=reg_idx))
        try:
            pdfmetrics.registerFont(TTFont(bold_name, path, subfontIndex=bold_idx))
        except Exception:  # bold face missing: reuse regular
            pdfmetrics.registerFont(TTFont(bold_name, path, subfontIndex=reg_idx))
    else:
        pdfmetrics.registerFont(TTFont(regular_name, path))
        pdfmetrics.registerFont(TTFont(bold_name, path))
    # <b>/<i> in Paragraph markup need a family mapping (no italic face: reuse regular).
    pdfmetrics.registerFontFamily(
        regular_name, normal=regular_name, bold=bold_name, italic=regular_name, boldItalic=bold_name
    )
    return regular_name, bold_name


def resolve_fonts(settings: Settings) -> tuple[str, str]:
    """(regular, bold) font names; registers a Unicode font once if one is available."""
    key = settings.pdf_unicode_font_path or "<default>"
    if key in _font_cache:
        return _font_cache[key]
    candidates: list[tuple[str, tuple[int, int] | None]] = []
    if settings.pdf_unicode_font_path:
        candidates.append((settings.pdf_unicode_font_path, None))
    if os.name == "nt":
        candidates.extend(WINDOWS_FONT_CANDIDATES)
    fonts = ("Helvetica", "Helvetica-Bold")
    for path, indexes in candidates:
        if not os.path.isfile(path):
            continue
        try:
            fonts = _register(path, indexes)
            break
        except Exception as exc:
            logger.warning(
                "PDF font could not be loaded (%s); trying the next one.", type(exc).__name__
            )
    _font_cache[key] = fonts
    return fonts


def approval_time_text(approved_at, timezone: str | None) -> str:
    """Facility-local approval time, e.g. '18 Nov 2026, 14:05 IST'."""
    if approved_at is None:
        return "—"
    tz = ZoneInfo(timezone or "Asia/Kolkata")
    return as_utc(approved_at).astimezone(tz).strftime("%d %b %Y, %H:%M %Z")


def footer_lines(
    approved_by: str | None, approved_at_text: str | None, approval_fingerprint: str | None
) -> list[str]:
    """Footer text for every page: the 'not a diagnosis' line, then
    "Approved electronically by <name> on <time> · Approval fingerprint: <16 hex>" (the
    first 16 hex characters of the SHA-256 of the approved content). Electronic approval,
    not a digital signature: there is no eSign / DSC."""
    lines = [FOOTER_TEXT]
    if approval_fingerprint:
        name = str(approved_by or "Unknown clinician")
        if len(name) > 40:
            name = name[:39] + "…"
        lines.append(
            f"Approved electronically by {name} on {approved_at_text or '—'} · "
            f"Approval fingerprint: {approval_fingerprint[:16]}"
        )
    return lines


def _p(text: str | None) -> str:
    """Escape user text for Paragraph markup and keep line breaks."""
    return escape(str(text or "")).replace("\n", "<br/>")


# Smallest size a header/footer line may shrink to before it is clipped instead.
MIN_LINE_FONT_SIZE = 6.5


def draw_line(
    canvas: Canvas,
    text: str,
    *,
    x: float,
    baseline: float,
    width: float,
    font: str,
    size: float,
    align: int = TA_LEFT,
) -> float:
    """Draw one line of (possibly Devanagari) text, shaped like the body text, with its first
    baseline at ``baseline``. A line that does not fit ``width`` shrinks (down to
    MIN_LINE_FONT_SIZE) instead of wrapping into the rule below it; returns the size used."""
    text = " ".join(str(text or "").split())

    def layout(value: str, font_size: float) -> tuple[Paragraph, float, float]:
        style = ParagraphStyle(
            "line",
            shaping=1,
            fontName=font,
            fontSize=font_size,
            leading=font_size * 1.2,
            alignment=align,
        )
        paragraph = Paragraph(_p(value), style)
        _w, height = paragraph.wrap(width, font_size * 100)
        return paragraph, height, style.leading

    paragraph, height, leading = layout(text, size)
    while height > leading + 0.01 and size > MIN_LINE_FONT_SIZE:
        size = max(MIN_LINE_FONT_SIZE, size - 0.5)
        paragraph, height, leading = layout(text, size)
    if height > leading + 0.01:
        # Still too long at the smallest size: cut whole words (never inside a Devanagari
        # cluster) and mark the cut with an ellipsis.
        words = text.split(" ")
        low, high = 0, len(words)
        while low < high:  # longest prefix of words that fits on one line
            middle = (low + high + 1) // 2
            _, h, _ = layout(" ".join(words[:middle]) + " …", size)
            low, high = (middle, high) if h <= leading + 0.01 else (low, middle - 1)
        paragraph, height, leading = layout(" ".join(words[:low]) + " …", size)
    # Paragraph draws its first baseline one font size below its top edge.
    paragraph.drawOn(canvas, x, baseline - height + size)
    return size


def _canvas_class(draw_page):
    class NumberedCanvas(Canvas):
        """Two-pass canvas so each page can say 'Page x of y'."""

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved_pages: list[dict] = []

        def showPage(self):  # noqa: N802 - ReportLab API name
            self._saved_pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved_pages)
            for state in self._saved_pages:
                self.__dict__.update(state)
                draw_page(self, self._pageNumber, total)
                super().showPage()
            super().save()

    return NumberedCanvas


def build_report_pdf(
    *,
    content: dict,
    clinic,
    patient,
    encounter,
    department_name: str,
    report_version_no: int,
    questionnaire_version,
    approved_by: str | None,
    approved_at,
    settings: Settings,
    approval_fingerprint: str | None = None,
) -> bytes:
    regular, bold = resolve_fonts(settings)
    page_w, page_h = A4
    margin = 18 * mm

    def clip(value: str, limit: int) -> str:
        value = str(value or "")
        return value if len(value) <= limit else value[: limit - 1] + "…"

    approved_text = approval_time_text(approved_at, clinic.timezone)
    header_line1 = clip(clinic.name, 70)
    header_line2 = (
        f"Patient: {clip(patient.full_name, 50)} · Patient no.: {patient.patient_number} · "
        f"UHID: {patient.uhid or '—'} · Token: {encounter.token_number}"
    )

    def draw_page(canvas: Canvas, number: int, total: int) -> None:
        canvas.saveState()
        text_w = page_w - 2 * margin
        draw_line(
            canvas,
            header_line1,
            x=margin,
            baseline=page_h - 12 * mm,
            width=text_w - 32 * mm,
            font=bold,
            size=10,
        )
        canvas.setFont(regular, 9)
        canvas.drawRightString(page_w - margin, page_h - 12 * mm, f"Page {number} of {total}")
        draw_line(
            canvas,
            header_line2,
            x=margin,
            baseline=page_h - 17 * mm,
            width=text_w - (40 * mm if settings.demo_mode else 0),
            font=regular,
            size=9,
        )
        if settings.demo_mode:
            canvas.setFont(regular, 9)
            canvas.drawRightString(page_w - margin, page_h - 17 * mm, "DEMO — synthetic data")
        canvas.setStrokeColor(colors.grey)
        canvas.line(margin, page_h - 19 * mm, page_w - margin, page_h - 19 * mm)
        canvas.line(margin, 14 * mm, page_w - margin, 14 * mm)
        canvas.setFont(regular, 8.5)
        lines = footer_lines(approved_by, approved_text, approval_fingerprint)
        canvas.drawCentredString(page_w / 2, 9 * mm, lines[0])
        if len(lines) > 1:
            draw_line(
                canvas,
                lines[1],
                x=margin,
                baseline=5 * mm,
                width=page_w - 2 * margin,
                font=regular,
                size=7.5,
                align=TA_CENTER,
            )
        canvas.restoreState()

    # shaping=1 joins Devanagari conjuncts only when the optional uharfbuzz package is
    # installed; without it ReportLab draws the characters unshaped.
    styles = {
        "title": ParagraphStyle(
            "title", shaping=1, fontName=bold, fontSize=15, leading=19, spaceAfter=4
        ),
        "h2": ParagraphStyle(
            "h2", shaping=1, fontName=bold, fontSize=11.5, leading=15, spaceBefore=8, spaceAfter=2
        ),
        "body": ParagraphStyle("body", shaping=1, fontName=regular, fontSize=10, leading=13.5),
        "small": ParagraphStyle(
            "small",
            shaping=1,
            fontName=regular,
            fontSize=8.5,
            leading=11,
            textColor=colors.HexColor("#444444"),
        ),
        "item": ParagraphStyle(
            "item",
            shaping=1,
            fontName=regular,
            fontSize=10,
            leading=13.5,
            leftIndent=10,
            bulletIndent=0,
        ),
    }

    story: list = []
    story.append(Paragraph("Patient intake summary — clinician approved", styles["title"]))
    story.append(
        Paragraph(
            f"Approved electronically by <b>{_p(approved_by or 'Unknown clinician')}</b> "
            f"at {_p(approved_text)}",
            styles["body"],
        )
    )
    q_text = "—"
    if questionnaire_version is not None:
        q_text = f"{questionnaire_version.version_no}"
        if questionnaire_version.is_sample:
            q_text += " (sample questionnaire — requires clinician review)"
    basis = (
        "AI-assisted draft, reviewed by a clinician"
        if content.get("draft_kind") == "ai"
        else "Basic Draft (answers as given, no AI summary)"
    )
    story.append(
        Paragraph(
            f"Report version {report_version_no} · Questionnaire version {_p(q_text)} · "
            f"Based on: {_p(basis)}",
            styles["small"],
        )
    )
    story.append(
        Paragraph(
            f"Birth year {patient.birth_year} · Sex {_p(patient.sex)} · {_p(department_name)} · "
            f"Visit date {encounter.visit_date.isoformat()}",
            styles["small"],
        )
    )
    story.append(Spacer(1, 4 * mm))

    summary = content.get("summary")
    if summary and summary.get("text"):
        origin = ORIGIN_LABELS.get(summary.get("origin"), "AI")
        story.append(Paragraph("Summary", styles["h2"]))
        story.append(Paragraph(f"[{origin}] {_p(summary['text'])}", styles["body"]))

    fields = content.get("fields") or {}
    for key, title in SECTION_TITLES:
        value = fields.get(key)
        statements = [value] if isinstance(value, dict) else list(value or [])
        if not statements:
            continue
        story.append(Paragraph(_p(title), styles["h2"]))
        for statement in statements:
            story.append(Paragraph(_statement_markup(statement), styles["item"], bulletText="•"))

    missing = content.get("missing") or []
    if missing:
        story.append(Paragraph("Missing or unclear answers", styles["h2"]))
        for item in missing:
            state = STATE_LABELS.get(item.get("answer_state"), item.get("answer_state") or "")
            story.append(
                Paragraph(
                    f"{_p(item.get('question_text'))} — <b>{_p(state)}</b>",
                    styles["item"],
                    bulletText="•",
                )
            )
    for key, title in (("contradictions", "Possible contradictions"), ("uncertain", "Uncertain")):
        notes = content.get(key) or []
        if notes:
            story.append(Paragraph(title, styles["h2"]))
            for note in notes:
                story.append(Paragraph(_p(note.get("description")), styles["item"], bulletText="•"))

    for key, title in (
        ("clinician_note", "Clinician note"),
        ("clinician_assessment", "Clinician assessment"),
    ):
        text = (content.get(key) or "").strip()
        if text:
            story.append(Paragraph(f"{title} [Clinician]", styles["h2"]))
            story.append(Paragraph(_p(text), styles["body"]))

    story.append(Spacer(1, 6 * mm))
    for line in (clinic.report_footer, clinic.address, clinic.contact_line):
        if line:
            story.append(Paragraph(_p(line), styles["small"]))

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=24 * mm,
        bottomMargin=20 * mm,
        title="Patient intake summary",
        author=clip(clinic.name, 100),
    )
    doc.build(story, canvasmaker=_canvas_class(draw_page))
    return buffer.getvalue()


def _statement_markup(statement: dict) -> str:
    origin = ORIGIN_LABELS.get(statement.get("origin"), "Patient")
    text = _p(statement.get("text"))
    quote = statement.get("quote")
    extra = ""
    if quote and quote.strip() != (statement.get("text") or "").strip():
        extra = f" <i>(patient's words: “{_p(quote)}”)</i>"
    if statement.get("marked_incorrect"):
        return f"[{origin}] <strike>{text}</strike>{extra} — <b>marked incorrect by clinician</b>"
    return f"[{origin}] {text}{extra}"


# ---------------------------------------------------------------------------
# Patient sheet (kiosk interview): printed for the patient to hand to the doctor.
# Not an approved report: it is prepared by AI from the patient's own answers and says so on
# every page. Layout: _bmad-output/specs/spec-kiosk-ai-interview/printed-sheet.md
# ---------------------------------------------------------------------------

SHEET_FOOTER_TEXT = (
    "Prepared by AI from the patient's own answers · NOT checked by a doctor · "
    "Not a diagnosis · Suggested tests are not orders"
)
# Prominent banner at the top of every page (C-03). English always; Hindi added on Hindi
# sheets. Never says approved / verified / signed.
SHEET_BANNER_HEAD = "NOT CHECKED BY A DOCTOR"
SHEET_BANNER_TEXT = (
    "AI-prepared from the patient's answers · Not a diagnosis · Suggested tests are not orders"
)
# Sample Hindi wording — needs review by a fluent Hindi reader before real patients.
SHEET_BANNER_HEAD_HI = "डॉक्टर द्वारा जाँचा नहीं गया"
SHEET_BANNER_TEXT_HI = "मरीज़ के उत्तरों से AI द्वारा तैयार · यह निदान नहीं है · सुझाई गई जाँचें आदेश नहीं हैं"
BANNER_LINE_GAP = 5.2 * mm
BOX_SIZE = 11 * mm  # tick boxes are at least 10 mm

SHEET_LABELS = {
    "en": {
        "title": "Patient sheet for the doctor",
        "reprint": "Reprint",
        "patient": "Patient",
        "token": "Token",
        "visit_date": "Visit date",
        "page": "Page {n} of {t}",
        "sheet": "Sheet",
        "fingerprint": "Fingerprint",
        "alerts": "Safety alerts",
        "answered": "Patient answered:",
        "staff_alert": "Staff raised an alert for this visit",
        "chief": "Chief complaint",
        "history": "History of the complaint",
        "said": "patient said:",
        "meds_allergies": "Medicines and allergies",
        "medicines": "Medicines",
        "allergies": "Allergies",
        "none_given": "Nothing recorded",
        # Medicines / allergies with no statement (C-04): decided from the original yes/no
        # answer, never from AI text, so "nothing recorded" cannot be read as "no allergies".
        "said_none": "Patient said: none",
        "said_yes_no_details": "Patient said yes — details not recorded, ask the patient",
        "not_answered": "Not answered — ask the patient",
        "conditions": "Known conditions and surgeries",
        "other": "Other history",
        "missing": "Missing or unclear",
        "tests": "Suggested tests — for the doctor to decide",
        "needed": "Needed",
        "not_needed": "Not needed",
        "no_tests": "No test suggestions",
        "notes": "Doctor's notes",
        "sign": "Doctor's name / signature / date",
        "states": STATE_LABELS,
    },
    # Hindi headings: need review by a fluent Hindi reader before real patients.
    "hi": {
        "title": "डॉक्टर के लिए मरीज़ की जानकारी",
        "reprint": "पुनः प्रिंट",
        "patient": "मरीज़",
        "token": "टोकन",
        "visit_date": "तारीख",
        "page": "पृष्ठ {n} / {t}",
        "sheet": "शीट",
        "fingerprint": "फ़िंगरप्रिंट",
        "alerts": "सुरक्षा सूचनाएँ",
        "answered": "मरीज़ ने उत्तर दिया:",
        "staff_alert": "स्टाफ़ ने इस विज़िट के लिए सूचना दर्ज की",
        "chief": "मुख्य शिकायत",
        "history": "शिकायत का विवरण",
        "said": "मरीज़ ने कहा:",
        "meds_allergies": "दवाइयाँ और एलर्जी",
        "medicines": "दवाइयाँ",
        "allergies": "एलर्जी",
        "none_given": "कुछ दर्ज नहीं",
        "said_none": "मरीज़ ने कहा: कोई नहीं",
        "said_yes_no_details": "मरीज़ ने कहा हाँ — विवरण दर्ज नहीं, मरीज़ से पूछें",
        "not_answered": "उत्तर नहीं मिला — मरीज़ से पूछें",
        "conditions": "पहले की बीमारियाँ और ऑपरेशन",
        "other": "अन्य जानकारी",
        "missing": "छूटी या अस्पष्ट जानकारी",
        "tests": "सुझाए गए टेस्ट — डॉक्टर के निर्णय के लिए",
        "needed": "ज़रूरी",
        "not_needed": "ज़रूरी नहीं",
        "no_tests": "कोई टेस्ट सुझाव नहीं",
        "notes": "डॉक्टर के नोट्स",
        "sign": "डॉक्टर का नाम / हस्ताक्षर / तारीख",
        "states": {
            "dont_know": "पता नहीं",
            "not_reached": "पूछा नहीं गया",
            "needs_help": "मदद चाहिए थी",
            "prefer_not_to_answer": "बताना नहीं चाहा",
            "unanswered": "उत्तर नहीं दिया",
        },
    },
}


class _TickBox(Flowable):
    """An empty square (for a pen tick) with its label beside it."""

    def __init__(self, label: str, font: str, width: float):
        super().__init__()
        self.label, self.font, self.width, self.height = label, font, width, BOX_SIZE

    def wrap(self, avail_width, avail_height):
        return self.width, self.height

    def draw(self):
        canvas = self.canv
        canvas.setStrokeColor(colors.black)
        canvas.setLineWidth(1.2)
        canvas.rect(0, 0, BOX_SIZE, BOX_SIZE)
        draw_line(
            canvas,
            self.label,
            x=BOX_SIZE + 2 * mm,
            baseline=BOX_SIZE / 2 - 3,
            width=self.width - BOX_SIZE - 2 * mm,
            font=self.font,
            size=9.5,
        )


class _WriteLines(Flowable):
    """Ruled lines the doctor fills in by pen."""

    def __init__(self, count: int, width: float, gap: float = 9 * mm):
        super().__init__()
        self.count, self.width, self.gap = count, width, gap
        self.height = count * gap

    def wrap(self, avail_width, avail_height):
        self.width = avail_width
        return self.width, self.height

    def draw(self):
        self.canv.setStrokeColor(colors.black)
        self.canv.setLineWidth(0.6)
        for i in range(self.count):
            y = self.height - (i + 1) * self.gap + 2 * mm
            self.canv.line(0, y, self.width, y)


def _statements(value) -> list[dict]:
    items = [value] if isinstance(value, dict) else list(value or [])
    return [s for s in items if isinstance(s, dict) and not s.get("marked_incorrect")]


def build_patient_sheet_pdf(
    *,
    content: dict,
    clinic,
    patient,
    encounter,
    language: str,
    alert_lines: list[str],
    followup_questions: dict[str, str],
    sheet_id: str,
    fingerprint: str,
    is_reprint: bool,
    settings: Settings,
    gate_states: dict[str, str] | None = None,
) -> bytes:
    """The printed sheet for one report version. ``content`` is exactly that version's
    content; ``fingerprint`` is the first 16 hex characters of its SHA-256 and ``sheet_id`` a
    short id of the print record, both printed in every page footer. The system never prints a
    signature: the doctor signs by pen. ``gate_states`` maps "medications" / "allergies" to
    "said_none" or "said_yes" from the patient's original yes/no answers; a missing entry
    prints "Not answered — ask the patient" for an empty section."""
    gate_states = gate_states or {}
    regular, bold = resolve_fonts(settings)
    page_w, page_h = A4
    margin = 18 * mm
    text_w = page_w - 2 * margin
    labels = SHEET_LABELS.get(language) or SHEET_LABELS["en"]

    def clip(value: str, limit: int) -> str:
        value = str(value or "")
        return value if len(value) <= limit else value[: limit - 1] + "…"

    header_line1 = clip(clinic.name, 70)
    header_line2 = (
        f"{labels['patient']}: {clip(patient.full_name, 50)} · "
        + (f"{labels['token']}: {encounter.token_number} · " if encounter.token_number else "")
        + f"{labels['visit_date']}: {encounter.visit_date.isoformat()}"
    )
    footer_line2 = f"{labels['sheet']} {sheet_id} · {labels['fingerprint']} {fingerprint}" + (
        f" · {labels['reprint']}" if is_reprint else ""
    )
    hindi = language == "hi"
    banner_lines: list[tuple[str, float]] = [
        (
            f"{SHEET_BANNER_HEAD} · {SHEET_BANNER_HEAD_HI}" if hindi else SHEET_BANNER_HEAD,
            12.5,
        ),
        (SHEET_BANNER_TEXT, 10),
    ]
    if hindi:
        banner_lines.append((SHEET_BANNER_TEXT_HI, 10))
    banner_top = page_h - 21 * mm
    banner_bottom = banner_top - (len(banner_lines) * BANNER_LINE_GAP + 3.4 * mm)

    def draw_page(canvas: Canvas, number: int, total: int) -> None:
        canvas.saveState()
        draw_line(
            canvas,
            header_line1,
            x=margin,
            baseline=page_h - 12 * mm,
            width=text_w - 36 * mm,
            font=bold,
            size=10,
        )
        draw_line(
            canvas,
            labels["page"].format(n=number, t=total),
            x=page_w - margin - 32 * mm,
            baseline=page_h - 12 * mm,
            width=32 * mm,
            font=regular,
            size=9,
            align=TA_RIGHT,
        )
        draw_line(
            canvas,
            header_line2,
            x=margin,
            baseline=page_h - 17 * mm,
            width=text_w,
            font=regular,
            size=9,
        )
        canvas.setStrokeColor(colors.black)
        canvas.line(margin, page_h - 19 * mm, page_w - margin, page_h - 19 * mm)
        # C-03: boxed, bold "not checked by a doctor" banner on every page.
        canvas.setLineWidth(1.8)
        canvas.rect(margin, banner_bottom, text_w, banner_top - banner_bottom)
        canvas.setLineWidth(1)
        baseline = banner_top - 5.6 * mm
        for text, size in banner_lines:
            draw_line(
                canvas,
                text,
                x=margin + 2 * mm,
                baseline=baseline,
                width=text_w - 4 * mm,
                font=bold,
                size=size,
                align=TA_CENTER,
            )
            baseline -= BANNER_LINE_GAP
        canvas.line(margin, 15 * mm, page_w - margin, 15 * mm)
        size = 8.0
        while size > 6 and pdfmetrics.stringWidth(SHEET_FOOTER_TEXT, regular, size) > text_w:
            size -= 0.25
        canvas.setFont(regular, size)
        canvas.drawCentredString(page_w / 2, 10 * mm, SHEET_FOOTER_TEXT)
        draw_line(
            canvas,
            footer_line2,
            x=margin,
            baseline=5.5 * mm,
            width=text_w,
            font=regular,
            size=7.5,
            align=TA_CENTER,
        )
        canvas.restoreState()

    styles = {
        "title": ParagraphStyle(
            "s_title", shaping=1, fontName=bold, fontSize=15, leading=19, spaceAfter=3
        ),
        "h2": ParagraphStyle(
            "s_h2",
            shaping=1,
            fontName=bold,
            fontSize=11.5,
            leading=15,
            spaceBefore=5,
            spaceAfter=2,
            keepWithNext=1,
        ),
        "body": ParagraphStyle("s_body", shaping=1, fontName=regular, fontSize=10, leading=13.5),
        "small": ParagraphStyle(
            "s_small",
            shaping=1,
            fontName=regular,
            fontSize=8.5,
            leading=11,
            textColor=colors.HexColor("#333333"),
        ),
        "item": ParagraphStyle(
            "s_item", shaping=1, fontName=regular, fontSize=10, leading=13.5, leftIndent=10
        ),
        "sub": ParagraphStyle(
            "s_sub", shaping=1, fontName=bold, fontSize=10, leading=13.5, spaceBefore=3
        ),
    }

    story: list = []
    title = _p(labels["title"])
    if is_reprint:
        title += f" — <b>{_p(labels['reprint'])}</b>"
    story.append(Paragraph(title, styles["title"]))

    if alert_lines:
        inner: list = [Paragraph(_p(labels["alerts"]), styles["sub"])]
        inner += [Paragraph(_p(line), styles["item"], bulletText="•") for line in alert_lines]
        box = Table([[inner]], colWidths=[text_w])
        box.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 1.5, colors.black),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(Spacer(1, 2 * mm))
        story.append(box)

    fields = content.get("fields") or {}

    followup_no = 0

    def bullets(key: str, *, with_source: bool = False) -> None:
        nonlocal followup_no
        for statement in _statements(fields.get(key)):
            markup = _p(statement.get("text"))
            if with_source:
                question = next(
                    (
                        followup_questions[str(i)]
                        for i in statement.get("source_answer_ids") or []
                        if str(i) in followup_questions
                    ),
                    None,
                )
                if question is not None:
                    followup_no += 1  # numbered consecutively in print order
                    label = f"Q{followup_no}"
                    quoted = statement.get("quote") or statement.get("text") or ""
                    # The AI question, then what the patient answered, then the statement.
                    markup = (
                        f"<b>{label}:</b> {_p(question)} — {_p(labels['patient'])}: "
                        f"'{_p(quoted)}'<br/>{markup}"
                        f"<br/><font size=8 color='#333333'>{label} · "
                        f"{_p(labels['said'])} '{_p(quoted)}'</font>"
                    )
            story.append(Paragraph(markup, styles["item"], bulletText="•"))

    story.append(Paragraph(_p(labels["chief"]), styles["h2"]))
    chief = _statements(fields.get("chief_concern"))
    for statement in chief:
        story.append(Paragraph(_p(statement.get("text")), styles["body"]))
    if not chief:
        story.append(Paragraph(_p(labels["none_given"]), styles["small"]))

    history_keys = ("onset_and_duration", "change_over_time", "history_of_present_illness")
    if any(_statements(fields.get(k)) for k in history_keys):
        story.append(Paragraph(_p(labels["history"]), styles["h2"]))
        bullets("onset_and_duration")
        bullets("change_over_time")
        bullets("history_of_present_illness", with_source=True)

    story.append(Paragraph(_p(labels["meds_allergies"]), styles["h2"]))
    for key, label_key in (("medications", "medicines"), ("allergies", "allergies")):
        story.append(Paragraph(_p(labels[label_key]), styles["sub"]))
        if _statements(fields.get(key)):
            bullets(key)
        elif gate_states.get(key) == "said_none":
            story.append(Paragraph(_p(labels["said_none"]), styles["body"]))
        else:
            # Not answered, "don't know", not reached, or a "yes" whose details the draft
            # does not carry: never print anything that reads like "none".
            empty = "said_yes_no_details" if gate_states.get(key) == "said_yes" else "not_answered"
            story.append(Paragraph(f"<b>{_p(labels[empty])}</b>", styles["body"]))

    if _statements(fields.get("history")):
        story.append(Paragraph(_p(labels["conditions"]), styles["h2"]))
        bullets("history")
    if _statements(fields.get("associated")) or _statements(fields.get("other")):
        story.append(Paragraph(_p(labels["other"]), styles["h2"]))
        bullets("associated")
        bullets("other")

    unclear: list[str] = []
    for item in content.get("missing") or []:
        state = labels["states"].get(item.get("answer_state"), item.get("answer_state") or "")
        unclear.append(f"{_p(item.get('question_text'))} — <b>{_p(state)}</b>")
    for key in ("contradictions", "uncertain"):
        unclear += [_p(note.get("description")) for note in content.get(key) or []]
    if unclear:
        story.append(Paragraph(_p(labels["missing"]), styles["h2"]))
        story += [Paragraph(markup, styles["item"], bulletText="•") for markup in unclear]

    story.append(Paragraph(_p(labels["tests"]), styles["h2"]))
    tests = content.get("suggested_tests") or []
    if not tests:
        story.append(Paragraph(labels["no_tests"], styles["body"]))
    for test in tests:
        row = Table(
            [
                [
                    _TickBox(labels["needed"], regular, 34 * mm),
                    _TickBox(labels["not_needed"], regular, 40 * mm),
                    [
                        Paragraph(f"<b>{_p(test.get('name'))}</b>", styles["body"]),
                        Paragraph(_p(test.get("reason")), styles["small"]),
                    ],
                ]
            ],
            colWidths=[36 * mm, 42 * mm, text_w - 78 * mm],
        )
        row.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.grey),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        story.append(KeepTogether([row]))

    story.append(Spacer(1, 3 * mm))
    story.append(
        KeepTogether([Paragraph(_p(labels["notes"]), styles["sub"]), _WriteLines(3, text_w)])
    )
    story.append(Spacer(1, 3 * mm))
    story.append(
        KeepTogether([Paragraph(_p(labels["sign"]), styles["sub"]), _WriteLines(1, text_w)])
    )

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=(page_h - banner_bottom) + 3 * mm,
        bottomMargin=20 * mm,
        title="Patient sheet",
        author=clip(clinic.name, 100),
    )
    doc.build(story, canvasmaker=_canvas_class(draw_page))
    return buffer.getvalue()
